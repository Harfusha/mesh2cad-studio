"""Convert supported triangle meshes to checked B-Rep solids or open surfaces."""
from __future__ import annotations
import json
import math
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any
import numpy as np

try:
    import cadquery as cq
    from OCP.BRep import BRep_Tool, BRep_Builder
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeVertex,
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Sewing,
        BRepBuilderAPI_MakeSolid,
    )
    from OCP.gp import gp_Pnt, gp_Dir, gp_Pln
    from OCP.TopoDS import TopoDS, TopoDS_Shell, TopoDS_Compound
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID
    HAS_OCP = True
except ImportError:
    HAS_OCP = False

import trimesh
from .importers import load_scan, ScanError
from .mesh_acceleration import (
    deduplicate_mesh,
    mesh_edge_incidence,
    prefer_gpu_mesh_deduplication,
)
from .mesh_quality_budget import (
    DEFAULT_REVIEWED_MESH_FACE_LIMIT,
    prepare_with_adaptive_face_budget,
)
from .planar_patches import (
    DEFAULT_MINIMUM_EXPORT_REDUCTION_RATIO,
    group_coplanar_triangle_patches,
    select_planar_patches_for_export,
)


class GeneralReconstructionError(ValueError):
    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = dict(details or {})


def open_boundary_envelopes(
    vertices: np.ndarray,
    edges: np.ndarray,
    *,
    max_edges: int = 100_000,
    max_regions: int = 32,
) -> list[dict[str, Any]]:
    """Summarize observed open mesh edges without inventing adjacent surfaces."""
    points = np.asarray(vertices, dtype=np.float64)
    pairs = np.asarray(edges)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("boundary vertices must be finite 3D coordinates")
    if pairs.ndim != 2 or pairs.shape[1] != 2 or not np.issubdtype(pairs.dtype, np.integer):
        raise ValueError("boundary edges must be an integer M by 2 array")
    if not isinstance(max_edges, int) or max_edges < 1:
        raise ValueError("max_edges must be positive")
    if not isinstance(max_regions, int) or max_regions < 1:
        raise ValueError("max_regions must be positive")
    if len(pairs) == 0:
        return []
    if pairs.min() < 0 or pairs.max() >= len(points):
        raise ValueError("boundary edge references a missing vertex")
    if np.any(pairs[:, 0] == pairs[:, 1]):
        raise ValueError("boundary edge endpoints must differ")

    def envelope(edge_count: int, minimum: np.ndarray, maximum: np.ndarray, **extra: Any) -> dict[str, Any]:
        return {
            "status": "OBSERVED_BOUNDARY",
            "kind": "OPEN_BOUNDARY_ENVELOPE",
            "basis": "OBSERVED_OPEN_MESH_EDGE",
            "boundary_type": "MULTIPLE_OR_UNRESOLVED",
            "edge_count": int(edge_count),
            "min": minimum.tolist(),
            "max": maximum.tolist(),
            **extra,
        }

    if len(pairs) > max_edges:
        observed = points[np.unique(pairs)]
        return [envelope(len(pairs), observed.min(axis=0), observed.max(axis=0), detail_limited=True)]

    parent: dict[int, int] = {}
    degree: dict[int, int] = {}

    def find(vertex: int) -> int:
        root = vertex
        while parent[root] != root:
            root = parent[root]
        while parent[vertex] != vertex:
            next_vertex = parent[vertex]
            parent[vertex] = root
            vertex = next_vertex
        return root

    for left_value, right_value in pairs:
        left, right = int(left_value), int(right_value)
        parent.setdefault(left, left)
        parent.setdefault(right, right)
        degree[left] = degree.get(left, 0) + 1
        degree[right] = degree.get(right, 0) + 1
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    roots = np.fromiter((find(int(edge[0])) for edge in pairs), dtype=np.int64, count=len(pairs))
    unique_roots, edge_groups = np.unique(roots, return_inverse=True)
    group_for_root = {int(root): index for index, root in enumerate(unique_roots)}
    group_for_endpoint = np.repeat(edge_groups, 2)
    endpoint_points = points[pairs.reshape(-1)]
    minimum = np.full((len(unique_roots), 3), np.inf, dtype=np.float64)
    maximum = np.full((len(unique_roots), 3), -np.inf, dtype=np.float64)
    np.minimum.at(minimum, group_for_endpoint, endpoint_points)
    np.maximum.at(maximum, group_for_endpoint, endpoint_points)
    counts = np.bincount(edge_groups, minlength=len(unique_roots))
    branches = np.zeros(len(unique_roots), dtype=bool)
    for vertex, incident_edges in degree.items():
        if incident_edges != 2:
            branches[group_for_root[find(vertex)]] = True

    regions = [
        envelope(
            int(counts[index]), minimum[index], maximum[index],
            boundary_type="OPEN_CHAIN_OR_BRANCH" if branches[index] else "LOOP",
        )
        for index in range(len(unique_roots))
    ]
    regions.sort(key=lambda item: (-item["edge_count"], tuple(item["min"]), tuple(item["max"])))
    if len(regions) <= max_regions:
        return regions

    kept = regions[:max_regions - 1]
    grouped = regions[max_regions - 1:]
    kept.append(envelope(
        sum(region["edge_count"] for region in grouped),
        np.min([region["min"] for region in grouped], axis=0),
        np.max([region["max"] for region in grouped], axis=0),
        boundary_type="MULTIPLE_OPEN_BOUNDARIES",
        component_count=len(grouped),
        detail_limited=True,
    ))
    return kept


