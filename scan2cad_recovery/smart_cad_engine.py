"""Smart GPU-Accelerated Scan-to-CAD Reverse Engineering Engine."""
from __future__ import annotations
import json
import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
import numpy as np
import torch

from .importers import file_sha256, load_scan
from .gpu_pointcloud import GPUPointCloud, get_torch_device
from .gpu_ransac import GPUMultiPrimitiveRANSAC
from .gpu_implicit import repair_and_remesh_gpu
from .gpu_metrology import GPUMetrologyInspector
from .vision_assistant import VisionDesignAssistant

OPEN_SURFACE_PREFLIGHT_BYTES = 32 * 1024 * 1024

try:
    import cadquery as cq
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_Sewing,
        BRepBuilderAPI_MakeSolid,
    )
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.StlAPI import StlAPI_Writer
    HAS_OCP = True
except ImportError:
    HAS_OCP = False


def sample_analysis_points(points: np.ndarray, max_points: int, seed: int) -> np.ndarray:
    """Select a deterministic bounded subset for primitive analysis only."""
    if max_points < 1:
        raise ValueError("max_points must be positive")
    if len(points) <= max_points:
        return points
    rng = np.random.default_rng(seed)
    return points[rng.choice(len(points), max_points, replace=False)]


def validate_step_roundtrip(path: Path) -> bool:
    """Reopen the exported STEP and validate its solid geometry."""
    if not HAS_OCP or not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        shape = cq.importers.importStep(str(path)).val()
        solids = shape.Solids()
        if not shape.isValid() or len(solids) != 1:
            return False
        solid = solids[0]
        volume = float(solid.Volume())
        return (solid.isValid() and len(shape.Faces()) == len(solid.Faces())
                and math.isfinite(volume) and volume > 0)
    except Exception:
        return False


def mesh_surface_topology(vertices: np.ndarray, faces: np.ndarray) -> dict:
    """Identify open or non-manifold boundaries before making a solid."""
    import trimesh
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    if len(mesh.faces) == 0:
        return {"boundary_edges": 0, "nonmanifold_edges": 0, "can_form_solid": False, "boundary_preview_mm": []}
    counts = np.bincount(mesh.edges_unique_inverse)
    boundary_edges = int((counts == 1).sum())
    nonmanifold_edges = int((counts > 2).sum())
    open_edges = mesh.edges_unique[counts == 1]
    if len(open_edges) > 256:
        open_edges = open_edges[np.linspace(0, len(open_edges) - 1, 256, dtype=int)]
    preview = np.asarray(mesh.vertices)[open_edges].mean(axis=1).tolist()
    return {"boundary_edges": boundary_edges, "nonmanifold_edges": nonmanifold_edges, "boundary_preview_mm": preview,
            "can_form_solid": bool(mesh.is_watertight and mesh.is_winding_consistent and mesh.body_count == 1)}


