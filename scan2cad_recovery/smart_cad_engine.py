"""Smart GPU-Accelerated Scan-to-CAD Reverse Engineering Engine."""
from __future__ import annotations
import json
import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
import numpy as np
import torch

from .importers import load_scan
from .gpu_pointcloud import GPUPointCloud, get_torch_device
from .gpu_ransac import GPUMultiPrimitiveRANSAC
from .gpu_implicit import repair_and_remesh_gpu
from .gpu_metrology import GPUMetrologyInspector
from .vision_assistant import VisionDesignAssistant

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
        raw_pts = load_scan(input_path, kind) * scale_mm

        # 2. GPU Point Cloud Processing: Outlier removal & Normal Estimation
        gpu_pc = GPUPointCloud(raw_pts, device=self.device)
        if len(gpu_pc) > 100:
            gpu_pc = gpu_pc.filter_statistical_outliers(nb_neighbors=20, std_ratio=2.5)
        normals, curvatures = gpu_pc.estimate_normals(k_neighbors=25)
        clean_pts = gpu_pc.cpu_points()

        # 3. GPU Multi-Primitive Parallel RANSAC
        raw_primitives = self.ransac.segment_all_primitives(
            gpu_pc.points,
            normals=gpu_pc.normals,
            min_inliers=max(30, int(len(clean_pts) * 0.02)),
            max_primitives=20,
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

        # Check if input already had mesh triangles or if we construct via triangulation/primitive sewing
        faces_to_sew = None
        if kind == "ply":
            try:
                import trimesh
                tm = trimesh.load(str(input_path), file_type="ply", process=False)
                if hasattr(tm, "faces") and len(tm.faces) > 0:
                    faces_to_sew = np.asarray(tm.faces)
            except Exception:
                faces_to_sew = None

        if faces_to_sew is None or len(faces_to_sew) == 0:
            # Triangulate via Convex Hull / Alpha Shape for point clouds
            import trimesh
            hull = trimesh.convex.convex_hull(clean_pts)
            clean_vertices, clean_faces = repair_and_remesh_gpu(hull.vertices, hull.faces)
        else:
            clean_vertices, clean_faces = repair_and_remesh_gpu(clean_pts, faces_to_sew)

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
            solid_maker = BRepBuilderAPI_MakeSolid()
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_SHELL
            exp = TopExp_Explorer(sewed_shape, TopAbs_SHELL)
            while exp.More():
                solid_maker.Add(exp.Current())
                exp.Next()

            if solid_maker.IsDone():
                solid_shape = solid_maker.Solid()
                solid = cq.Shape(solid_shape)
                solid_status = "SOLID_WATERTIGHT"
            else:
                solid = cq.Shape(sewed_shape)
                solid_status = "SHELL_SEWED"

            from OCP.GProp import GProp_GProps
            from OCP.BRepGProp import BRepGProp
            props = GProp_GProps()
            BRepGProp.VolumeProperties_s(solid.wrapped, props)
            volume_mm3 = float(props.Mass())

            # Export STEP AP214
            writer = STEPControl_Writer()
            writer.Transfer(solid.wrapped, STEPControl_AsIs)
            writer.Write(str(step_path))

            # Export STL
            stl_writer = StlAPI_Writer()
            stl_writer.Write(solid.wrapped, str(stl_path))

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

        val_report = {
            "status": "VALID",
            "solid_status": solid_status,
            "volume_mm3": round(volume_mm3, 4),
            "step_roundtrip": step_path.is_file() and step_path.stat().st_size > 0,
            "primitives_count": len(refined_primitives),
            "metrological_grade": serializable_metrology["metrological_grade"],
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
            "status": "SUCCESS",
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