def _simplify_mesh_pymeshlab(
    vertices: np.ndarray,
    faces: np.ndarray,
    max_faces: int,
    *,
    vertex_quality: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    import pymeshlab

    if vertex_quality is not None:
        vertex_quality = np.asarray(vertex_quality, dtype=np.float64)
        if (vertex_quality.shape != (len(vertices),) or
                not np.isfinite(vertex_quality).all() or
                np.any(vertex_quality < 0) or np.any(vertex_quality > 1)):
            raise GeneralReconstructionError("Invalid per-vertex simplification weights")
        input_mesh = pymeshlab.Mesh(
            vertex_matrix=vertices,
            face_matrix=faces,
            v_scalar_array=vertex_quality,
        )
    else:
        input_mesh = pymeshlab.Mesh(vertex_matrix=vertices, face_matrix=faces)
    mesh_set = pymeshlab.MeshSet()
    mesh_set.add_mesh(input_mesh, "scan2cad_input")
    mesh_set.meshing_decimation_quadric_edge_collapse(
        targetfacenum=max_faces,
        preserveboundary=True,
        preservenormal=True,
        preservetopology=True,
        optimalplacement=True,
        autoclean=True,
        qualityweight=vertex_quality is not None,
    )
    reduced = mesh_set.current_mesh()
    return np.asarray(reduced.vertex_matrix(), dtype=np.float64), np.asarray(
        reduced.face_matrix(), dtype=np.int64
    )


def _mesh_vertex_feature_weights(
    vertices: np.ndarray,
    faces: np.ndarray | None = None,
) -> np.ndarray:
    """Assign bounded QEM importance to robustly detected sharp features."""
    if isinstance(vertices, trimesh.Trimesh) and faces is None:
        mesh = vertices
    else:
        mesh = trimesh.Trimesh(
            vertices=np.asarray(vertices, dtype=np.float64),
            faces=np.asarray(faces, dtype=np.int64),
            process=False,
        )
    angles = np.asarray(mesh.face_adjacency_angles, dtype=np.float64)
    edges = np.asarray(mesh.face_adjacency_edges, dtype=np.int64)
    weights = np.zeros(len(mesh.vertices), dtype=np.float64)
    valid = np.isfinite(angles)
    if not valid.any() or edges.ndim != 2 or edges.shape[1:] != (2,):
        return weights

    finite_angles = angles[valid]
    median = float(np.median(finite_angles))
    mad = float(np.median(np.abs(finite_angles - median)))
    threshold = max(median * 1.5, median + 4.0 * mad, math.radians(10.0))
    selected = valid & (angles > threshold)
    if not selected.any():
        return weights

    selected_angles = angles[selected]
    maximum = float(np.max(selected_angles))
    spread = maximum - threshold
    if spread <= 1e-12:
        return weights
    importance = np.clip((selected_angles - threshold) / spread, 0., 1.)
    feature_edges = edges[selected]
    np.maximum.at(weights, feature_edges[:, 0], importance)
    np.maximum.at(weights, feature_edges[:, 1], importance)
    return weights


def _count_face_components(mesh: trimesh.Trimesh) -> int:
    """Count edge-connected face components through the declared SciPy graph engine."""
    face_count = len(mesh.faces)
    if face_count == 0:
        return 0
    components = trimesh.graph.connected_components(
        np.asarray(mesh.face_adjacency, dtype=np.int64),
        nodes=np.arange(face_count, dtype=np.int64),
        engine="scipy",
    )
    return len(components)


def _step_surface_geometry_report(
    vertices: np.ndarray,
    face_groups: list[list[int]],
    shape,
    *,
    tolerance: float,
) -> dict[str, Any]:
    """Match STEP faces to expected triangle or planar-patch boundaries."""
    from scipy.spatial import cKDTree

    source = [np.unique(np.asarray(vertices)[np.asarray(group, dtype=np.int64)], axis=0)
              for group in face_groups]
    imported = []
    for face in shape.Faces():
        row = np.asarray([vertex.Center().toTuple() for vertex in face.Vertices()], dtype=np.float64)
        if row.ndim != 2 or row.shape[1:] != (3,):
            return {"matches": False, "unmatched_face_count": 1, "max_vertex_deviation_mm": None}
        imported.append(np.unique(row, axis=0))
    if len(imported) != len(source):
        return {
            "matches": False,
            "unmatched_face_count": abs(len(imported) - len(source)),
            "max_vertex_deviation_mm": None,
        }
    if not source:
        return {"matches": True, "unmatched_face_count": 0, "max_vertex_deviation_mm": 0.0}

    source_centers = np.asarray([row.mean(axis=0) for row in source])
    tree = cKDTree(source_centers)
    matched = np.zeros(len(source), dtype=bool)
    unmatched = 0
    max_deviation = 0.0
    for row in imported:
        candidates = tree.query_ball_point(row.mean(axis=0), r=tolerance * 4)
        if not candidates:
            _, nearest = tree.query(row.mean(axis=0), k=min(8, len(source)))
            candidates = np.atleast_1d(nearest).astype(int).tolist()
        best = None
        best_deviation = math.inf
        for index in candidates:
            if matched[index] or len(source[index]) != len(row):
                continue
            deviations = cKDTree(source[index]).query(row, k=1)[0]
            deviation = float(np.max(deviations))
            if deviation < best_deviation:
                best, best_deviation = index, deviation
        if best is None or best_deviation > tolerance:
            unmatched += 1
            if best_deviation < math.inf:
                max_deviation = max(max_deviation, best_deviation)
            continue
        matched[best] = True
        max_deviation = max(max_deviation, best_deviation)
    return {
        "matches": unmatched == 0 and bool(np.all(matched)),
        "unmatched_face_count": int(max(unmatched, np.count_nonzero(~matched))),
        "max_vertex_deviation_mm": float(max_deviation),
    }


def _step_triangle_geometry_report(
    vertices: np.ndarray,
    faces: np.ndarray,
    shape,
    *,
    tolerance: float,
) -> dict[str, Any]:
    """Match STEP faces to source triangles within serialization precision."""
    from itertools import permutations
    from scipy.spatial import cKDTree

    source = np.asarray(vertices, dtype=np.float64)[np.asarray(faces, dtype=np.int64)]
    imported_rows = []
    for face in shape.Faces():
        row = [np.asarray(vertex.Center().toTuple(), dtype=np.float64) for vertex in face.Vertices()]
        if len(row) != 3:
            return {"matches": False, "unmatched_face_count": 1, "max_vertex_deviation_mm": None}
        imported_rows.append(row)
    imported = np.asarray(imported_rows, dtype=np.float64)
    if len(imported) != len(source):
        return {
            "matches": False,
            "unmatched_face_count": abs(len(imported) - len(source)),
            "max_vertex_deviation_mm": None,
        }

    tree = cKDTree(source.mean(axis=1))
    matched_source = np.zeros(len(source), dtype=bool)
    unmatched = 0
    max_deviation = 0.0
    vertex_permutations = tuple(permutations(range(3)))
    for imported_triangle in imported:
        centroid = imported_triangle.mean(axis=0)
        candidates = tree.query_ball_point(centroid, r=tolerance)
        if not candidates:
            _, nearest = tree.query(centroid, k=1)
            candidates = [int(nearest)]
        best_index = None
        best_deviation = math.inf
        for candidate in candidates:
            if matched_source[candidate]:
                continue
            source_triangle = source[candidate]
            deviation = min(
                float(np.max(np.linalg.norm(imported_triangle - source_triangle[list(order)], axis=1)))
                for order in vertex_permutations
            )
            if deviation < best_deviation:
                best_index, best_deviation = candidate, deviation
        if best_index is None or best_deviation > tolerance:
            unmatched += 1
            if best_deviation < math.inf:
                max_deviation = max(max_deviation, best_deviation)
            continue
        matched_source[best_index] = True
        max_deviation = max(max_deviation, best_deviation)

    return {
        "matches": unmatched == 0 and bool(np.all(matched_source)),
        "unmatched_face_count": int(max(unmatched, np.count_nonzero(~matched_source))),
        "max_vertex_deviation_mm": float(max_deviation),
    }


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
    source_components = _count_face_components(source)
    source_euler = source.euler_number
    feature_weights = _mesh_vertex_feature_weights(source)
    try:
        if np.any(feature_weights):
            reduced_vertices, reduced_faces = _simplify_mesh_pymeshlab(
                vertices, faces, max_faces, vertex_quality=feature_weights
            )
        else:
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
    reduced_components = _count_face_components(reduced)
    if reduced_components != source_components:
        raise GeneralReconstructionError("Mesh reduction changed the number of connected components")
    if source.is_watertight and not reduced.is_watertight:
        raise GeneralReconstructionError("Mesh reduction damaged watertight topology")
    if source_euler != reduced.euler_number:
        raise GeneralReconstructionError("Mesh reduction changed topology, including openings or tunnels")
    return np.asarray(reduced.vertices, dtype=np.float64), np.asarray(reduced.faces, dtype=np.int64)


def detect_geometric_primitives(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    _planar_fit_tolerance_mm: float | None = None,
    _planar_patch_cache: list[dict[str, Any]] | None = None,
    _minimum_planar_reduction_ratio: float = 0.0,
) -> dict[str, Any]:
    """Detect connected planes and cylindrical patches with sampled fit error."""
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1:] != (3,) or not len(triangles)
            or np.any(triangles < 0) or np.any(triangles >= len(points))):
        raise GeneralReconstructionError("INVALID_MESH_TOPOLOGY")

    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    fit_tolerance = (
        max(1e-6, diagonal * 0.002)
        if _planar_fit_tolerance_mm is None
        else float(_planar_fit_tolerance_mm)
    )
    if not math.isfinite(fit_tolerance) or fit_tolerance <= 0:
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_TOLERANCE")
    triangle_points = points[triangles]
    areas = 0.5 * np.linalg.norm(
        np.cross(triangle_points[:, 1] - triangle_points[:, 0],
                 triangle_points[:, 2] - triangle_points[:, 0]), axis=1
    )
    planar_patches = group_coplanar_triangle_patches(
        points, triangles, tolerance=fit_tolerance, angular_tolerance_degrees=1.0,
        minimum_faces=3 if _planar_patch_cache is not None else 2,
        minimum_export_reduction_ratio=_minimum_planar_reduction_ratio,
    )
    if _planar_patch_cache is not None:
        _planar_patch_cache.extend(planar_patches)

    planar_features = []
    for index, patch in enumerate(planar_patches):
        normal = np.asarray(patch["normal"], dtype=np.float64)
        dominant_axis = int(np.argmax(np.abs(normal)))
        if normal[dominant_axis] < 0:
            normal = -normal
        origin = np.asarray(patch["origin"], dtype=np.float64)
        face_indices = np.asarray(patch["face_indices"], dtype=np.int64)
        planar_features.append({
            "plane_id": f"plane_{index}",
            "normal": normal.tolist(),
            "distance_mm": round(float(np.dot(origin, normal)), 3),
            "cumulative_area_mm2": round(float(np.sum(areas[face_indices])), 3),
            "face_count": int(len(face_indices)),
            "max_deviation_mm": round(float(patch["max_deviation"]), 6),
            "fit_tolerance_mm": round(fit_tolerance, 6),
            "fit_kind": "SAMPLED_ESTIMATE",
        })

    cylinder_features = []
    if len(triangles) >= 8:
        mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
        adjacency = np.asarray(mesh.face_adjacency, dtype=np.int64)
        normals = np.asarray(mesh.face_normals, dtype=np.float64)
        face_areas = areas
        parent = np.arange(len(triangles), dtype=np.int64)

        def root(face_id: int) -> int:
            while parent[face_id] != face_id:
                parent[face_id] = parent[parent[face_id]]
                face_id = int(parent[face_id])
            return face_id

        smooth_dot = math.cos(math.radians(35.0))
        if len(adjacency):
            smooth_pairs = adjacency[
                np.einsum("ij,ij->i", normals[adjacency[:, 0]], normals[adjacency[:, 1]])
                >= smooth_dot
            ]
            for left_value, right_value in smooth_pairs:
                left, right = root(int(left_value)), root(int(right_value))
                if left != right:
                    parent[right] = left
        grouped_faces: dict[int, list[int]] = {}
        for face_id in range(len(triangles)):
            grouped_faces.setdefault(root(face_id), []).append(face_id)

        reference = np.eye(3, dtype=np.float64)
        for face_ids in grouped_faces.values():
            if len(face_ids) < 8:
                continue
            face_index = np.asarray(face_ids, dtype=np.int64)
            weights = face_areas[face_index]
            if not np.isfinite(weights).all() or float(weights.sum()) <= 0:
                continue
            unit_normals = normals[face_index]
            normal_covariance = (unit_normals * weights[:, None]).T @ unit_normals / weights.sum()
            eigenvalues, eigenvectors = np.linalg.eigh(normal_covariance)
            if (eigenvalues[1] <= 1e-8 or eigenvalues[0] > eigenvalues[1] * 0.15
                    or eigenvalues[1] < eigenvalues[2] * 0.08):
                continue
            axis = eigenvectors[:, 0]
            dominant = int(np.argmax(np.abs(axis)))
            if axis[dominant] < 0:
                axis = -axis
            helper_axis = reference[int(np.argmin(np.abs(reference @ axis)))]
            basis_u = np.cross(axis, helper_axis)
            basis_u /= np.linalg.norm(basis_u)
            basis_v = np.cross(axis, basis_u)
            vertex_ids = np.unique(triangles[face_index].reshape(-1))
            patch_points = points[vertex_ids]
            axial = patch_points @ axis
            planar = np.column_stack((patch_points @ basis_u, patch_points @ basis_v))
            design = np.column_stack((2.0 * planar, np.ones(len(planar))))
            try:
                fit, _, rank, _ = np.linalg.lstsq(design, np.einsum("ij,ij->i", planar, planar), rcond=None)
            except np.linalg.LinAlgError:
                continue
            if rank < 3:
                continue
            center_2d = fit[:2]
            radius_squared = float(np.dot(center_2d, center_2d) + fit[2])
            if not math.isfinite(radius_squared) or radius_squared <= 0:
                continue
            radius = math.sqrt(radius_squared)
            radial = np.linalg.norm(planar - center_2d, axis=1)
            residual = float(np.max(np.abs(radial - radius)))
            if not math.isfinite(residual):
                continue
            angles = np.mod(np.arctan2(planar[:, 1] - center_2d[1], planar[:, 0] - center_2d[0]), 2.0 * math.pi)
            sorted_angles = np.sort(angles)
            gaps = np.diff(np.concatenate((sorted_angles, sorted_angles[:1] + 2.0 * math.pi)))
            coverage = max(0.0, 2.0 * math.pi - float(np.max(gaps)))
            axis_origin = basis_u * center_2d[0] + basis_v * center_2d[1] + axis * float(np.mean(axial))
            residual_ratio = residual / max(radius, 1e-9)
            coverage_ratio = coverage / (2.0 * math.pi)
            residual_confidence = max(0.0, 1.0 - residual_ratio / 0.03)
            coverage_confidence = min(1.0, coverage_ratio / 0.5)
            axis_confidence = max(0.0, 1.0 - float(eigenvalues[0] / eigenvalues[1]) / 0.15)
            confidence = max(0.0, min(1.0, residual_confidence * coverage_confidence * axis_confidence))
            status = "PROPOSED" if confidence >= 0.65 and residual <= max(1e-3, radius * 0.02) else "UNCERTAIN"
            cylinder_features.append({
                "surface_id": f"cylinder_{len(cylinder_features)}",
                "status": status,
                "axis_direction": axis.tolist(),
                "axis_origin_mm": axis_origin.tolist(),
                "radius_mm": round(radius, 6),
                "fit_residual_mm": round(residual, 6),
                "angular_coverage_degrees": round(math.degrees(coverage), 3),
                "max_angular_gap_degrees": round(math.degrees(float(np.max(gaps))), 3),
                "axis_fit_confidence": round(axis_confidence, 4),
                "face_count": int(len(face_index)),
                "confidence": round(confidence, 4),
                "fit_kind": "SAMPLED_ESTIMATE",
            })

    return {
        "planar_faces": planar_features,
        "cylindrical_patches": cylinder_features,
        "total_surface_area_mm2": round(float(np.sum(areas)), 3),
    }