class SmartGPUEngine:
    def __init__(self, device: Optional[torch.device] = None):
        self.device = device or get_torch_device()
        self.ransac = GPUMultiPrimitiveRANSAC(device=self.device)
        self.metrology = GPUMetrologyInspector(device=self.device)
        self.vision = VisionDesignAssistant()

    def process_and_reconstruct(
        self,
        input_path: Path,
        output_dir: Path,
        scale_mm: float = 1.0,
        enable_design_intent: bool = True,
        dist_thresh_mm: float = 0.4,
    ) -> Dict[str, Any]:
        """Execute the full Smart GPU-accelerated Reverse Engineering Pipeline."""
        start_time = time.perf_counter()
        output_dir.mkdir(parents=True, exist_ok=True)

        # 1. Load scan points (and faces if mesh)
        suffix = input_path.suffix.lower().lstrip(".")
        kind = "ply" if "ply" in suffix else ("obj" if "obj" in suffix else "stl")

        # Dense triangle soups are expensive to merge and fit as analytic primitives.
        # If the source already has an open boundary, preserve it as an explicitly
        # unknown open-surface draft before entering the much heavier GPU pipeline.
        if kind in ("stl", "obj", "ply") and input_path.stat().st_size >= OPEN_SURFACE_PREFLIGHT_BYTES:
            from .general_reconstruction import prepare_open_surface_draft, GeneralReconstructionError
            try:
                draft = prepare_open_surface_draft(input_path.read_bytes(), kind, scale_mm, output_dir)
            except GeneralReconstructionError as exc:
                if str(exc) != "SOURCE_NOT_OPEN_SURFACE":
                    status = "SURFACE_TOPOLOGY_REQUIRED" if str(exc) == "TOPOLOGY_REQUIRED" else "INVALID_GEOMETRY"
                    return {
                        "status": status,
                        "question": "Zkontrolujte síť nebo dodejte sken s jednoznačnějším povrchem.",
                        "message": str(exc),
                    }
            else:
                return {
                    "status": "OPEN_SURFACE_DRAFT",
                    "metrology": {},
                    "unknown_regions": draft["unknown_regions"],
                    "simplification_deviation": draft["simplification_deviation"],
                    "reconstruction_seconds": round(time.perf_counter() - start_time, 3),
                }

        raw_pts = load_scan(input_path, kind) * scale_mm
        clean_pts = raw_pts

        mesh_vertices = None
        faces_to_sew = None
        if kind in ("stl", "obj", "ply"):
            try:
                import trimesh
                tm = trimesh.load(str(input_path), file_type=kind, process=True)
                if hasattr(tm, "faces") and len(tm.faces) > 0:
                    mesh_vertices = np.asarray(tm.vertices, dtype=np.float64) * scale_mm
                    faces_to_sew = np.asarray(tm.faces, dtype=np.int64)
            except Exception as exc:
                if kind in ("stl", "obj"):
                    raise ValueError(
                        "Unable to preserve input mesh topology; reconstruction stopped"
                    ) from exc

        if faces_to_sew is None or len(faces_to_sew) == 0:
            return {
                "status": "SURFACE_TOPOLOGY_REQUIRED",
                "question": "Můžete dodat sken s povrchovou sítí ve formátu STL, OBJ nebo PLY?",
                "message": "Samotné body neurčují průběh povrchu ani jeho otvory.",
            }

        # 2. Bounded point processing. Keep the complete sampled surface for
        # reconstruction; use a deterministic analysis subset for quadratic k-NN/RANSAC.
        analysis_points = sample_analysis_points(
            clean_pts,
            max_points=4_096,
            seed=int.from_bytes(file_sha256(input_path)[:8], "big"),
        )

        gpu_pc = GPUPointCloud(analysis_points, device=self.device)
        normals, curvatures = gpu_pc.estimate_normals(k_neighbors=25)

        # 3. GPU Multi-Primitive Parallel RANSAC
        raw_primitives = self.ransac.segment_all_primitives(
            gpu_pc.points,
            normals=gpu_pc.normals,
            min_inliers=max(30, int(len(analysis_points) * 0.02)),
            max_primitives=6,
            num_candidates=1_024,
            dist_thresh=dist_thresh_mm,
        )

        # 4. Local Vision-LLM Assistant: Design Intent & Nominal Snapping
        refined_primitives = self.vision.infer_design_intent(
            raw_primitives,
            enable_nominal_snapping=enable_design_intent,
        )
        # Render multi-view projection depth maps
        views = self.vision.render_orthographic_depth_maps(clean_pts, output_dir=output_dir / "projections")

        # 5. CAD Solid Construction (Analytic B-Rep or Watertight Manifold Sewing)
        solid_status = "UNKNOWN"
        volume_mm3 = 0.0
        step_path = output_dir / "model.step"
        stl_path = output_dir / "model.stl"

        from .general_reconstruction import reduce_triangle_mesh
        mesh_vertices, faces_to_sew = reduce_triangle_mesh(
            mesh_vertices, faces_to_sew, max_faces=25_000
        )
        clean_vertices, clean_faces = repair_and_remesh_gpu(
            mesh_vertices, faces_to_sew, fill_holes=False
        )

        topology = mesh_surface_topology(clean_vertices, clean_faces)
        if HAS_OCP:
            # OpenCASCADE sewing into TopoDS_Solid
            from OCP.gp import gp_Pnt
            sewing = BRepBuilderAPI_Sewing(1e-2)
            for tri in clean_faces:
                p1 = gp_Pnt(float(clean_vertices[tri[0], 0]), float(clean_vertices[tri[0], 1]), float(clean_vertices[tri[0], 2]))
                p2 = gp_Pnt(float(clean_vertices[tri[1], 0]), float(clean_vertices[tri[1], 1]), float(clean_vertices[tri[1], 2]))
                p3 = gp_Pnt(float(clean_vertices[tri[2], 0]), float(clean_vertices[tri[2], 1]), float(clean_vertices[tri[2], 2]))
                poly = BRepBuilderAPI_MakePolygon(p1, p2, p3, True)
                if poly.IsDone():
                    face_maker = BRepBuilderAPI_MakeFace(poly.Wire())
                    if face_maker.IsDone():
                        sewing.Add(face_maker.Face())

            sewing.Perform()
            sewed_shape = sewing.SewedShape()

            from OCP.TopoDS import TopoDS
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_SHELL
            explorer = TopExp_Explorer(sewed_shape, TopAbs_SHELL)
            solid_obj = None
            if topology["can_form_solid"] and explorer.More():
                shell = TopoDS.Shell_s(explorer.Current())
                solid_maker = BRepBuilderAPI_MakeSolid(shell)
                if solid_maker.IsDone():
                    solid_obj = solid_maker.Solid()

            if solid_obj is not None:
                solid = cq.Shape(solid_obj)
                solid_status = "SOLID_WATERTIGHT"
            else:
                solid = cq.Shape(sewed_shape)
                solid_status = "OPEN_SURFACE" if not topology["can_form_solid"] else "SHELL_SEWED"

            from OCP.GProp import GProp_GProps
            from OCP.BRepGProp import BRepGProp
            props = GProp_GProps()
            BRepGProp.VolumeProperties_s(solid.wrapped, props)
            volume_mm3 = float(props.Mass())

            # Export STEP & STL via CadQuery Shape exporters
            solid.exportStep(str(step_path))
            solid.exportStl(str(stl_path))

        # 6. GPU Real-time CMM Metrology Deviation Inspection
        metrology_report = self.metrology.compute_deviation(
            scan_points=clean_pts,
            cad_vertices=clean_vertices,
            cad_faces=clean_faces,
        )

        heatmap_ply = output_dir / "deviation_heatmap.ply"
        self.metrology.export_colored_deviation_ply(
            points=clean_pts,
            colors_rgb=metrology_report["colors_rgb"],
            output_path=heatmap_ply,
        )

        # Save metadata and reports
        dev_report_path = output_dir / "deviation_report.json"
        serializable_metrology = {
            k: v for k, v in metrology_report.items()
            if not isinstance(v, np.ndarray) and not isinstance(v, torch.Tensor)
        }
        dev_report_path.write_text(json.dumps(serializable_metrology, indent=2), encoding="utf-8")

        # CAD IR & Validation output
        b_min = clean_pts.min(axis=0).tolist()
        b_max = clean_pts.max(axis=0).tolist()
        extents = (np.array(b_max) - np.array(b_min)).tolist()

        cad_ir = {
            "schema_version": 1,
            "engine": "SMART_GPU_SCAN2CAD_V1",
            "device": str(self.device),
            "units": "mm",
            "frame_id": "PART_LOCAL",
            "family": "GENERAL_ARBITRARY",
            "parameters": {
                "bbox_x": {"value": round(extents[0], 3), "source": "GPU_INSPECTED", "locked": True},
                "bbox_y": {"value": round(extents[1], 3), "source": "GPU_INSPECTED", "locked": True},
                "bbox_z": {"value": round(extents[2], 3), "source": "GPU_INSPECTED", "locked": True},
                "point_count": {"value": float(len(clean_pts)), "source": "GPU_INSPECTED", "locked": True},
            },
            "primitives_detected": [
                {k: v for k, v in p.items() if not isinstance(v, torch.Tensor)}
                for p in refined_primitives
            ],
            "metrology": serializable_metrology,
        }
        (output_dir / "model.cad.json").write_text(json.dumps(cad_ir, indent=2), encoding="utf-8")

        step_roundtrip = validate_step_roundtrip(step_path)
        if not step_roundtrip and solid_status != "OPEN_SURFACE":
            solid_status = "INVALID_GEOMETRY"
        val_report = {
            "status": "VALID" if step_roundtrip else ("INSUFFICIENT_DATA" if solid_status == "OPEN_SURFACE" else "INVALID"),
            "solid_status": solid_status,
            "surface_topology": topology,
            "volume_mm3": round(volume_mm3, 4),
            "step_roundtrip": step_roundtrip,
            "primitives_count": len(refined_primitives),
            "metrological_grade": serializable_metrology["metrological_grade"],
            "metrology_status": serializable_metrology["status"],
            "metrology_calibrated": serializable_metrology["calibrated"],
            "metrology_certified": serializable_metrology["certified"],
            "rms_deviation_mm": serializable_metrology["rms_deviation_mm"],
            "execution_time_seconds": round(time.perf_counter() - start_time, 3),
        }
        (output_dir / "validation.json").write_text(json.dumps(val_report, indent=2), encoding="utf-8")

        (output_dir / "model.py").write_text(
            f"# Smart GPU Scan-to-CAD Reconstructed Model\n"
            f"# Detected {len(refined_primitives)} geometric primitives on {self.device}\n"
            f"# Bounding box extents: {extents} mm\n"
            f"import cadquery as cq\n"
            f"model = cq.importers.importStep({str(step_path.name)!r})\n",
            encoding="utf-8",
        )

        return {
            "status": "SUCCESS" if step_roundtrip else ("OPEN_SURFACE" if solid_status == "OPEN_SURFACE" else "INVALID_GEOMETRY"),
            "solid_status": solid_status,
            "volume_mm3": volume_mm3,
            "primitives": refined_primitives,
            "metrology": serializable_metrology,
            "artifacts": {
                "step": str(step_path),
                "stl": str(stl_path),
                "cad_ir": str(output_dir / "model.cad.json"),
                "validation": str(output_dir / "validation.json"),
                "deviation_report": str(dev_report_path),
                "deviation_heatmap": str(heatmap_ply),
            },
            "execution_time_seconds": round(time.perf_counter() - start_time, 3),
        }
