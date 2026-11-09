"""Convert supported triangle meshes to checked B-Rep solids or open surfaces."""
from __future__ import annotations
import json
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any
import numpy as np

try:
    import cadquery as cq
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_Sewing,
        BRepBuilderAPI_MakeSolid,
    )
    from OCP.gp import gp_Pnt
    from OCP.TopoDS import TopoDS
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    from OCP.BRep import BRep_Tool
    HAS_OCP = True
except ImportError:
    HAS_OCP = False

import trimesh
from .importers import load_scan, ScanError


class GeneralReconstructionError(ValueError):
    pass


def _simplify_mesh_pymeshlab(
    vertices: np.ndarray,
    faces: np.ndarray,
    max_faces: int,
) -> tuple[np.ndarray, np.ndarray]:
    import pymeshlab

    mesh_set = pymeshlab.MeshSet()
    mesh_set.add_mesh(
        pymeshlab.Mesh(vertex_matrix=vertices, face_matrix=faces),
        "scan2cad_input",
    )
    mesh_set.meshing_decimation_quadric_edge_collapse(
        targetfacenum=max_faces,
        preserveboundary=True,
        preservenormal=True,
        preservetopology=True,
        optimalplacement=True,
        autoclean=True,
    )
    reduced = mesh_set.current_mesh()
    return np.asarray(reduced.vertex_matrix(), dtype=np.float64), np.asarray(
        reduced.face_matrix(), dtype=np.int64
    )