def _planar_patch_fit_tolerance(
    deviation: dict[str, Any] | None,
    diagonal: float,
) -> float:
    """Allocate a separate, review-only fit budget when simplification already fails."""
    kernel_tolerance = max(1e-7, diagonal * 1e-9)
    if not isinstance(deviation, dict):
        return kernel_tolerance
    try:
        maximum = float(deviation["max_mm"])
        allowed = float(deviation["allowed_deviation_mm"])
        spacing = float(deviation["sampling_spacing_mm"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return kernel_tolerance
    if (not all(math.isfinite(value) for value in (maximum, allowed, spacing))
            or maximum < 0 or allowed <= 0 or spacing <= 0):
        return kernel_tolerance
    if maximum > allowed:
        # The best-effort mesh already needs review. Spend a separate bounded
        # fitting budget, while keeping the original simplification warning.
        return max(kernel_tolerance, min(allowed, spacing * 0.5))
    remaining = max(0.0, allowed - maximum)
    return max(kernel_tolerance, min(remaining * 0.5, spacing * 0.1))


def _automatic_planar_patch_tolerance(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    maximum_mm: float = 0.08,
) -> float:
    """Set a conservative, density-aware fit budget for un-reduced scans."""
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not len(points)
            or triangles.ndim != 2 or triangles.shape[1:] != (3,)
            or not np.isfinite(points).all() or not math.isfinite(maximum_mm)
            or maximum_mm <= 0):
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_SETTINGS")
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    kernel_tolerance = max(1e-7, diagonal * 1e-9)
    if not len(triangles):
        return kernel_tolerance

    sample_count = min(len(triangles), 50_000)
    stride = max(1, len(triangles) // sample_count)
    sample = triangles[::stride][:sample_count]
    edges = np.stack((sample[:, [1, 2, 0]], sample), axis=2)
    lengths = np.linalg.norm(
        points[edges[:, :, 0]] - points[edges[:, :, 1]], axis=2
    ).reshape(-1)
    usable = lengths[np.isfinite(lengths) & (lengths > kernel_tolerance)]
    if not len(usable):
        return kernel_tolerance
    sample_spacing = float(np.median(usable))
    return max(kernel_tolerance, min(maximum_mm, sample_spacing * 0.1))


_OPEN_SURFACE_CANDIDATE_FACE_LIMIT = DEFAULT_REVIEWED_MESH_FACE_LIMIT


def _initial_open_surface_face_budget(
    input_faces: int,
    *,
    minimum_faces: int = 20_000,
    maximum_faces: int = _OPEN_SURFACE_CANDIDATE_FACE_LIMIT,
) -> int:
    """Choose a useful first candidate size from the source complexity.

    Dense scans start closer to the cap, avoiding repeated full-mesh reduction
    passes that cannot reach the output budget. Deviation and topology checks
    still decide whether the candidate is safe to keep.
    """
    if (isinstance(input_faces, bool) or not isinstance(input_faces, int) or input_faces < 0
            or isinstance(minimum_faces, bool) or not isinstance(minimum_faces, int)
            or isinstance(maximum_faces, bool) or not isinstance(maximum_faces, int)
            or minimum_faces < 4 or maximum_faces < minimum_faces):
        raise ValueError("INVALID_FACE_BUDGET")
    target = max(minimum_faces, math.ceil(input_faces / 2))
    steps = math.ceil(target / minimum_faces)
    return min(maximum_faces, steps * minimum_faces)


_TESSELLATED_STEP_FACE_THRESHOLD = 20_000


def _write_tessellated_open_surface_draft(
    vertices: np.ndarray,
    faces: np.ndarray,
    output_dir: Path,
    *,
    observed_open_boundaries: list[dict[str, Any]],
    simplification_deviation: dict[str, Any] | None,
    simplification_face_budget: dict[str, Any],
) -> dict[str, Any]:
    """Publish dense open scans as a checked AP242 tessellated STEP surface."""
    from .tessellated_step import export_tessellated_step

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    step_path = output_dir / "model.step"
    stl_path = output_dir / "model.stl"
    py_path = output_dir / "model.py"
    cad_json_path = output_dir / "model.cad.json"
    validation_path = output_dir / "validation.json"
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    tessellated_report = export_tessellated_step(vertices, faces, step_path)

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.export(stl_path)
    py_path.write_text(
        "# Mesh-only surface candidate.\n"
        "# model.step is AP242 tessellated geometry, not parametric B-Rep.\n"
        "import trimesh\n"
        "model = trimesh.load('model.stl', force='mesh')\n",
        encoding="utf-8",
    )

    unknown_regions = [{
        "reason": "UNOBSERVED_SOURCE_SURFACE",
        "status": "UNKNOWN",
        "open_boundary_loop_count": len(observed_open_boundaries),
    }]
    patch_report = {
        "kind": "DIRECT_TESSELLATED_SOURCE",
        "patch_count": 0,
        "candidate_patch_count": 0,
        "rejected_patch_count": 0,
        "merged_face_count": 0,
        "exported_face_count": 1,
        "triangle_count": int(len(faces)),
        "max_projection_mm": 0.0,
        "tolerance_mm": 0.0,
        "certified": False,
        "note": "Zdrojové trojúhelníky jsou zachované v AP242 STEP bez zjednodušení.",
    }
    cad_ir = {
        "schema_version": 1,
        "family": "GENERAL_ARBITRARY_TESSELLATED_SURFACE",
        "units": "mm",
        "parameters": {
            "vertex_count": int(len(vertices)),
            "triangle_count": int(len(faces)),
            "candidate_kind": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242",
            "solid_count": 0,
            "bbox_min": np.min(vertices, axis=0).tolist(),
            "bbox_max": np.max(vertices, axis=0).tolist(),
        },
        "primitives": {"planar_faces": [], "cylindrical_patches": []},
        "features": [{
            "id": "feat_tessellated_surface_1",
            "name": "Tessellated_Open_Surface",
            "operation": "GENERAL_TESSELLATED_SURFACE",
            "parameters": {"step_file": step_path.name},
        }],
        "result_feature": "feat_tessellated_surface_1",
    }
    cad_json_path.write_text(json.dumps(cad_ir, indent=2), encoding="utf-8")

    validation = {
        "status": "OPEN_SURFACE",
        "is_valid": True,
        "validation_kind": "TESSELLATED_EXCHANGE_FORMAT",
        "step_roundtrip_valid": True,
        "candidate_kind": "OPEN_SURFACE",
        "topology_backend": "TESSELLATED_AP242",
        "unknown_regions": unknown_regions,
        "observed_open_boundaries": observed_open_boundaries,
        "valid_faces_represented": int(len(faces)),
        "surface_representation": "TESSELLATED_AP242",
        "source_geometry_preserved": True,
        "tessellated_step": tessellated_report,
        "step_geometry_match": tessellated_report,
        "open_boundary_loop_count": len(observed_open_boundaries),
        "planar_patch_aggregation": patch_report,
        "simplification_deviation": simplification_deviation,
        "simplification_face_budget": simplification_face_budget,
        "volume_mm3": None,
        "solid_count": 0,
        "certified": False,
        "note": "Validovaný AP242 síťový povrch; nejde o parametrické B-Rep ani uzavřené těleso.",
    }
    validation_path.write_text(
        json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {
        "status": "SUCCESS",
        "is_valid": True,
        "candidate_kind": "OPEN_SURFACE",
        "surface_representation": "TESSELLATED_AP242",
        "planar_patch_aggregation": patch_report,
        "tessellated_step": tessellated_report,
        "solid_count": 0,
        "volume_mm3": None,
        "files": {
            "step": str(step_path),
            "stl": str(stl_path),
            "py": str(py_path),
            "cad_json": str(cad_json_path),
            "validation": str(validation_path),
        },
    }


def prepare_open_surface_draft(raw: bytes, kind: str, scale_mm: float, output_dir: Path) -> dict[str, Any]:
    """Create a checked open-surface draft without inventing missing surfaces."""
    import io
    import tempfile
    from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh

    if kind not in ('stl','obj','ply') or not math.isfinite(scale_mm) or scale_mm <= 0:
        raise GeneralReconstructionError('INVALID_INPUT')
    pipeline_start = time.perf_counter()
    stage_timings: dict[str, float] = {}
    try:
        stage_start = time.perf_counter()
        mesh=trimesh.load(io.BytesIO(raw),file_type=kind,process=False)
        if not isinstance(mesh,trimesh.Trimesh) or len(mesh.faces)==0:
            raise GeneralReconstructionError('TOPOLOGY_REQUIRED')
        if len(mesh.faces)>2_000_000:
            raise GeneralReconstructionError('MESH_TOO_COMPLEX')
        stage_timings['input_load'] = time.perf_counter() - stage_start
        input_vertices=np.asarray(mesh.vertices,dtype=np.float64)
        input_faces=np.asarray(mesh.faces,dtype=np.int64)
        input_vertex_count=len(input_vertices)
        stage_start = time.perf_counter()
        vertices,faces,deduplication_backend=deduplicate_mesh(
            input_vertices,
            input_faces,
            prefer_gpu=prefer_gpu_mesh_deduplication(
                input_vertices,min_gpu_vertices=1_000_000
            ),
            min_gpu_vertices=1_000_000,
        )
        vertices*=scale_mm
        stage_timings['vertex_deduplication'] = time.perf_counter() - stage_start
        stage_start = time.perf_counter()
        _,counts,edge_topology_backend=mesh_edge_incidence(
            faces,vertex_count=len(vertices)
        )
        if np.any(counts>2):
            raise GeneralReconstructionError(
                'NONMANIFOLD_MESH',
                details={
                    'status': 'INVALID_GEOMETRY',
                    'nonmanifold_edges': int(np.count_nonzero(counts > 2)),
                    'boundary_edges': int(np.count_nonzero(counts == 1)),
                    'maximum_edge_incidence': int(counts.max(initial=0)),
                    'edge_topology_backend': edge_topology_backend,
                },
            )
        if not np.any(counts==1):
            raise GeneralReconstructionError('SOURCE_NOT_OPEN_SURFACE')
        stage_timings['source_topology'] = time.perf_counter() - stage_start
        stage_start = time.perf_counter()
        initial_face_budget=_initial_open_surface_face_budget(len(faces))
        if len(faces) > _OPEN_SURFACE_CANDIDATE_FACE_LIMIT:
            # Keep the raw scan as the first reviewable surface candidate.
            # Lossy QEM can take longer than AP242 export and still exceed the
            # sampled deviation limit; users can request simplification later.
            prepared={
                'vertices':vertices.copy(),
                'faces':faces.copy(),
                'deviation':None,
                'face_budget':{
                    'initial':initial_face_budget,
                    'used':len(faces),
                    'maximum':_OPEN_SURFACE_CANDIDATE_FACE_LIMIT,
                    'refinements':0,
                    'ceiling_reached':True,
                    'strategy':'SOURCE_PRESERVED',
                },
            }
        else:
            prepared=prepare_with_adaptive_face_budget(
                prepare_reviewed_mesh,
                vertices,
                faces,
                initial_faces=initial_face_budget,
                maximum_faces=_OPEN_SURFACE_CANDIDATE_FACE_LIMIT,
                return_best_effort_at_cap=True,
                all_vertices_referenced=(kind=='stl'),
            )
        source_geometry_preserved=(
            np.array_equal(prepared['vertices'],vertices)
            and np.array_equal(prepared['faces'],faces)
        )
        prepared_face_budget=prepared.setdefault('face_budget',{})
        prepared_face_budget['candidate_face_count']=int(len(prepared['faces']))
        prepared_face_budget['reduction_applied']=not source_geometry_preserved
        stage_timings['quality_limited_reduction'] = time.perf_counter() - stage_start
        stage_start = time.perf_counter()
        prepared_edges,prepared_counts,_=mesh_edge_incidence(
            prepared['faces'],vertex_count=len(prepared['vertices'])
        )
        observed_open_boundaries=open_boundary_envelopes(
            prepared['vertices'],prepared_edges[prepared_counts==1]
        )
        stage_timings['candidate_topology_and_boundaries'] = time.perf_counter() - stage_start
        deviation=prepared.get('deviation') or {}
        diagonal=float(np.linalg.norm(np.ptp(prepared['vertices'],axis=0)))
        fit_tolerance=_planar_patch_fit_tolerance(deviation,diagonal)
        kernel_tolerance=max(1e-7,diagonal*1e-9)
        if not isinstance(prepared.get('deviation'),dict):
            fit_tolerance=_automatic_planar_patch_tolerance(
                prepared['vertices'],prepared['faces']
            )
        analytic_fit_requested=fit_tolerance>kernel_tolerance*1.01
        stage_start = time.perf_counter()
        if (len(prepared['faces']) >= _TESSELLATED_STEP_FACE_THRESHOLD
                and not analytic_fit_requested):
            # The checked AP242 roundtrip validates the source mesh directly;
            # serializing and reloading an intermediate STL here repeated the
            # same geometry check and added several seconds on dense scans.
            stage_timings['stl_roundtrip'] = 0.0
            result=_write_tessellated_open_surface_draft(
                prepared['vertices'], prepared['faces'], output_dir,
                observed_open_boundaries=observed_open_boundaries,
                simplification_deviation=prepared['deviation'],
                simplification_face_budget=prepared['face_budget'],
            )
        else:
            candidate=trimesh.Trimesh(vertices=prepared['vertices'],faces=prepared['faces'],process=False)
            with tempfile.TemporaryDirectory(prefix='scan2cad-open-input-') as tmp:
                path=Path(tmp)/'surface.stl'
                candidate.export(path)
                roundtrip_start=time.perf_counter()
                reloaded=trimesh.load(path,file_type='stl',force='mesh',process=True)
                if (len(reloaded.faces)!=len(candidate.faces) or reloaded.euler_number!=candidate.euler_number or
                        not np.allclose(reloaded.triangles,candidate.triangles,rtol=0,
                                        atol=max(1e-8,diagonal*1e-7))):
                    raise GeneralReconstructionError('MESH_EXPORT_CHANGED_GEOMETRY')
                stage_timings['stl_roundtrip'] = time.perf_counter() - roundtrip_start
                result=reconstruct_arbitrary_scan(
                    path, output_dir, scale_mm=1., sewing_tolerance=1e-6,
                    max_faces=prepared['face_budget']['used'],
                    planar_patch_tolerance_mm=fit_tolerance,
                    cylindrical_patch_tolerance_mm=fit_tolerance,
                )
        stage_timings['cad_surface_candidate'] = time.perf_counter() - stage_start
        if result['status']!='SUCCESS' or result['candidate_kind']!='OPEN_SURFACE':
            raise GeneralReconstructionError('OPEN_SURFACE_VALIDATION_FAILED')
        unknown=[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}]
        validation_path=output_dir/'validation.json'
        validation=json.loads(validation_path.read_text(encoding='utf-8'))
        validation.update({'status':'OPEN_SURFACE','certified':False,'volume_mm3':None,
                           'unknown_regions':unknown,'observed_open_boundaries':observed_open_boundaries,
                           'simplification_deviation':prepared['deviation'],
                           'source_geometry_preserved':source_geometry_preserved,
                           'simplification_face_budget':prepared['face_budget'],
                           'planar_patch_aggregation':result.get('planar_patch_aggregation',{
                               'patch_count':0,'merged_face_count':0,
                               'exported_face_count':len(prepared['faces']),
                               'max_projection_mm':0.0,'tolerance_mm':fit_tolerance,
                           }),
                           'mesh_preprocessing':{
                               'vertex_deduplication_backend':deduplication_backend,
                               'edge_topology_backend':edge_topology_backend,
                               'input_vertex_count':input_vertex_count,
                               'unique_vertex_count':len(vertices),
                               'source_geometry_preserved':source_geometry_preserved,
                           }})
        if prepared.get('quality_review'):
            validation['simplification_quality_review']=prepared['quality_review']
        stage_start = time.perf_counter()
        validation_path.write_text(json.dumps(validation,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        stage_timings['validation_report'] = time.perf_counter() - stage_start
        stage_timings['total'] = time.perf_counter() - pipeline_start
        validation['stage_timings_seconds'] = stage_timings
        validation_path.write_text(json.dumps(validation,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        return {'status':'OPEN_SURFACE','unknown_regions':unknown,
                'observed_open_boundaries':observed_open_boundaries,
                'surface_representation':result.get('surface_representation',
                                                    validation.get('surface_representation')),
                'simplification_deviation':prepared['deviation'],
                'surface_representation':validation.get('surface_representation'),
                'simplification_face_budget':prepared['face_budget'],
                'planar_patch_aggregation':validation['planar_patch_aggregation'],
                'mesh_preprocessing':validation['mesh_preprocessing'],
                'stage_timings_seconds':stage_timings,
                'simplification_quality_review':prepared.get('quality_review'),
                'validation':validation}
    except GeneralReconstructionError:
        raise
    except (ValueError,TypeError,IndexError) as exc:
        raise GeneralReconstructionError(str(exc)) from exc


def _filter_planar_patches_with_conflicting_projections(
    vertices: np.ndarray,
    planar_patches: list[dict[str, Any]],
    *,
    conflict_tolerance: float = 1e-7,
    max_projection_mm: float = 0.0,
) -> tuple[list[dict[str, Any]], int, dict[int, np.ndarray]]:
    """Snap shared vertices to consistent plane intersections within a scan tolerance."""
    points = np.asarray(vertices, dtype=np.float64)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not np.isfinite(points).all()
            or not math.isfinite(conflict_tolerance) or conflict_tolerance < 0
            or not math.isfinite(max_projection_mm) or max_projection_mm < 0):
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_SETTINGS")

    planes_by_vertex: dict[int, list[tuple[int, np.ndarray, float]]] = {}
    for patch_index, patch in enumerate(planar_patches):
        origin = np.asarray(patch["origin"], dtype=np.float64)
        normal = np.asarray(patch["normal"], dtype=np.float64)
        vertex_ids = np.asarray(patch["vertex_indices"], dtype=np.int64)
        normal_length = float(np.linalg.norm(normal))
        if (origin.shape != (3,) or normal.shape != (3,) or not np.isfinite(origin).all()
                or not np.isfinite(normal).all() or normal_length <= np.finfo(float).eps
                or vertex_ids.ndim != 1 or np.any(vertex_ids < 0)
                or np.any(vertex_ids >= len(points))):
            raise GeneralReconstructionError("INVALID_PLANAR_PATCH_GEOMETRY")
        normal = normal / normal_length
        offset = float(np.dot(origin, normal))
        for vertex_id in vertex_ids:
            planes_by_vertex.setdefault(int(vertex_id), []).append(
                (patch_index, normal, offset)
            )

    rejected: set[int] = set()
    projected_by_vertex: dict[int, np.ndarray] = {}
    for vertex_id, planes in planes_by_vertex.items():
        source = points[vertex_id]
        constraints = np.asarray([normal for _, normal, _ in planes])
        offsets = np.asarray([offset for _, _, offset in planes])
        displacement, _, _, _ = np.linalg.lstsq(
            constraints, offsets - constraints @ source, rcond=None
        )
        projected = source + displacement
        residual = np.abs(constraints @ projected - offsets)
        movement = float(np.linalg.norm(displacement))
        if (not np.isfinite(projected).all()
                or np.any(residual > conflict_tolerance)
                or movement > max_projection_mm + conflict_tolerance):
            rejected.update(patch_index for patch_index, _, _ in planes)
        else:
            projected_by_vertex[vertex_id] = projected

    selected = [patch for index, patch in enumerate(planar_patches) if index not in rejected]
    selected_indices = {index for index in range(len(planar_patches)) if index not in rejected}
    selected_vertices = {
        vertex_id for index in selected_indices
        for vertex_id in planar_patches[index]["vertex_indices"]
    }
    projected_by_vertex = {
        vertex_id: point for vertex_id, point in projected_by_vertex.items()
        if vertex_id in selected_vertices
    }
    return selected, len(rejected), projected_by_vertex


def _make_analytic_cylinder_face(vertices: np.ndarray, fit: dict[str, Any]):
    """Build a finite, open cylindrical face from a complete fitted side scan."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Ax3, gp_Cylinder, gp_Dir, gp_Pnt

    points = np.asarray(vertices, dtype=np.float64)
    axis = np.asarray(fit["axis_direction"], dtype=np.float64)
    origin = np.asarray(fit["axis_origin_mm"], dtype=np.float64)
    radius = float(fit["radius_mm"])
    helper = np.eye(3)[int(np.argmin(np.abs(np.eye(3) @ axis)))]
    x_direction = np.cross(axis, helper)
    x_direction /= np.linalg.norm(x_direction)
    axial = (points - origin) @ axis
    cylinder = gp_Cylinder(
        gp_Ax3(gp_Pnt(*origin), gp_Dir(*axis), gp_Dir(*x_direction)), radius
    )
    maker = BRepBuilderAPI_MakeFace(
        cylinder, 0.0, 2.0 * math.pi, float(np.min(axial)), float(np.max(axial))
    )
    if not maker.IsDone():
        raise GeneralReconstructionError("CYLINDRICAL_FACE_BUILD_FAILED")
    return maker.Face()


def _brep_boundary_loop_count(shape) -> int:
    """Count open boundary components, excluding periodic surface seam edges."""
    from OCP.BRep import BRep_Tool

    vertex_parent: dict[int, int] = {}

    def find(vertex_id: int) -> int:
        vertex_parent.setdefault(vertex_id, vertex_id)
        root = vertex_id
        while vertex_parent[root] != root:
            root = vertex_parent[root]
        while vertex_parent[vertex_id] != vertex_id:
            next_id = vertex_parent[vertex_id]
            vertex_parent[vertex_id] = root
            vertex_id = next_id
        return root

    for face in shape.Faces():
        for edge in face.Edges():
            if BRep_Tool.IsClosed_s(edge.wrapped, face.wrapped):
                continue
            vertex_ids = [int(vertex.hashCode()) for vertex in edge.Vertices()]
            if not vertex_ids:
                continue
            first = find(vertex_ids[0])
            for vertex_id in vertex_ids[1:]:
                other = find(vertex_id)
                if first != other:
                    vertex_parent[other] = first
    return len({find(vertex_id) for vertex_id in vertex_parent})


def _analytic_cylinder_geometry_report(shape, fit: dict[str, Any], vertices: np.ndarray) -> dict[str, Any]:
    """Verify STEP retained one cylindrical surface and its fitted open bounds."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder

    faces = shape.Faces()
    if len(faces) != 1:
        return {"matches": False, "reason": "CYLINDRICAL_FACE_COUNT_MISMATCH"}
    surface = BRepAdaptor_Surface(faces[0].wrapped, True)
    if surface.GetType() != GeomAbs_Cylinder:
        return {"matches": False, "reason": "STEP_SURFACE_NOT_CYLINDRICAL"}
    cylinder = surface.Cylinder()
    expected_axis = np.asarray(fit["axis_direction"], dtype=np.float64)
    expected_origin = np.asarray(fit["axis_origin_mm"], dtype=np.float64)
    actual_axis = np.asarray(cylinder.Axis().Direction().Coord(), dtype=np.float64)
    actual_origin = np.asarray(cylinder.Axis().Location().Coord(), dtype=np.float64)
    axis_alignment = abs(float(np.dot(expected_axis, actual_axis)))
    axis_offset = float(np.linalg.norm(np.cross(expected_origin - actual_origin, actual_axis)))
    radius_deviation = abs(float(cylinder.Radius()) - float(fit["radius_mm"]))
    points = np.asarray(vertices, dtype=np.float64)
    axial = (points - actual_origin) @ actual_axis
    relative = points - actual_origin - np.outer(axial, actual_axis)
    radial_deviation = float(np.max(np.abs(np.linalg.norm(relative, axis=1) - cylinder.Radius())))
    axial_outside = max(
        float(surface.FirstVParameter() - np.min(axial)),
        float(np.max(axial) - surface.LastVParameter()),
        0.0,
    )
    max_deviation = max(axis_offset, radius_deviation, radial_deviation, axial_outside)
    return {
        "matches": bool(axis_alignment >= 1.0 - 1e-7 and max_deviation <= 1e-5),
        "surface_type": "CYLINDER",
        "radius_mm": float(cylinder.Radius()),
        "axis_alignment": axis_alignment,
        "max_sample_deviation_mm": max_deviation,
        "axial_outside_mm": axial_outside,
    }


def _edge_connected_face_components(faces: np.ndarray) -> list[list[int]]:
    """Partition faces by shared edges; point-only contacts stay separate shells."""
    triangles = np.asarray(faces, dtype=np.int64)
    parent = np.arange(len(triangles), dtype=np.int64)
    rank = np.zeros(len(triangles), dtype=np.uint8)

    def find(face_index: int) -> int:
        root = face_index
        while int(parent[root]) != root:
            root = int(parent[root])
        while face_index != root:
            next_face = int(parent[face_index])
            parent[face_index] = root
            face_index = next_face
        return root

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return
        if rank[left_root] < rank[right_root]:
            left_root, right_root = right_root, left_root
        parent[right_root] = left_root
        if rank[left_root] == rank[right_root]:
            rank[left_root] += 1

    edge_owners: dict[tuple[int, int], int] = {}
    edge_counts: dict[tuple[int, int], int] = {}
    for face_index, triangle in enumerate(triangles):
        for left_value, right_value in (
            (triangle[0], triangle[1]),
            (triangle[1], triangle[2]),
            (triangle[2], triangle[0]),
        ):
            left, right = int(left_value), int(right_value)
            edge = (min(left, right), max(left, right))
            count = edge_counts.get(edge, 0) + 1
            if count > 2:
                raise GeneralReconstructionError("NONMANIFOLD_EDGE_IN_INDEXED_SHELL")
            edge_counts[edge] = count
            previous = edge_owners.get(edge)
            if previous is None:
                edge_owners[edge] = face_index
            else:
                union(previous, face_index)

    groups: dict[int, list[int]] = {}
    for face_index in range(len(triangles)):
        groups.setdefault(find(face_index), []).append(face_index)
    return sorted(groups.values(), key=lambda group: group[0])


def _make_indexed_surface_shell(
    vertices: np.ndarray,
    faces: np.ndarray,
    planar_patches: list[dict[str, Any]],
    *,
    projected_vertices: dict[int, np.ndarray] | None = None,
) -> tuple[Any, int, list[list[int]], dict[str, Any], np.ndarray]:
    """Build a shared-edge shell, replacing only reviewed planar regions."""
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    patches_by_face: dict[int, dict[str, Any]] = {}
    for patch in planar_patches:
        for face_index in patch["face_indices"]:
            if face_index in patches_by_face:
                raise GeneralReconstructionError("OVERLAPPING_PLANAR_PATCHES")
            patches_by_face[int(face_index)] = patch

    projected = vertices.copy()
    if projected_vertices is None:
        projections: dict[int, list[np.ndarray]] = {}
        for patch in planar_patches:
            origin = np.asarray(patch["origin"], dtype=np.float64)
            normal = np.asarray(patch["normal"], dtype=np.float64)
            normal = normal / np.linalg.norm(normal)
            ids = np.asarray(patch["vertex_indices"], dtype=np.int64)
            patch_points = vertices[ids]
            projected_patch = patch_points - np.outer((patch_points - origin) @ normal, normal)
            for vertex_id, point in zip(ids, projected_patch):
                projections.setdefault(int(vertex_id), []).append(point)
        for vertex_id, rows in projections.items():
            if any(np.linalg.norm(rows[0] - row) > 1e-7 for row in rows[1:]):
                raise GeneralReconstructionError("CONFLICTING_PLANAR_PATCH_PROJECTIONS")
            projected[vertex_id] = np.mean(rows, axis=0)
    else:
        for vertex_id, point in projected_vertices.items():
            point = np.asarray(point, dtype=np.float64)
            if (vertex_id < 0 or vertex_id >= len(vertices) or point.shape != (3,)
                    or not np.isfinite(point).all()):
                raise GeneralReconstructionError("INVALID_PLANAR_PATCH_PROJECTION")
            projected[vertex_id] = point

    def make_wire(loop: list[int]):
        wire = BRepBuilderAPI_MakeWire()
        for index, left in enumerate(loop):
            wire.Add(edge_for(int(left), int(loop[(index + 1) % len(loop)])))
        if not wire.IsDone():
            raise GeneralReconstructionError("PLANAR_PATCH_WIRE_FAILED")
        return wire.Wire()

    def oriented_loops(patch: dict[str, Any]):
        origin = np.asarray(patch["origin"], dtype=np.float64)
        normal = np.asarray(patch["normal"], dtype=np.float64)
        reference = np.asarray([1.0, 0.0, 0.0])
        if abs(float(np.dot(reference, normal))) > 0.9:
            reference = np.asarray([0.0, 1.0, 0.0])
        u = np.cross(reference, normal)
        u /= np.linalg.norm(u)
        v = np.cross(normal, u)

        def signed_area(loop: list[int]) -> float:
            points_2d = np.column_stack((
                (projected[loop] - origin) @ u,
                (projected[loop] - origin) @ v,
            ))
            return float(np.sum(
                points_2d[:, 0] * np.roll(points_2d[:, 1], -1)
                - np.roll(points_2d[:, 0], -1) * points_2d[:, 1]
            ) * 0.5)

        loops = [list(map(int, loop)) for loop in patch["boundary_loops"]]
        areas = [abs(signed_area(loop)) for loop in loops]
        outer_index = int(np.argmax(areas))
        ordered = []
        for index, loop in enumerate(loops):
            area = signed_area(loop)
            want_positive = index == outer_index
            if (area > 0) != want_positive:
                loop.reverse()
            ordered.append(loop)
        return ordered, origin, normal, outer_index

    patch_face_ids = set(patches_by_face)
    face_groups: list[list[int]] = []
    shell_shapes = []
    components = _edge_connected_face_components(faces)
    face_component = {
        face_index: component_index
        for component_index, component in enumerate(components)
        for face_index in component
    }
    component_patches: dict[int, list[dict[str, Any]]] = {}
    for patch in planar_patches:
        patch_components = {face_component[int(index)] for index in patch["face_indices"]}
        if len(patch_components) != 1:
            raise GeneralReconstructionError("PLANAR_PATCH_SPANS_DISCONNECTED_COMPONENTS")
        component_patches.setdefault(next(iter(patch_components)), []).append(patch)

    for component_index, component_faces in enumerate(components):
        component_vertices = np.unique(faces[component_faces])
        indexed_vertices = {
            int(index): BRepBuilderAPI_MakeVertex(gp_Pnt(*projected[index])).Vertex()
            for index in component_vertices
        }
        indexed_edges = {}

        def edge_for(left: int, right: int):
            key = (min(left, right), max(left, right))
            if key not in indexed_edges:
                indexed_edges[key] = BRepBuilderAPI_MakeEdge(
                    indexed_vertices[key[0]], indexed_vertices[key[1]]
                ).Edge()
            edge = indexed_edges[key]
            return TopoDS.Edge_s(edge.Reversed()) if left > right else edge

        builder = BRep_Builder()
        shell = TopoDS_Shell()
        builder.MakeShell(shell)
        for patch in component_patches.get(component_index, []):
            loops, origin, normal, outer_index = oriented_loops(patch)
            outer_wire = make_wire(loops[outer_index])
            face_builder = BRepBuilderAPI_MakeFace(
                gp_Pln(gp_Pnt(*origin), gp_Dir(*normal)), outer_wire, True
            )
            for index, loop in enumerate(loops):
                if index != outer_index:
                    face_builder.Add(make_wire(loop))
            face_builder.Build()
            if not face_builder.IsDone():
                raise GeneralReconstructionError("PLANAR_PATCH_FACE_FAILED")
            builder.Add(shell, face_builder.Face())
            face_groups.append(sorted({vertex for loop in loops for vertex in loop}))

        for face_index in component_faces:
            if face_index in patch_face_ids:
                continue
            triangle = faces[face_index]
            wire = BRepBuilderAPI_MakeWire()
            for left_value, right_value in (
                (int(triangle[0]), int(triangle[1])),
                (int(triangle[1]), int(triangle[2])),
                (int(triangle[2]), int(triangle[0])),
            ):
                wire.Add(edge_for(left_value, right_value))
            if not wire.IsDone():
                raise GeneralReconstructionError("Triangle wire could not be represented")
            face_builder = BRepBuilderAPI_MakeFace(wire.Wire())
            if not face_builder.IsDone():
                raise GeneralReconstructionError("Triangle face could not be represented")
            builder.Add(shell, face_builder.Face())
            face_groups.append([int(value) for value in triangle])
        shell_shapes.append(shell)

    if len(shell_shapes) == 1:
        result_shape = shell_shapes[0]
    else:
        result_shape = TopoDS_Compound()
        compound_builder = BRep_Builder()
        compound_builder.MakeCompound(result_shape)
        for shell in shell_shapes:
            compound_builder.Add(result_shape, shell)

    max_projection = float(np.max(np.linalg.norm(projected - vertices, axis=1)))
    stats = {
        "kind": "SAMPLED_ESTIMATE",
        "patch_count": len(planar_patches),
        "shell_count": len(shell_shapes),
        "merged_face_count": int(sum(len(patch["face_indices"]) for patch in planar_patches)),
        "exported_face_count": len(face_groups),
        "max_projection_mm": max_projection,
        "certified": False,
        "note": "Odchylka projekce od triangulovaného skenu; nikoli kalibrované měření.",
    }
    return result_shape, len(faces), face_groups, stats, projected


def _make_indexed_surface_shell_preserving_boundaries(
    vertices: np.ndarray,
    faces: np.ndarray,
    planar_patches: list[dict[str, Any]],
    *,
    projected_vertices: dict[int, np.ndarray] | None,
    source_boundary_count: int,
    boundary_count,
) -> tuple[Any, int, list[list[int]], dict[str, Any], np.ndarray]:
    """Keep triangulated source geometry when planar aggregation changes open edges."""
    try:
        result = _make_indexed_surface_shell(
            vertices, faces, planar_patches, projected_vertices=projected_vertices
        )
    except GeneralReconstructionError as exc:
        if not planar_patches:
            raise
        result = _make_indexed_surface_shell(vertices, faces, [], projected_vertices={})
        result[3]["build_fallback_reason"] = str(exc)
        result[3]["patch_count"] = 0
        result[3]["merged_face_count"] = 0
        return result

    if boundary_count(result[0]) == source_boundary_count:
        return result
    if not planar_patches:
        raise GeneralReconstructionError("Sewing changed open mesh boundaries")

    fallback = _make_indexed_surface_shell(vertices, faces, [], projected_vertices={})
    if boundary_count(fallback[0]) != source_boundary_count:
        raise GeneralReconstructionError("Sewing changed open mesh boundaries")
    fallback[3]["build_fallback_reason"] = "PLANAR_PATCH_CHANGED_OPEN_BOUNDARIES"
    fallback[3]["patch_count"] = 0
    fallback[3]["merged_face_count"] = 0
    return fallback


def reconstruct_arbitrary_scan(
    input_path: Path,
    output_dir: Path,
    scale_mm: float = 1.0,
    sewing_tolerance: float = 1e-2,
    max_faces: int = 25000,
    planar_patch_tolerance_mm: float = 0.0,
    cylindrical_patch_tolerance_mm: float = 0.0,
) -> dict[str, Any]:
    """Build a checked STEP draft from a triangle scan, preserving dense open scans.

    Closed meshes may produce a solid B-Rep. Dense open scans remain observed
    tessellated surfaces; this function never fills their unknown boundaries.
    """
    if not HAS_OCP:
        raise GeneralReconstructionError("OpenCASCADE (OCP) and CadQuery required for B-Rep reconstruction")
    if (not math.isfinite(planar_patch_tolerance_mm)
            or planar_patch_tolerance_mm < 0):
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_TOLERANCE")
    if (not math.isfinite(cylindrical_patch_tolerance_mm)
            or cylindrical_patch_tolerance_mm < 0):
        raise GeneralReconstructionError("INVALID_CYLINDRICAL_PATCH_TOLERANCE")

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

    point_cloud_surface = None
    if faces is None or len(faces) == 0:
        from .pointcloud_surface import PointCloudSurfaceError, reconstruct_point_cloud_surface

        try:
            vertices, faces, point_cloud_surface = reconstruct_point_cloud_surface(vertices)
        except PointCloudSurfaceError as exc:
            raise GeneralReconstructionError(
                f'POINT_CLOUD_TOPOLOGY_REQUIRED:{exc}',
                details={"surface_reconstruction": {"status": "NEEDS_CLARIFICATION", "reason_code": str(exc)}},
            ) from exc

    # Do not reduce a dense open scan to the default B-Rep face budget before
    # export. That loses scan detail while still producing only an open shell.
    # AP242 tessellated STEP preserves the observed triangles and leaves the
    # unobserved surface explicitly unknown.
    fit_floor=max(1e-7,float(np.linalg.norm(np.ptp(vertices,axis=0)))*1e-9)
    analytic_fit_requested=(
        planar_patch_tolerance_mm>fit_floor*1.01
        or cylindrical_patch_tolerance_mm>fit_floor*1.01
    )
    if len(faces) >= _TESSELLATED_STEP_FACE_THRESHOLD and not analytic_fit_requested:
        source_edges, source_edge_counts, _ = mesh_edge_incidence(
            faces, vertex_count=len(vertices)
        )
        if np.any(source_edge_counts > 2):
            raise GeneralReconstructionError("NONMANIFOLD_MESH")
        boundary_edges = source_edges[source_edge_counts == 1]
        if len(boundary_edges):
            return _write_tessellated_open_surface_draft(
                vertices,
                faces,
                output_dir,
                observed_open_boundaries=open_boundary_envelopes(
                    vertices, boundary_edges
                ),
                simplification_deviation=None,
                simplification_face_budget={
                    "initial": len(faces),
                    "used": len(faces),
                    "maximum": len(faces),
                    "refinements": 0,
                    "ceiling_reached": False,
                    "reduction_applied": False,
                },
            )

    # Reduce dense meshes with topology-aware edge collapses. Stride sampling
    # (faces[::N]) creates artificial holes and disconnected shells.
    if len(faces) > max_faces:
        vertices, faces = reduce_triangle_mesh(vertices, faces, max_faces)

    candidate_planar_patches: list[dict[str, Any]] = []
    reusable_planar_fit = planar_patch_tolerance_mm > fit_floor * 1.01
    primitives = detect_geometric_primitives(
        vertices,
        faces,
        _planar_fit_tolerance_mm=(
            planar_patch_tolerance_mm if reusable_planar_fit else None
        ),
        _planar_patch_cache=(candidate_planar_patches if reusable_planar_fit else None),
        _minimum_planar_reduction_ratio=(
            DEFAULT_MINIMUM_EXPORT_REDUCTION_RATIO if reusable_planar_fit else 0.0
        ),
    )

    # Open manifold scans can be represented as a compound of exact triangle
    # faces. Sewing these faces adds quadratic work without adding CAD surfaces.
    t0 = time.time()
    source_edges, source_edge_counts, topology_count_backend = mesh_edge_incidence(
        faces, vertex_count=len(vertices)
    )
    source_boundary_count = int(np.count_nonzero(source_edge_counts == 1))
    use_indexed_open_shell = source_boundary_count > 0 and not np.any(source_edge_counts > 2)
    source_open_regions = open_boundary_envelopes(
        vertices, source_edges[source_edge_counts == 1]
    ) if source_boundary_count else []
    cylinder_fit = None
    if len(primitives["cylindrical_patches"]) == 1:
        proposed = primitives["cylindrical_patches"][0]
        boundary_loops = [region for region in source_open_regions if region["boundary_type"] == "LOOP"]
        max_gap = math.radians(float(proposed["max_angular_gap_degrees"]))
        boundary_sagitta = float(proposed["radius_mm"]) * (1.0 - math.cos(max_gap * 0.5))
        total_fit_deviation = float(proposed["fit_residual_mm"]) + boundary_sagitta
        if (use_indexed_open_shell and proposed["status"] == "PROPOSED"
                and proposed["face_count"] == len(faces)
                and len(source_open_regions) == 2 and len(boundary_loops) == 2
                and cylindrical_patch_tolerance_mm > 0
                and total_fit_deviation <= cylindrical_patch_tolerance_mm):
            cylinder_fit = {**proposed, "boundary_sagitta_mm": boundary_sagitta,
                            "max_deviation_mm": total_fit_deviation,
                            "tolerance_mm": cylindrical_patch_tolerance_mm}
    analytic_cylinder = cylinder_fit is not None
    if analytic_cylinder:
        topology_backend = "ANALYTIC_CYLINDER_OPEN_SURFACE"
    else:
        topology_backend = "INDEXED_EDGE_SHELL" if use_indexed_open_shell else "OPEN_CASCADE_SEWING"
    surface_representation = "ANALYTIC_CYLINDER" if analytic_cylinder else "TRIANGULATED_FALLBACK"
    sewing = None if use_indexed_open_shell else BRepBuilderAPI_Sewing(sewing_tolerance)
    valid_faces_count = 0
    step_face_groups = None
    step_vertices = vertices
    planar_patch_stats = {
        "kind": "SAMPLED_ESTIMATE",
        "patch_count": 0,
        "candidate_patch_count": 0,
        "rejected_patch_count": 0,
        "merged_face_count": 0,
        "exported_face_count": len(faces),
        "max_projection_mm": 0.0,
        "tolerance_mm": planar_patch_tolerance_mm,
        "certified": False,
        "note": "Odchylka projekce od triangulovaného skenu; nikoli kalibrované měření.",
    }
    cylinder_geometry_report = None

    def boundary_count(shape):
        counts = Counter(edge.hashCode() for face in shape.Faces() for edge in face.Edges())
        return sum(count == 1 for count in counts.values())

    if analytic_cylinder:
        sewed_shape = _make_analytic_cylinder_face(vertices, cylinder_fit)
        valid_faces_count = len(faces)
        planar_patch_stats.update({
            "merged_face_count": len(faces),
            "exported_face_count": 1,
            "max_projection_mm": cylinder_fit["max_deviation_mm"],
            "cylindrical_patch_count": 1,
            "cylindrical_patch_fit": cylinder_fit,
        })
        sewed_cq = cq.Shape(sewed_shape)
    elif use_indexed_open_shell:
        candidate_patches = candidate_planar_patches
        patches, rejected_patch_count, projected_vertices = (
            _filter_planar_patches_with_conflicting_projections(
                vertices, candidate_patches,
                max_projection_mm=planar_patch_tolerance_mm,
            )
        )
        patches, _, patch_skip_reason = select_planar_patches_for_export(
            patches,
            total_face_count=len(faces),
            minimum_reduction_ratio=DEFAULT_MINIMUM_EXPORT_REDUCTION_RATIO,
        )
        if (len(faces) >= _TESSELLATED_STEP_FACE_THRESHOLD
                and not analytic_cylinder and not patches):
            return _write_tessellated_open_surface_draft(
                vertices,
                faces,
                output_dir,
                observed_open_boundaries=source_open_regions,
                simplification_deviation=None,
                simplification_face_budget={
                    "initial": len(faces),
                    "used": len(faces),
                    "maximum": max_faces,
                    "refinements": 0,
                    "reduction_applied": False,
                    "strategy": "SOURCE_PRESERVED",
                },
            )
        if not patches:
            projected_vertices = {}
        else:
            surface_representation="HYBRID_ANALYTIC_PLANAR_PATCHES"
        sewed_shape, valid_faces_count, step_face_groups, planar_stats, step_vertices = (
            _make_indexed_surface_shell_preserving_boundaries(
                vertices,
                faces,
                patches,
                projected_vertices=projected_vertices,
                source_boundary_count=source_boundary_count,
                boundary_count=lambda shape: boundary_count(cq.Shape(shape)),
            )
        )
        planar_patch_stats.update(planar_stats)
        planar_patch_stats["candidate_patch_count"] = len(candidate_patches)
        planar_patch_stats["rejected_patch_count"] = rejected_patch_count
        planar_patch_stats["efficiency_skipped"] = patch_skip_reason is not None
        if patch_skip_reason:
            planar_patch_stats["skipped_reason"] = patch_skip_reason
        if rejected_patch_count:
            planar_patch_stats["rejected_reason"] = "CONFLICTING_PLANAR_PATCH_PROJECTIONS"
        sewed_cq = cq.Shape(sewed_shape)
    else:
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
        sewed_cq = cq.Shape(sewed_shape)

    if valid_faces_count != len(faces):
        raise GeneralReconstructionError("Some input triangles could not be represented as CAD faces")
    expected_face_count = planar_patch_stats["exported_face_count"]
    if len(sewed_cq.Faces()) != expected_face_count:
        raise GeneralReconstructionError("B-Rep changed the number of surface faces")
    if analytic_cylinder:
        observed_boundary_loops = _brep_boundary_loop_count(sewed_cq)
        expected_boundary_loops = len(source_open_regions)
        if observed_boundary_loops != expected_boundary_loops:
            raise GeneralReconstructionError("ANALYTIC_CYLINDER_CHANGED_OPEN_BOUNDARIES")
        cylinder_geometry_report = _analytic_cylinder_geometry_report(
            sewed_cq, cylinder_fit, vertices
        )
        if not cylinder_geometry_report["matches"]:
            raise GeneralReconstructionError("ANALYTIC_CYLINDER_GEOMETRY_VALIDATION_FAILED")
    elif boundary_count(sewed_cq) != source_boundary_count:
        raise GeneralReconstructionError("Sewing changed open mesh boundaries")
    signature_tolerance = max(
        1e-7, float(np.linalg.norm(np.ptp(vertices, axis=0))) * 1e-9
    )
    step_geometry_report = None
    if analytic_cylinder:
        step_geometry_report = cylinder_geometry_report
    elif use_indexed_open_shell:
        step_geometry_report = _step_surface_geometry_report(
            step_vertices, step_face_groups, sewed_cq, tolerance=signature_tolerance
        )
        if (not step_geometry_report["matches"] or
                boundary_count(sewed_cq) != source_boundary_count):
            raise GeneralReconstructionError("Indexed edge shell changed source geometry")

    # Find shell and make solid
    explorer = TopExp_Explorer(sewed_shape, TopAbs_SHELL)
    solid_obj = None
    shells = []
    if not use_indexed_open_shell:
        while explorer.More():
            shells.append(TopoDS.Shell_s(explorer.Current()))
            explorer.Next()
        if len(shells) == 1 and len(cq.Shape(shells[0]).Faces()) == len(faces) and BRep_Tool.IsClosed_s(shells[0]):
            solid_maker = BRepBuilderAPI_MakeSolid(shells[0])
            if solid_maker.IsDone():
                solid_obj = solid_maker.Solid()

    if solid_obj is not None:
        shape = cq.Shape(solid_obj)
    elif use_indexed_open_shell:
        shape = sewed_cq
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
        if not imported_step.isValid():
            raise GeneralReconstructionError("STEP_ROUNDTRIP_SHAPE_INVALID")
        if len(imported_step.Faces()) != expected_face_count:
            raise GeneralReconstructionError("STEP_ROUNDTRIP_FACE_COUNT_MISMATCH")
        if analytic_cylinder:
            step_geometry_report = _analytic_cylinder_geometry_report(
                imported_step, cylinder_fit, vertices
            )
            imported_boundary_loops = _brep_boundary_loop_count(imported_step)
            if (not step_geometry_report["matches"]
                    or imported_boundary_loops != len(source_open_regions)):
                raise GeneralReconstructionError("STEP_ROUNDTRIP_CYLINDER_GEOMETRY_MISMATCH")
            step_roundtrip_valid = True
        elif use_indexed_open_shell:
            step_geometry_report = _step_surface_geometry_report(
                step_vertices, step_face_groups, imported_step, tolerance=signature_tolerance
            )
            if not step_geometry_report["matches"]:
                raise GeneralReconstructionError(
                    "STEP_ROUNDTRIP_TRIANGLE_GEOMETRY_MISMATCH:"
                    f"{step_geometry_report['unmatched_face_count']}:"
                    f"{step_geometry_report['max_vertex_deviation_mm']}:{signature_tolerance}"
                )
            imported_boundary_count = boundary_count(imported_step)
            if imported_boundary_count != source_boundary_count:
                raise GeneralReconstructionError(
                    f"STEP_ROUNDTRIP_BOUNDARY_MISMATCH:{source_boundary_count}:{imported_boundary_count}"
                )
            step_roundtrip_valid = True
        else:
            step_roundtrip_valid = boundary_count(imported_step) == source_boundary_count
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
    cad_ir = {
        "schema_version": 1,
        "family": "GENERAL_ARBITRARY_BREP",
        "units": "mm",
        "parameters": {
            "vertex_count": int(len(vertices)),
            "face_count": int(len(faces)),
            "valid_faces_sewn": int(valid_faces_count if not use_indexed_open_shell else 0),
            "valid_faces_represented": int(valid_faces_count),
            "topology_backend": topology_backend,
            "bbox_min": b_min,
            "bbox_max": b_max,
            "volume_mm3": vol,
            "candidate_kind": "SOLID" if solid_count else "OPEN_SURFACE",
            "surface_representation": surface_representation,
            "point_cloud_surface_reconstruction": point_cloud_surface,
            "exported_face_count": len(shape.Faces()),
            "planar_patch_aggregation": planar_patch_stats,
            "total_surface_area_mm2": primitives["total_surface_area_mm2"],
            "detected_planes_count": len(primitives["planar_faces"]),
            "detected_cylinders_count": len(primitives["cylindrical_patches"]),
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
        "topology_backend": topology_backend,
        "unknown_regions": ([] if solid_count else [{
            "reason": "UNOBSERVED_SOURCE_SURFACE",
            "status": "UNKNOWN",
            "open_boundary_loop_count": len(source_open_regions),
        }]),
        "point_cloud_surface_reconstruction": point_cloud_surface,
        "sewing_performed": not use_indexed_open_shell,
        "valid_faces_represented": int(valid_faces_count),
        "topology_count_backend": topology_count_backend,
        "step_geometry_tolerance_mm": signature_tolerance,
        "step_geometry_match": step_geometry_report,
        "surface_representation": surface_representation,
        "cylindrical_patch_fit": cylinder_fit,
        "open_boundary_loop_count": len(source_open_regions),
        "planar_patch_aggregation": planar_patch_stats,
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
        "point_cloud_surface_reconstruction": point_cloud_surface,
        "planar_patch_aggregation": planar_patch_stats,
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