def reduce_triangle_mesh(
    vertices: np.ndarray,
    faces: np.ndarray,
    max_faces: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Reduce a dense mesh through edge collapses without discarding faces by index."""
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    if max_faces < 4:
        raise GeneralReconstructionError("max_faces must be at least 4")
    if vertices.ndim != 2 or vertices.shape[1] != 3 or not np.isfinite(vertices).all():
        raise GeneralReconstructionError("Mesh vertices must be finite 3D coordinates")
    if faces.ndim != 2 or faces.shape[1] != 3 or len(faces) == 0:
        raise GeneralReconstructionError("Mesh must contain triangular faces")
    if faces.min() < 0 or faces.max() >= len(vertices):
        raise GeneralReconstructionError("Mesh faces reference missing vertices")
    if len(faces) <= max_faces:
        return vertices, faces

    source = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    source_components = len(source.split(only_watertight=False))
    source_euler = source.euler_number
    try:
        reduced_vertices, reduced_faces = _simplify_mesh_pymeshlab(
            vertices, faces, max_faces
        )
    except (ImportError, ModuleNotFoundError) as exc:
        raise GeneralReconstructionError(
            "Dense mesh needs PyMeshLab; no faces were discarded"
        ) from exc
    except Exception as exc:
        raise GeneralReconstructionError(f"Topology-aware mesh reduction failed: {exc}") from exc

    if len(reduced_faces) == 0 or len(reduced_faces) > max_faces:
        raise GeneralReconstructionError("Mesh reducer returned an empty or oversized result")
    reduced = trimesh.Trimesh(
        vertices=reduced_vertices, faces=reduced_faces, process=False
    )
    reduced_components = len(reduced.split(only_watertight=False))
    if reduced_components != source_components:
        raise GeneralReconstructionError("Mesh reduction changed the number of connected components")
    if source.is_watertight and not reduced.is_watertight:
        raise GeneralReconstructionError("Mesh reduction damaged watertight topology")
    if source_euler != reduced.euler_number:
        raise GeneralReconstructionError("Mesh reduction changed topology, including openings or tunnels")
    return np.asarray(reduced.vertices, dtype=np.float64), np.asarray(reduced.faces, dtype=np.int64)


def detect_geometric_primitives(vertices: np.ndarray, faces: np.ndarray) -> dict[str, Any]:
    """Detect prominent planar and cylindrical CAD primitive features on mesh."""
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norm = np.linalg.norm(normals, axis=1, keepdims=True)
    norm[norm == 0] = 1.0
    unit_normals = normals / norm
    areas = 0.5 * norm.squeeze(-1)

    cardinal_axes = np.array([
        [1, 0, 0], [-1, 0, 0],
        [0, 1, 0], [0, -1, 0],
        [0, 0, 1], [0, 0, -1],
    ], dtype=np.float64)

    planar_features = []
    for idx, axis in enumerate(cardinal_axes):
        dots = unit_normals @ axis
        mask = dots > 0.92
        if np.any(mask):
            sub_areas = areas[mask]
            sub_dists = np.sum(v0[mask] * axis, axis=1)
            median_dist = float(np.median(sub_dists))
            plane_area = float(np.sum(sub_areas))
            planar_features.append({
                "plane_id": f"plane_{idx}",
                "normal": axis.tolist(),
                "distance_mm": round(median_dist, 3),
                "cumulative_area_mm2": round(plane_area, 3),
                "face_count": int(np.sum(mask)),
            })

    return {
        "planar_faces": planar_features,
        "total_surface_area_mm2": round(float(np.sum(areas)), 3),
    }


def prepare_open_surface_draft(raw: bytes, kind: str, scale_mm: float, output_dir: Path) -> dict[str, Any]:
    """Create a checked open-surface draft without inventing missing surfaces."""
    import io
    import tempfile
    from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh

    if kind not in ('stl','obj','ply') or not math.isfinite(scale_mm) or scale_mm <= 0:
        raise GeneralReconstructionError('INVALID_INPUT')
    try:
        mesh=trimesh.load(io.BytesIO(raw),file_type=kind,process=False)
        if not isinstance(mesh,trimesh.Trimesh) or len(mesh.faces)==0:
            raise GeneralReconstructionError('TOPOLOGY_REQUIRED')
        if len(mesh.faces)>2_000_000:
            raise GeneralReconstructionError('MESH_TOO_COMPLEX')
        vertices,inverse=np.unique(np.asarray(mesh.vertices,dtype=np.float64),axis=0,return_inverse=True)
        vertices*=scale_mm
        faces=inverse[np.asarray(mesh.faces,dtype=np.int64)]
        source=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
        counts=np.bincount(source.edges_unique_inverse)
        if np.any(counts>2):
            raise GeneralReconstructionError('NONMANIFOLD_MESH')
        if not np.any(counts==1):
            raise GeneralReconstructionError('SOURCE_NOT_OPEN_SURFACE')
        prepared=prepare_reviewed_mesh(vertices,faces,max_faces=20_000)
        candidate=trimesh.Trimesh(vertices=prepared['vertices'],faces=prepared['faces'],process=False)
        with tempfile.TemporaryDirectory(prefix='scan2cad-open-input-') as tmp:
            path=Path(tmp)/'surface.stl'
            candidate.export(path)
            reloaded=trimesh.load(path,file_type='stl',force='mesh',process=True)
            if (len(reloaded.faces)!=len(candidate.faces) or reloaded.euler_number!=candidate.euler_number or
                    not np.allclose(reloaded.triangles,candidate.triangles,rtol=0,
                                    atol=max(1e-8,float(np.linalg.norm(np.ptp(candidate.vertices,axis=0)))*1e-7))):
                raise GeneralReconstructionError('MESH_EXPORT_CHANGED_GEOMETRY')
            result=reconstruct_arbitrary_scan(path,output_dir,scale_mm=1.,sewing_tolerance=1e-6,max_faces=20_000)
        if result['status']!='SUCCESS' or result['candidate_kind']!='OPEN_SURFACE':
            raise GeneralReconstructionError('OPEN_SURFACE_VALIDATION_FAILED')
        unknown=[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}]
        validation_path=output_dir/'validation.json'
        validation=json.loads(validation_path.read_text(encoding='utf-8'))
        validation.update({'status':'OPEN_SURFACE','certified':False,'volume_mm3':None,
                           'unknown_regions':unknown,'simplification_deviation':prepared['deviation']})
        validation_path.write_text(json.dumps(validation,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        return {'status':'OPEN_SURFACE','unknown_regions':unknown,
                'simplification_deviation':prepared['deviation'],'validation':validation}
    except GeneralReconstructionError:
        raise
    except (ValueError,TypeError,IndexError) as exc:
        raise GeneralReconstructionError(str(exc)) from exc


def reconstruct_arbitrary_scan(
    input_path: Path,
    output_dir: Path,
    scale_mm: float = 1.0,
    sewing_tolerance: float = 1e-2,
    max_faces: int = 25000,
) -> dict[str, Any]:
    """Reconstruct an arbitrary 3D scan into a valid B-Rep solid STEP and STL.
    
    Supports any shape (mechanical components, organic forms, arbitrary geometry).
    """
    if not HAS_OCP:
        raise GeneralReconstructionError("OpenCASCADE (OCP) and CadQuery required for B-Rep reconstruction")

    output_dir.mkdir(parents=True, exist_ok=True)
    if any((output_dir / name).exists() for name in
           ('model.step', 'model.stl', 'model.py', 'model.cad.json', 'validation.json')):
        raise GeneralReconstructionError('OUTPUT_ALREADY_EXISTS')
    suffix = input_path.suffix.lower()

    # Load mesh or point cloud
    faces = None
    if suffix in (".obj", ".stl", ".ply"):
        try:
            # Merge STL's duplicated triangle vertices so adjacent faces retain
            # usable edge connectivity for safe decimation and B-Rep sewing.
            m = trimesh.load(str(input_path), process=True)
            if hasattr(m, "faces") and len(m.faces) > 0:
                vertices = np.asarray(m.vertices, dtype=np.float64) * scale_mm
                faces = np.asarray(m.faces, dtype=np.int32)
            else:
                pts = load_scan(input_path, suffix.lstrip("."))
                vertices = np.asarray(pts, dtype=np.float64) * scale_mm
        except Exception:
            pts = load_scan(input_path, suffix.lstrip("."))
            vertices = np.asarray(pts, dtype=np.float64) * scale_mm
    else:
        raise GeneralReconstructionError(f"Unsupported format: {suffix}")

    # A convex hull can erase intentional holes and invent occluded surfaces.
    # A point cloud alone does not establish the topology needed here.
    if faces is None or len(faces) == 0:
        raise GeneralReconstructionError('TOPOLOGY_REQUIRED: scan surface faces are required')

    # Reduce dense meshes with topology-aware edge collapses. Stride sampling
    # (faces[::N]) creates artificial holes and disconnected shells.
    if len(faces) > max_faces:
        vertices, faces = reduce_triangle_mesh(vertices, faces, max_faces)

    # Sew triangular faces into OpenCASCADE B-Rep Shell
    t0 = time.time()
    sewing = BRepBuilderAPI_Sewing(sewing_tolerance)
    valid_faces_count = 0
    for f in faces:
        p1 = gp_Pnt(*vertices[f[0]])
        p2 = gp_Pnt(*vertices[f[1]])
        p3 = gp_Pnt(*vertices[f[2]])
        poly = BRepBuilderAPI_MakePolygon(p1, p2, p3, True)
        if poly.IsDone():
            face_builder = BRepBuilderAPI_MakeFace(poly.Wire())
            if face_builder.IsDone():
                sewing.Add(face_builder.Face())
                valid_faces_count += 1

    sewing.Perform()
    sewed_shape = sewing.SewedShape()
    if valid_faces_count != len(faces):
        raise GeneralReconstructionError("Some input triangles could not be represented as CAD faces")
    sewed_cq = cq.Shape(sewed_shape)
    if len(sewed_cq.Faces()) != len(faces):
        raise GeneralReconstructionError("Sewing changed the number of surface faces")
    from collections import Counter
    source_mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    source_counts = np.bincount(source_mesh.edges_unique_inverse)
    source_boundary_count = int(np.count_nonzero(source_counts == 1))
    def boundary_count(shape):
        counts = Counter(edge.hashCode() for face in shape.Faces() for edge in face.Edges())
        return sum(count == 1 for count in counts.values())
    if boundary_count(sewed_cq) != source_boundary_count:
        raise GeneralReconstructionError("Sewing changed open mesh boundaries")

    # Find shell and make solid
    explorer = TopExp_Explorer(sewed_shape, TopAbs_SHELL)
    solid_obj = None
    shells = []
    while explorer.More():
        shells.append(TopoDS.Shell_s(explorer.Current()))
        explorer.Next()
    if len(shells) == 1 and len(cq.Shape(shells[0]).Faces()) == len(faces) and BRep_Tool.IsClosed_s(shells[0]):
        solid_maker = BRepBuilderAPI_MakeSolid(shells[0])
        if solid_maker.IsDone():
            solid_obj = solid_maker.Solid()

    if solid_obj is not None:
        shape = cq.Shape(solid_obj)
    else:
        # Keep every shell and free face. Selecting just the first shell would
        # silently discard disconnected regions of the scan.
        shape = sewed_cq

    is_valid = shape.isValid()
    solids = shape.Solids()
    solid_count = len(solids)
    vol = float(sum(item.Volume() for item in solids)) if solids else None
    if solid_count and (vol is None or not math.isfinite(vol) or vol <= 0):
        is_valid = False
    if not is_valid:
        raise GeneralReconstructionError('INVALID_CANDIDATE')

    # Stage and check STEP before publishing, without replacing an older file.
    step_path = output_dir / "model.step"
    fd, temp_name = tempfile.mkstemp(prefix='.scan2cad-', suffix='.step', dir=output_dir)
    os.close(fd)
    staged_step = Path(temp_name)
    try:
        shape.exportStep(str(staged_step))
        imported_step = cq.importers.importStep(str(staged_step)).val()
        step_roundtrip_valid = (imported_step.isValid() and len(imported_step.Faces()) == len(faces)
                                and boundary_count(imported_step) == source_boundary_count)
        if not step_roundtrip_valid:
            raise GeneralReconstructionError('STEP_ROUNDTRIP_INVALID')
        try:
            os.link(staged_step, step_path)
        except FileExistsError as exc:
            raise GeneralReconstructionError('OUTPUT_ALREADY_EXISTS') from exc
        except OSError as exc:
            raise GeneralReconstructionError('STEP_PUBLISH_FAILED') from exc
    except GeneralReconstructionError:
        raise
    except Exception as exc:
        raise GeneralReconstructionError('STEP_ROUNDTRIP_INVALID') from exc
    finally:
        staged_step.unlink(missing_ok=True)

    # Export STL
    stl_path = output_dir / "model.stl"
    shape.exportStl(str(stl_path))

    # Export Python model
    py_path = output_dir / "model.py"
    py_code = f"""# General B-Rep Reconstruction for {input_path.name}
import cadquery as cq

# Load reconstructed STEP
shape = cq.importers.importStep('{step_path.name}')
show_object(shape)
"""
    py_path.write_text(py_code, encoding="utf-8")

    # Bounding box
    b_min = np.min(vertices, axis=0).tolist()
    b_max = np.max(vertices, axis=0).tolist()

    # CAD IR with detected geometric primitives
    primitives = detect_geometric_primitives(vertices, faces)
    cad_ir = {
        "schema_version": 1,
        "family": "GENERAL_ARBITRARY_BREP",
        "units": "mm",
        "parameters": {
            "vertex_count": int(len(vertices)),
            "face_count": int(len(faces)),
            "valid_faces_sewn": int(valid_faces_count),
            "bbox_min": b_min,
            "bbox_max": b_max,
            "volume_mm3": vol,
            "candidate_kind": "SOLID" if solid_count else "OPEN_SURFACE",
            "total_surface_area_mm2": primitives["total_surface_area_mm2"],
            "detected_planes_count": len(primitives["planar_faces"]),
        },
        "primitives": primitives,
        "features": [
            {
                "id": "feat_arbitrary_brep_solid_1",
                "name": "General_BRep_Solid" if solid_count else "General_BRep_Surface",
                "operation": "GENERAL_BREP_SOLID" if solid_count else "GENERAL_BREP_SURFACE",
                "parameters": {
                    "sewing_tolerance": sewing_tolerance,
                    "volume_mm3": vol,
                },
            }
        ],
        "result_feature": "feat_arbitrary_brep_solid_1",
    }
    cad_json_path = output_dir / "model.cad.json"
    cad_json_path.write_text(json.dumps(cad_ir, indent=2), encoding="utf-8")

    # Validation
    validation = {
        "status": "VALID" if is_valid else "INVALID_CANDIDATE",
        "is_valid": is_valid,
        "step_roundtrip_valid": step_roundtrip_valid,
        "candidate_kind": "SOLID" if solid_count else "OPEN_SURFACE",
        "volume_mm3": vol,
        "solid_count": solid_count,
        "elapsed_seconds": round(time.time() - t0, 3),
        "input_file": input_path.name,
        "step_file": step_path.name,
        "stl_file": stl_path.name,
    }
    val_path = output_dir / "validation.json"
    val_path.write_text(json.dumps(validation, indent=2), encoding="utf-8")

    return {
        "status": "SUCCESS" if is_valid else "INVALID_CANDIDATE",
        "is_valid": is_valid,
        "candidate_kind": "SOLID" if solid_count else "OPEN_SURFACE",
        "solid_count": solid_count,
        "volume_mm3": vol,
        "elapsed_seconds": round(time.time() - t0, 3),
        "files": {
            "step": str(step_path),
            "stl": str(stl_path),
            "py": str(py_path),
            "cad_json": str(cad_json_path),
            "validation": str(val_path),
        } if is_valid else {},
    }
