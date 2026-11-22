"""Convert supported triangle meshes to checked B-Rep solids or open surfaces."""
from __future__ import annotations
import hashlib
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
    GPU_MESH_CLUSTER_MIN_FACES,
    GPU_MESH_DEDUP_MIN_VERTICES,
    deduplicate_mesh,
    mesh_edge_incidence,
    prefer_gpu_mesh_deduplication,
)
from .mesh_components import (
    component_boundary_signature,
    component_euler_signature,
    connected_face_components,
)
from .mesh_quality_budget import (
    DEFAULT_REVIEWED_MESH_FACE_LIMIT,
    FaceBudgetExhausted,
    prepare_with_adaptive_face_budget,
)
from .planar_patches import (
    DEFAULT_MINIMUM_EXPORT_REDUCTION_RATIO,
    group_coplanar_triangle_patches,
    select_planar_patches_for_export,
)
from .geometry_evidence import (
    build_scan_feature_graph,
    build_geometry_evidence,
    select_reconstruction_strategy,
    stable_geometry_feature_id,
)
from .geometry import GeometryError, circle_feature_evidence
from .mesh_sections import validate_automatic_mesh_sections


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
    source_component_count, source_component_labels = connected_face_components(
        len(source.faces), np.asarray(source.face_adjacency, dtype=np.int64)
    )
    source_components = source_component_count
    source_component_euler = component_euler_signature(faces, source_component_labels)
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
    reduced_component_count, reduced_component_labels = connected_face_components(
        len(reduced.faces), np.asarray(reduced.face_adjacency, dtype=np.int64)
    )
    reduced_components = reduced_component_count
    if reduced_components != source_components:
        raise GeneralReconstructionError("Mesh reduction changed the number of connected components")
    if component_euler_signature(reduced_faces, reduced_component_labels) != source_component_euler:
        raise GeneralReconstructionError("Mesh reduction changed topology within a connected component")
    source_boundary = component_boundary_signature(faces, source_component_labels)
    reduced_boundary = component_boundary_signature(reduced_faces, reduced_component_labels)
    if reduced_boundary != source_boundary:
        raise GeneralReconstructionError("Mesh reduction changed boundary topology")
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

    fit_tolerance = (
        _automatic_planar_patch_tolerance(points, triangles)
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
        max_deviation = float(patch["max_deviation"])
        rms_deviation = float(patch["rms_deviation"])
        fit_error_ratio = min(1.0, max_deviation / fit_tolerance)
        fit_confidence = max(0.0, min(1.0, 1.0 - rms_deviation / fit_tolerance))
        support_points = points[np.unique(triangles[face_indices])]
        feature_id = stable_geometry_feature_id("plane", {
            "normal": np.round(normal, 6).tolist(),
            "distance_mm": round(float(np.dot(origin, normal)), 6),
            "centroid_mm": np.round(np.mean(support_points, axis=0), 6).tolist(),
            "area_mm2": round(float(np.sum(areas[face_indices])), 3),
        })
        planar_features.append({
            "plane_id": f"plane_{index}",
            "feature_id": feature_id,
            "normal": normal.tolist(),
            "distance_mm": round(float(np.dot(origin, normal)), 3),
            "cumulative_area_mm2": round(float(np.sum(areas[face_indices])), 3),
            "face_count": int(len(face_indices)),
            "max_deviation_mm": round(max_deviation, 6),
            "fit_residual_mm": round(max_deviation, 6),
            "fit_residual_rms_mm": round(rms_deviation, 6),
            "fit_error_ratio": round(fit_error_ratio, 6),
            "confidence": round(fit_confidence, 4),
            "confidence_basis": "ONE_MINUS_RMS_RESIDUAL_OVER_FIT_TOLERANCE",
            "fit_tolerance_mm": fit_tolerance,
            "support_face_indices": [int(face_index) for face_index in face_indices],
            "fit_kind": "SAMPLED_ESTIMATE",
        })

    cylinder_features = []
    circular_features = []
    hole_features = []
    face_adjacency = np.empty((0, 2), dtype=np.int64)
    normals = np.empty((0, 3), dtype=np.float64)
    orientation_sign = 0.0
    if len(triangles) >= 8:
        mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
        adjacency = np.asarray(mesh.face_adjacency, dtype=np.int64)
        face_adjacency = adjacency
        normals = np.asarray(mesh.face_normals, dtype=np.float64)
        face_areas = areas
        mesh_volume = float(mesh.volume)
        if (mesh.is_watertight and mesh.is_winding_consistent and mesh.body_count == 1
                and math.isfinite(mesh_volume) and abs(mesh_volume) > 1e-12):
            orientation_sign = math.copysign(1.0, mesh_volume)
        oriented_single_body = bool(
            mesh.is_watertight
            and mesh.is_winding_consistent
            and mesh.body_count == 1
            and math.isfinite(mesh_volume)
            and mesh_volume > 0.0
        )
        smooth_dot = math.cos(math.radians(35.0))
        if len(adjacency):
            smooth_pairs = adjacency[
                np.einsum("ij,ij->i", normals[adjacency[:, 0]], normals[adjacency[:, 1]])
                >= smooth_dot
            ]
        else:
            smooth_pairs = np.empty((0, 2), dtype=np.int64)
        _, component_labels = connected_face_components(len(triangles), smooth_pairs)
        face_order = np.argsort(component_labels, kind="stable")
        ordered_labels = component_labels[face_order]
        group_starts = np.r_[0, np.flatnonzero(ordered_labels[1:] != ordered_labels[:-1]) + 1]
        group_ends = np.r_[group_starts[1:], len(face_order)]

        reference = np.eye(3, dtype=np.float64)
        for group_start, group_end in zip(group_starts, group_ends):
            if group_end - group_start < 8:
                continue
            face_index = face_order[group_start:group_end]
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
            try:
                circle_fit = circle_feature_evidence(
                    planar,
                    support_face_indices=[int(value) for value in face_index],
                    fit_tolerance_mm=fit_tolerance,
                )
            except (GeometryError, np.linalg.LinAlgError):
                continue
            center_2d = np.asarray(circle_fit["center_mm"], dtype=np.float64)
            radius = float(circle_fit["radius_mm"])
            radial = np.linalg.norm(planar - center_2d, axis=1)
            residual = float(np.max(np.abs(radial - radius)))
            if not math.isfinite(residual):
                continue
            angles = np.mod(np.arctan2(planar[:, 1] - center_2d[1], planar[:, 0] - center_2d[0]), 2.0 * math.pi)
            sorted_angles = np.sort(angles)
            gaps = np.diff(np.concatenate((sorted_angles, sorted_angles[:1] + 2.0 * math.pi)))
            coverage = max(0.0, 2.0 * math.pi - float(np.max(gaps)))
            axis_origin = basis_u * center_2d[0] + basis_v * center_2d[1] + axis * float(np.mean(axial))
            circle_feature = dict(circle_fit)
            circle_feature["feature_id"] = stable_geometry_feature_id("circle_section", {
                "axis_direction": np.round(axis, 6).tolist(),
                "plane_origin_mm": np.round(axis_origin, 6).tolist(),
                "basis_u": np.round(basis_u, 6).tolist(),
                "basis_v": np.round(basis_v, 6).tolist(),
                "center_mm": np.round(center_2d, 6).tolist(),
                "radius_mm": round(radius, 6),
            })
            circle_feature.update({
                "axis_direction": axis.tolist(),
                "plane_origin_mm": axis_origin.tolist(),
                "basis_u": basis_u.tolist(),
                "basis_v": basis_v.tolist(),
                "fit_basis": "SEGMENTED_CYLINDRICAL_MESH_PATCH_CROSS_SECTION",
            })
            circular_features.append(circle_feature)
            feature_id = stable_geometry_feature_id("cylinder", {
                "axis_direction": np.round(axis, 6).tolist(),
                "axis_origin_mm": np.round(axis_origin, 6).tolist(),
                "radius_mm": round(radius, 6),
                "axial_extent_mm": [round(float(np.min(axial)), 6), round(float(np.max(axial)), 6)],
            })
            residual_ratio = residual / max(radius, 1e-9)
            coverage_ratio = coverage / (2.0 * math.pi)
            residual_confidence = max(0.0, 1.0 - residual_ratio / 0.03)
            coverage_confidence = min(1.0, coverage_ratio / 0.5)
            axis_confidence = max(0.0, 1.0 - float(eigenvalues[0] / eigenvalues[1]) / 0.15)
            confidence = max(0.0, min(1.0, residual_confidence * coverage_confidence * axis_confidence))
            residual_limit = min(fit_tolerance, max(1e-3, radius * 0.02))
            status = "PROPOSED" if confidence >= 0.65 and residual <= residual_limit else "UNCERTAIN"
            face_centers = triangle_points[face_index].mean(axis=1)
            face_radial = face_centers - axis_origin
            face_radial -= np.outer(face_radial @ axis, axis)
            radial_lengths = np.linalg.norm(face_radial, axis=1)
            valid_radial = radial_lengths > 1e-12
            if valid_radial.all():
                radial_directions = face_radial / radial_lengths[:, None]
                radial_normal_alignment = float(np.average(
                    np.einsum("ij,ij->i", unit_normals, radial_directions), weights=weights
                ))
            else:
                radial_normal_alignment = 0.0
            cylinder_features.append({
                "surface_id": f"cylinder_{len(cylinder_features)}",
                "feature_id": feature_id,
                "status": status,
                "axis_direction": axis.tolist(),
                "axis_origin_mm": axis_origin.tolist(),
                "radius_mm": round(radius, 6),
                "fit_tolerance_mm": fit_tolerance,
                "fit_residual_mm": round(residual, 6),
                "angular_coverage_degrees": round(math.degrees(coverage), 3),
                "max_angular_gap_degrees": round(math.degrees(float(np.max(gaps))), 3),
                "axis_fit_confidence": round(axis_confidence, 4),
                "confidence_basis": "RESIDUAL_COVERAGE_AND_AXIS_EIGENVALUE_HEURISTIC",
                "face_count": int(len(face_index)),
                "confidence": round(confidence, 4),
                "support_face_indices": [int(face_id) for face_id in face_index],
                "fit_kind": "SAMPLED_ESTIMATE",
            })
            if (oriented_single_body and status == "PROPOSED"
                    and radial_normal_alignment <= -0.8
                    and math.degrees(coverage) >= 270.0):
                hole_features.append({
                    "feature_id": stable_geometry_feature_id("hole_candidate", {
                        "axis_direction": np.round(axis, 6).tolist(),
                        "axis_origin_mm": np.round(axis_origin, 6).tolist(),
                        "radius_mm": round(radius, 6),
                        "axial_extent_mm": [round(float(np.min(axial)), 6), round(float(np.max(axial)), 6)],
                        "inward_radial_normal_alignment": round(radial_normal_alignment, 6),
                    }),
                    "status": "PROPOSED",
                    "radius_mm": round(radius, 6),
                    "axis_direction": axis.tolist(),
                    "axis_origin_mm": axis_origin.tolist(),
                    "fit_basis": "CLOSED_ORIENTED_SINGLE_BODY_INWARD_CYLINDRICAL_PATCH",
                    "confidence": round(confidence * min(1.0, abs(radial_normal_alignment)), 4),
                    "confidence_basis": "CLOSED_MESH_ORIENTATION_AND_CYLINDER_FIT_HEURISTIC",
                    "fit_residual_mm": round(residual, 6),
                    "fit_residual_rms_mm": circle_fit["fit_residual_rms_mm"],
                    "fit_error_ratio": round(min(1.0, residual / fit_tolerance), 6),
                    "fit_tolerance_mm": fit_tolerance,
                    "angular_coverage_degrees": round(math.degrees(coverage), 3),
                    "uncertainty_mm": circle_fit["fit_residual_mm"],
                    "support_face_indices": [int(face_id) for face_id in face_index],
                })
    else:
        mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
        normals = np.asarray(mesh.face_normals, dtype=np.float64)
        face_adjacency = np.asarray(mesh.face_adjacency, dtype=np.int64)

    # Re-segment original facets with a strict normal-change threshold; the
    # export-oriented planar grouping intentionally tolerates scan noise and
    # can absorb shallow rounded transitions into their planar supports.
    fillets, grooves = _detect_mesh_transition_evidence(
        points, triangles, areas, face_adjacency, normals, orientation_sign, fit_tolerance
    )
    pockets = _detect_pockets_evidence(planar_features, normals)
    hole_fillet_combos = _detect_hole_fillet_combos(hole_features, fillets)

    face_to_features: dict[int, set[str]] = {}
    for feature_group in (planar_features, cylinder_features, pockets, hole_fillet_combos):
        for feature in feature_group:
            for face_index in feature["support_face_indices"]:
                face_to_features.setdefault(face_index, set()).add(feature["feature_id"])
    adjacent_features = set()
    for left_face, right_face in face_adjacency:
        for left_feature in face_to_features.get(int(left_face), ()):
            for right_feature in face_to_features.get(int(right_face), ()):
                if left_feature != right_feature:
                    adjacent_features.add(tuple(sorted((left_feature, right_feature))))

    return {
        "planar_faces": planar_features,
        "cylindrical_patches": cylinder_features,
        "circular_patches": circular_features,
        "holes": hole_features,
        "fillets": fillets,
        "grooves": grooves,
        "pockets": pockets,
        "hole_fillet_combos": hole_fillet_combos,
        "feature_adjacency": [
            {"source": source, "target": target, "relation": "ADJACENT_ON_SCAN"}
            for source, target in sorted(adjacent_features)
        ],
        "total_surface_area_mm2": round(float(np.sum(areas)), 3),
    }


def _detect_pockets_evidence(
    planar_features: list[dict[str, Any]], normals: np.ndarray | None = None
) -> list[dict[str, Any]]:
    """Detect recessed pocket features from planar face pairs (§24, S2C-051/053)."""
    pockets: list[dict[str, Any]] = []
    if len(planar_features) < 2:
        return pockets
    for idx, f_floor in enumerate(planar_features):
        n_floor = np.asarray(f_floor.get("normal", [0, 0, 1]), dtype=np.float64)
        floor_faces = list(f_floor.get("support_face_indices", []))
        if not floor_faces:
            continue
        n_floor_facets = None
        if normals is not None and len(normals) > 0 and max(floor_faces) < len(normals):
            avg_fn = np.mean(normals[floor_faces], axis=0)
            fn_norm = float(np.linalg.norm(avg_fn))
            if fn_norm > 1e-6:
                n_floor_facets = avg_fn / fn_norm

        for jdx, f_top in enumerate(planar_features):
            if idx == jdx:
                continue
            n_top = np.asarray(f_top.get("normal", [0, 0, 1]), dtype=np.float64)
            top_faces = list(f_top.get("support_face_indices", []))
            if not top_faces:
                continue

            # If mesh facet normals are available, verify floor and top outward normals align (both pointing out of pocket)
            if n_floor_facets is not None and normals is not None and len(normals) > 0 and max(top_faces) < len(normals):
                avg_tn = np.mean(normals[top_faces], axis=0)
                tn_norm = float(np.linalg.norm(avg_tn))
                if tn_norm > 1e-6:
                    n_top_facets = avg_tn / tn_norm
                    if float(np.dot(n_floor_facets, n_top_facets)) < 0.7:
                        # Opposing faces (e.g. opposite sides of a box) have dot ~ -1.0; reject them
                        continue

            if float(np.dot(n_floor, n_top)) > 0.98:
                dist_floor = float(f_floor.get("distance_mm", 0.0))
                dist_top = float(f_top.get("distance_mm", 0.0))
                # Compute signed depth along outward normal
                if n_floor_facets is not None:
                    facet_dir = np.sign(np.dot(n_floor_facets, n_floor))
                    depth = (dist_top - dist_floor) * facet_dir
                else:
                    depth = dist_top - dist_floor

                if depth > 0.8:
                    pocket_id = f"pocket_{f_floor['feature_id'].removeprefix('plane_')}"
                    pockets.append({
                        "feature_id": pocket_id,
                        "kind": "POCKET",
                        "status": "PROPOSED",
                        "depth_mm": round(depth, 4),
                        "floor_plane_id": f_floor["feature_id"],
                        "reference_plane_id": f_top["feature_id"],
                        "normal": n_floor.tolist(),
                        "distance_mm": dist_floor,
                        "confidence": 0.9,
                        "fit_residual_mm": f_floor.get("fit_residual_mm", 0.05),
                        "uncertainty_mm": 0.05,
                        "support_face_indices": floor_faces,
                    })
                    break
    return pockets


def _detect_hole_fillet_combos(
    hole_features: list[dict[str, Any]], fillets: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Detect hole + fillet transition combinations (§24, S2C-051/053)."""
    combos: list[dict[str, Any]] = []
    for h in hole_features:
        h_orig = np.asarray(h.get("axis_origin_mm", [0, 0, 0]), dtype=np.float64)
        h_faces = set(h.get("support_face_indices", []))
        for f in fillets:
            f_orig = np.asarray(f.get("axis_origin_mm", [0, 0, 0]), dtype=np.float64)
            f_faces = set(f.get("support_face_indices", []))
            dist = float(np.linalg.norm(h_orig - f_orig))
            if dist < 8.0 or (f_faces and h_faces and bool(f_faces & h_faces)):
                combo_id = f"combo_{h['feature_id']}_{f['feature_id']}"
                combos.append({
                    "feature_id": combo_id,
                    "kind": "HOLE_WITH_FILLET",
                    "status": "PROPOSED",
                    "hole_feature_id": h["feature_id"],
                    "fillet_feature_id": f["feature_id"],
                    "hole_radius_mm": h.get("radius_mm"),
                    "fillet_radius_mm": f.get("radius_mm"),
                    "confidence": 0.95,
                    "fit_residual_mm": max(float(h.get("fit_residual_mm", 0.05)), float(f.get("fit_residual_mm", 0.05))),
                    "uncertainty_mm": 0.05,
                    "support_face_indices": sorted(list(h_faces | f_faces)),
                })
    return combos


def _detect_mesh_transition_evidence(
    points: np.ndarray,
    triangles: np.ndarray,
    areas: np.ndarray,
    face_adjacency: np.ndarray,
    normals: np.ndarray,
    orientation_sign: float,
    fit_tolerance: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(face_adjacency) < 8:
        return [], []
    triangle_points = points[triangles]
    centroids = triangle_points.mean(axis=1)
    face_left, face_right = face_adjacency.T
    angle_alignments = np.abs(np.einsum("ij,ij->i", normals[face_left], normals[face_right]))
    face_angles = np.degrees(np.arccos(np.clip(angle_alignments, -1.0, 1.0)))
    flat_pairs = face_adjacency[face_angles <= 0.1]
    _, flat_labels = connected_face_components(len(triangles), flat_pairs)
    canonical_normals = normals.copy()
    dominant_axes = np.argmax(np.abs(canonical_normals), axis=1)
    signs = np.sign(canonical_normals[np.arange(len(normals)), dominant_axes])
    canonical_normals *= np.where(signs < 0.0, -1.0, 1.0)[:, None]
    strict_supports = []
    for label in np.unique(flat_labels):
        face_indices = np.flatnonzero(flat_labels == label)
        if len(face_indices) < 2:
            continue
        weights = areas[face_indices]
        if not np.isfinite(weights).all() or float(weights.sum()) <= 0.0:
            continue
        normal = np.average(canonical_normals[face_indices], axis=0, weights=weights)
        normal_length = float(np.linalg.norm(normal))
        if normal_length <= 1e-8:
            continue
        normal /= normal_length
        normal_spread = np.degrees(np.arccos(np.clip(np.abs(canonical_normals[face_indices] @ normal), -1.0, 1.0)))
        if float(np.max(normal_spread)) > 0.1:
            continue
        origin = np.average(centroids[face_indices], axis=0, weights=weights)
        if float(np.max(np.abs((centroids[face_indices] - origin) @ normal))) > fit_tolerance:
            continue
        outward_normal = None
        if orientation_sign:
            outward_normal = np.average(
                normals[face_indices] * orientation_sign, axis=0, weights=weights
            )
            outward_length = float(np.linalg.norm(outward_normal))
            if outward_length <= 1e-8:
                continue
            outward_normal /= outward_length
        strict_supports.append({
            "face_indices": face_indices,
            "normal": normal,
            "outward_normal": outward_normal,
            "origin": origin,
            "area_mm2": float(np.sum(weights)),
        })
    face_to_support: dict[int, int] = {}
    patch_normals = []
    patch_centroids = []
    patch_areas = []
    for support_index, support in enumerate(strict_supports):
        face_indices = support["face_indices"]
        for face_index in face_indices:
            face_to_support[int(face_index)] = support_index
        patch_normals.append(support["normal"])
        patch_centroids.append(support["origin"])
        patch_areas.append(support["area_mm2"])
    if len(strict_supports) < 4:
        return [], []
    patch_normals = np.asarray(patch_normals, dtype=np.float64)
    patch_centroids = np.asarray(patch_centroids, dtype=np.float64)
    patch_areas = np.asarray(patch_areas, dtype=np.float64)
    patch_pairs = set()
    for (left_face, right_face), angle in zip(face_adjacency, face_angles):
        left_patch = face_to_support.get(int(left_face))
        right_patch = face_to_support.get(int(right_face))
        if left_patch is None or right_patch is None or left_patch == right_patch:
            continue
        if 1.0 <= angle <= 35.0:
            patch_pairs.add(tuple(sorted((left_patch, right_patch))))
    if not patch_pairs:
        return [], []
    patch_pairs = np.asarray(sorted(patch_pairs), dtype=np.int64)
    _, labels = connected_face_components(len(strict_supports), patch_pairs)
    patch_neighbors = [set() for _ in strict_supports]
    for left_patch, right_patch in patch_pairs:
        patch_neighbors[int(left_patch)].add(int(right_patch))
        patch_neighbors[int(right_patch)].add(int(left_patch))

    reference = np.eye(3, dtype=np.float64)
    candidates: dict[str, dict[str, Any]] = {}
    for label in np.unique(labels):
        patch_component = np.flatnonzero(labels == label)
        if len(patch_component) < 4:
            continue
        median_area = float(np.median(patch_areas[patch_component]))
        transition_patches = np.asarray([
            patch_index for patch_index in patch_component
            if not (
                len(patch_neighbors[patch_index]) <= 1
                and patch_areas[patch_index] > median_area * 4.0
            )
        ], dtype=np.int64)
        if len(transition_patches) < 4:
            continue
        component = transition_patches
        weights = patch_areas[component]
        if not np.isfinite(weights).all() or float(weights.sum()) <= 0.0:
            continue
        component_normals = patch_normals[component]
        covariance = (component_normals * weights[:, None]).T @ component_normals / weights.sum()
        eigenvalues, eigenvectors = np.linalg.eigh(covariance)
        if eigenvalues[1] <= 1e-8 or eigenvalues[0] > eigenvalues[1] * 0.15:
            continue
        axis = eigenvectors[:, 0]
        dominant = int(np.argmax(np.abs(axis)))
        if axis[dominant] < 0.0:
            axis = -axis
        helper_axis = reference[int(np.argmin(np.abs(reference @ axis)))]
        basis_u = np.cross(axis, helper_axis)
        basis_u /= np.linalg.norm(basis_u)
        basis_v = np.cross(axis, basis_u)
        basis = np.column_stack((basis_u, basis_v))
        face_centers_2d = patch_centroids[component] @ basis
        face_normals_2d = component_normals @ basis
        normal_lengths = np.linalg.norm(face_normals_2d, axis=1)
        valid = normal_lengths > 1e-8
        face_normals_2d[valid] /= normal_lengths[valid, None]
        component = component[valid]
        face_centers_2d = face_centers_2d[valid]
        face_normals_2d = face_normals_2d[valid]
        if len(component) < 4:
            continue

        pair_positions = np.arange(len(component))
        if len(pair_positions) > 64:
            pair_positions = np.linspace(0, len(pair_positions) - 1, 64, dtype=int)
        best_center = None
        best_inliers = None
        best_score = (-1, math.inf)
        for first_position in range(len(pair_positions)):
            first = pair_positions[first_position]
            for second in pair_positions[first_position + 1:]:
                first_normal = face_normals_2d[first]
                second_normal = face_normals_2d[second]
                matrix = np.column_stack((first_normal, -second_normal))
                if abs(float(np.linalg.det(matrix))) < math.sin(math.radians(2.0)):
                    continue
                try:
                    along_normals = np.linalg.solve(
                        matrix, face_centers_2d[second] - face_centers_2d[first]
                    )
                except np.linalg.LinAlgError:
                    continue
                center = face_centers_2d[first] + first_normal * along_normals[0]
                line_residuals = np.abs(
                    (face_centers_2d - center)[:, 0] * face_normals_2d[:, 1]
                    - (face_centers_2d - center)[:, 1] * face_normals_2d[:, 0]
                )
                inliers = line_residuals <= fit_tolerance
                count = int(np.count_nonzero(inliers))
                rms = float(np.sqrt(np.mean(np.square(line_residuals[inliers])))) if count else math.inf
                score = (count, rms)
                if score[0] > best_score[0] or (score[0] == best_score[0] and score[1] < best_score[1]):
                    best_center, best_inliers, best_score = center, inliers, score
        if best_center is None or best_inliers is None or best_score[0] < max(4, math.ceil(len(component) * 0.6)):
            continue

        radial = np.linalg.norm(face_centers_2d - best_center, axis=1)
        radius = float(np.median(radial[best_inliers]))
        if not math.isfinite(radius) or radius <= fit_tolerance:
            continue
        profile_mask = best_inliers & (np.abs(radial - radius) <= fit_tolerance)
        profile_patches = component[profile_mask]
        profile_faces = np.asarray([
            face_index
            for patch_index in profile_patches
            for face_index in strict_supports[int(patch_index)]["face_indices"]
        ], dtype=np.int64)
        if len(profile_faces) < 8:
            continue
        profile_vertex_ids = np.unique(triangles[profile_faces].reshape(-1))
        profile_points_2d = points[profile_vertex_ids] @ basis
        vertex_radial = np.linalg.norm(profile_points_2d - best_center, axis=1)
        residual = float(np.max(np.abs(vertex_radial - radius)))
        if not math.isfinite(residual) or residual > fit_tolerance:
            continue
        profile_angles = np.mod(
            np.arctan2(profile_points_2d[:, 1] - best_center[1], profile_points_2d[:, 0] - best_center[0]),
            2.0 * math.pi,
        )
        sorted_angles = np.sort(profile_angles)
        gaps = np.diff(np.r_[sorted_angles, sorted_angles[0] + 2.0 * math.pi])
        coverage = math.degrees(2.0 * math.pi - float(np.max(gaps)))
        if coverage < 90.0 - 1e-3 or coverage > 240.0:
            continue

        inlier_residuals = radial[profile_mask] - radius
        jacobian = np.column_stack((
            (best_center[0] - face_centers_2d[profile_mask, 0]) / radial[profile_mask],
            (best_center[1] - face_centers_2d[profile_mask, 1]) / radial[profile_mask],
            -np.ones(len(inlier_residuals)),
        ))
        variance = float(np.dot(inlier_residuals, inlier_residuals) / max(1, len(inlier_residuals) - 3))
        parameter_covariance = variance * np.linalg.pinv(jacobian.T @ jacobian)
        uncertainty = float(math.sqrt(max(0.0, parameter_covariance[2, 2])))
        axial = centroids[profile_faces] @ axis
        axis_origin = basis @ best_center + axis * float(np.mean(axial))
        feature_id = stable_geometry_feature_id("mesh_transition_profile", {
            "axis_direction": np.round(axis, 6).tolist(),
            "axis_origin_mm": np.round(axis_origin, 6).tolist(),
            "radius_mm": round(radius, 6),
        })
        candidates[feature_id] = {
            "feature_id": feature_id,
            "axis_direction": axis.tolist(),
            "axis_origin_mm": axis_origin.tolist(),
            "radius_mm": radius,
            "angular_coverage_degrees": coverage,
            "fit_residual_mm": residual,
            "fit_tolerance_mm": fit_tolerance,
            "uncertainty_mm": uncertainty,
            "support_face_indices": sorted(int(value) for value in profile_faces),
        }

    fillets: list[dict[str, Any]] = []
    grooves: list[dict[str, Any]] = []
    for candidate in candidates.values():
        transition_faces = set(candidate["support_face_indices"])
        axis = np.asarray(candidate["axis_direction"], dtype=np.float64)
        axis_origin = np.asarray(candidate["axis_origin_mm"], dtype=np.float64)
        contacts: dict[int, int] = {}
        for left_face, right_face in face_adjacency:
            left_face, right_face = int(left_face), int(right_face)
            if left_face in transition_faces and right_face in face_to_support:
                support_index = face_to_support[right_face]
            elif right_face in transition_faces and left_face in face_to_support:
                support_index = face_to_support[left_face]
            else:
                continue
            contacts[support_index] = contacts.get(support_index, 0) + 1
        supports = []
        for support_index, contact_count in contacts.items():
            support = strict_supports[support_index]
            if transition_faces.intersection(int(value) for value in support["face_indices"]):
                continue
            normal = np.asarray(support["normal"], dtype=np.float64)
            if abs(float(np.dot(axis, normal))) > 0.15:
                continue
            origin = np.asarray(support["origin"], dtype=np.float64)
            outward_normal = support["outward_normal"]
            if outward_normal is None:
                continue
            signed_distance = float(np.dot(axis_origin - origin, outward_normal))
            supports.append((normal, signed_distance, contact_count, outward_normal, origin))
        radius = candidate["radius_mm"]
        tolerance = candidate["fit_tolerance_mm"]
        fillet_supports = [
            support for support in supports
            if support[1] < 0.0
            and abs(abs(support[1]) - radius) <= max(tolerance * 2.0, radius * 0.15)
        ]
        groove_supports = [
            support for support in supports
            if abs(support[1]) <= max(tolerance * 2.0, radius * 0.1)
        ]
        is_fillet = any(
            abs(float(np.dot(left[0], right[0]))) <= math.cos(math.radians(45.0))
            for index, left in enumerate(fillet_supports)
            for right in fillet_supports[index + 1:]
        )
        is_groove = (
            candidate["angular_coverage_degrees"] >= 110.0
            and any(
                abs(float(np.dot(left[0], right[0]))) >= math.cos(math.radians(5.0))
                and float(np.median(
                    (points[np.unique(triangles[list(transition_faces)].reshape(-1))] - left[4])
                    @ left[3]
                )) < -tolerance
                for index, left in enumerate(groove_supports)
                for right in groove_supports[index + 1:]
            )
        )
        if is_fillet == is_groove:
            continue
        profile_confidence = max(0.0, 1.0 - candidate["fit_residual_mm"] / tolerance)
        coverage_confidence = min(1.0, candidate["angular_coverage_degrees"] / 70.0)
        candidate.update({
            "kind": "FILLET" if is_fillet else "GROOVE",
            "status": "PROPOSED" if profile_confidence * coverage_confidence >= 0.65 else "UNCERTAIN",
            "confidence": round(profile_confidence * coverage_confidence, 4),
            "confidence_basis": "RADIAL_PROFILE_RESIDUAL_AND_SUPPORT_COVERAGE_HEURISTIC",
            "uncertainty_basis": "MESH_PROFILE_RADIUS_COVARIANCE_HEURISTIC_NOT_METROLOGY",
            "fit_basis": "ORIGINAL_MESH_TRANSITION_FACETS_AND_NEIGHBORING_PLANAR_SUPPORTS",
        })
        (fillets if is_fillet else grooves).append(candidate)
    return fillets, grooves


def infer_observed_cylinder_operation(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> dict[str, Any] | None:
    """Propose a cylinder only when observed patches cover one closed mesh."""
    if source_is_closed is not True or not isinstance(primitives, dict):
        return None
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    cylinders = primitives.get("cylindrical_patches", [])
    planes = primitives.get("planar_faces", [])
    if (points.ndim != 2 or points.shape[1:] != (3,)
            or triangles.ndim != 2 or triangles.shape[1:] != (3,)
            or len(cylinders) != 1 or len(planes) != 2):
        return None

    cylinder = cylinders[0]
    if (cylinder.get("status") != "PROPOSED"
            or float(cylinder.get("confidence", 0.0)) < 0.95
            or float(cylinder.get("angular_coverage_degrees", 0.0)) < 350.0
            or float(cylinder.get("max_angular_gap_degrees", math.inf)) > 10.0):
        return None
    axis = np.asarray(cylinder.get("axis_direction"), dtype=np.float64)
    axis_origin = np.asarray(cylinder.get("axis_origin_mm"), dtype=np.float64)
    radius = float(cylinder.get("radius_mm", 0.0))
    if (axis.shape != (3,) or axis_origin.shape != (3,)
            or not np.isfinite(axis).all() or not np.isfinite(axis_origin).all()
            or not math.isfinite(radius) or radius <= 0.0
            or np.linalg.norm(axis) <= 1e-12):
        return None
    axis /= np.linalg.norm(axis)

    patches = [cylinder, *planes]
    supports = []
    fit_tolerances = []
    for patch in patches:
        indices = patch.get("support_face_indices")
        tolerance = patch.get("fit_tolerance_mm")
        if (not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or not isinstance(tolerance, (int, float))
                or not math.isfinite(float(tolerance)) or tolerance < 0):
            return None
        supports.append(set(indices))
        fit_tolerances.append(float(tolerance))
    if (any(supports[i] & supports[j] for i in range(3) for j in range(i + 1, 3))
            or set.union(*supports) != set(range(len(triangles)))):
        return None

    plane_positions = []
    for plane, support in zip(planes, supports[1:]):
        normal = np.asarray(plane.get("normal"), dtype=np.float64)
        if (normal.shape != (3,) or not np.isfinite(normal).all()
                or abs(float(np.dot(normal / max(np.linalg.norm(normal), 1e-12), axis))) < 0.999):
            return None
        patch_points = points[np.unique(triangles[sorted(support)].reshape(-1))]
        axial = (patch_points - axis_origin) @ axis
        if float(np.ptp(axial)) > max(fit_tolerances[1], 1e-5):
            return None
        plane_positions.append(float(np.mean(axial)))

    plane_positions.sort()
    side_points = points[np.unique(triangles[sorted(supports[0])].reshape(-1))]
    side_axial = (side_points - axis_origin) @ axis
    if (plane_positions[1] - plane_positions[0] <= 1e-6
            or abs(float(np.min(side_axial)) - plane_positions[0]) > max(fit_tolerances[0], 1e-5)
            or abs(float(np.max(side_axial)) - plane_positions[1]) > max(fit_tolerances[0], 1e-5)):
        return None

    feature_ids = sorted([cylinder["feature_id"], *(plane["feature_id"] for plane in planes)])
    operation_id = f"feat_scan_cylinder_{cylinder['feature_id'].removeprefix('cylinder_')}"
    base_origin = axis_origin + axis * plane_positions[0]
    return {
        "id": operation_id,
        "name": "Observed_Cylinder",
        "operation": "CYLINDER",
        "parameters": {
            "radius": radius,
            "height": plane_positions[1] - plane_positions[0],
            "origin": base_origin.tolist(),
            "axis_direction": axis.tolist(),
        },
        "depends_on": [],
        "source_feature_ids": feature_ids,
        "fit_tolerance_mm": max(fit_tolerances),
        "user_confirmed": False,
        "parameters_locked": False,
    }


def infer_observed_revolve_operation(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> dict[str, Any] | None:
    """Propose a Z-axis revolve only when measured patches cover a closed stepped shaft."""
    if source_is_closed is not True or not isinstance(primitives, dict):
        return None
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    cylinders = primitives.get("cylindrical_patches", [])
    raw_planes = primitives.get("planar_faces", [])
    if (points.ndim != 2 or points.shape[1:] != (3,) or not len(points)
            or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1:] != (3,) or not len(triangles)
            or np.any(triangles < 0) or np.any(triangles >= len(points))
            or not isinstance(cylinders, list) or len(cylinders) < 2
            or not isinstance(raw_planes, list)):
        return None

    axis = np.array([0.0, 0.0, 1.0])
    planes = []
    for plane in raw_planes:
        if not isinstance(plane, dict):
            continue
        normal = np.asarray(plane.get("normal"), dtype=np.float64)
        if (normal.shape == (3,) and np.isfinite(normal).all()
                and np.linalg.norm(normal) > 1e-12
                and abs(float(np.dot(normal / np.linalg.norm(normal), axis))) >= 0.999):
            planes.append(plane)
    if len(planes) != len(cylinders) + 1:
        return None

    tolerance = 1e-6
    cylinder_patches = []
    supports = []
    feature_ids = []
    for cylinder in cylinders:
        if not isinstance(cylinder, dict) or cylinder.get("status") != "PROPOSED":
            return None
        try:
            confidence = float(cylinder.get("confidence", 0.0))
            coverage = float(cylinder.get("angular_coverage_degrees", 0.0))
            max_gap = float(cylinder.get("max_angular_gap_degrees", math.inf))
            radius = float(cylinder.get("radius_mm", 0.0))
            fit_tolerance = float(cylinder.get("fit_tolerance_mm", math.nan))
            residual = float(cylinder.get("fit_residual_mm", math.inf))
            cylinder_axis = np.asarray(cylinder.get("axis_direction"), dtype=np.float64)
            axis_origin = np.asarray(cylinder.get("axis_origin_mm"), dtype=np.float64)
        except (TypeError, ValueError, OverflowError):
            return None
        indices = cylinder.get("support_face_indices")
        feature_id = cylinder.get("feature_id")
        if (not all(math.isfinite(value) for value in
                    (confidence, coverage, max_gap, radius, fit_tolerance, residual))
                or confidence < 0.95 or coverage < 350.0 or max_gap > 10.0
                or radius <= 0.0 or fit_tolerance < 0.0 or residual > fit_tolerance
                or cylinder_axis.shape != (3,) or not np.isfinite(cylinder_axis).all()
                or np.linalg.norm(cylinder_axis) <= 1e-12
                or abs(float(np.dot(cylinder_axis / np.linalg.norm(cylinder_axis), axis))) < 0.999
                or axis_origin.shape != (3,) or not np.isfinite(axis_origin).all()
                or np.linalg.norm(axis_origin[:2]) > max(fit_tolerance, 1e-6)
                or not isinstance(feature_id, str) or not feature_id
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)):
            return None
        support = set(indices)
        support_points = points[np.unique(triangles[sorted(support)].reshape(-1))]
        axial = support_points @ axis
        radial = np.linalg.norm(support_points[:, :2], axis=1)
        if (not len(support_points)
                or np.max(np.abs(radial - radius)) > fit_tolerance
                or float(np.ptp(axial)) <= 1e-6):
            return None
        cylinder_patches.append({
            "feature_id": feature_id,
            "radius": radius,
            "low": float(np.min(axial)),
            "high": float(np.max(axial)),
            "tolerance": fit_tolerance,
            "support": support,
        })
        supports.append(support)
        feature_ids.append(feature_id)
        tolerance = max(tolerance, fit_tolerance)

    cylinder_patches.sort(key=lambda patch: (patch["low"], patch["high"], patch["feature_id"]))
    if any(abs(cylinder_patches[index + 1]["low"] - patch["high"])
           > max(patch["tolerance"], cylinder_patches[index + 1]["tolerance"], 1e-6)
           for index, patch in enumerate(cylinder_patches[:-1])):
        return None
    if any(abs(cylinder_patches[index + 1]["radius"] - patch["radius"])
           <= max(patch["tolerance"], cylinder_patches[index + 1]["tolerance"], 1e-6)
           for index, patch in enumerate(cylinder_patches[:-1])):
        return None

    boundaries = [cylinder_patches[0]["low"],
                  *(patch["high"] for patch in cylinder_patches)]
    plane_patches = []
    for plane in planes:
        if not isinstance(plane, dict):
            return None
        try:
            confidence = float(plane.get("confidence", 0.0))
            residual = float(plane.get("fit_residual_mm", math.inf))
            fit_tolerance = float(plane.get("fit_tolerance_mm", math.nan))
            normal = np.asarray(plane.get("normal"), dtype=np.float64)
            position = float(plane.get("distance_mm", math.nan))
        except (TypeError, ValueError, OverflowError):
            return None
        indices = plane.get("support_face_indices")
        feature_id = plane.get("feature_id")
        if (not all(math.isfinite(value) for value in (confidence, residual, fit_tolerance, position))
                or confidence < 0.95 or fit_tolerance < 0.0 or residual > fit_tolerance
                or normal.shape != (3,) or not np.isfinite(normal).all()
                or np.linalg.norm(normal) <= 1e-12
                or abs(float(np.dot(normal / np.linalg.norm(normal), axis))) < 0.999
                or not isinstance(feature_id, str) or not feature_id
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)):
            return None
        support = set(indices)
        support_points = points[np.unique(triangles[sorted(support)].reshape(-1))]
        axial = support_points @ axis
        if float(np.ptp(axial)) > max(fit_tolerance, 1e-6):
            return None
        plane_position = float(np.mean(axial))
        matching = [boundary for boundary in boundaries
                    if abs(plane_position - boundary) <= max(fit_tolerance, tolerance)]
        if len(matching) != 1 or abs(position - plane_position) > max(fit_tolerance, 1e-6):
            return None
        plane_patches.append({"position": plane_position, "support": support})
        supports.append(support)
        feature_ids.append(feature_id)
        tolerance = max(tolerance, fit_tolerance)

    if (any(supports[i] & supports[j] for i in range(len(supports))
            for j in range(i + 1, len(supports)))
            or set.union(*supports) != set(range(len(triangles)))
            or len({round(patch["position"] / tolerance) for patch in plane_patches})
               != len(boundaries)):
        return None

    profile = [[0.0, boundaries[0]], [cylinder_patches[0]["radius"], boundaries[0]]]
    for index, patch in enumerate(cylinder_patches):
        profile.append([patch["radius"], patch["high"]])
        if index + 1 < len(cylinder_patches):
            profile.append([cylinder_patches[index + 1]["radius"], patch["high"]])
    profile.append([0.0, boundaries[-1]])
    feature_ids.sort()
    operation_id = "feat_scan_revolve_" + stable_geometry_feature_id(
        "revolve", {"profile": np.round(profile, 6).tolist()}
    ).removeprefix("revolve_")
    return {
        "id": operation_id,
        "name": "Observed_Stepped_Revolve",
        "operation": "REVOLVE",
        "parameters": {"profile": profile, "angle_deg": 360.0},
        "depends_on": [],
        "source_feature_ids": feature_ids,
        "fit_tolerance_mm": tolerance,
        "user_confirmed": False,
        "parameters_locked": False,
    }


def _observed_hole_cylinder_extent(
    points: np.ndarray,
    triangles: np.ndarray,
    cylinder: dict[str, Any],
    axis: np.ndarray,
    axis_origin: np.ndarray,
) -> tuple[float, float] | None:
    support = cylinder.get("support_face_indices")
    if (not isinstance(support, list) or not support
            or any(type(index) is not int or index < 0 or index >= len(triangles)
                   for index in support)):
        return None
    support_points = points[np.unique(triangles[support].reshape(-1))]
    axial = (support_points - axis_origin) @ axis
    if not np.isfinite(axial).all():
        return None
    return float(np.min(axial)), float(np.max(axial))


def _observed_hole_floor(
    planes: list[dict[str, Any]],
    points: np.ndarray,
    triangles: np.ndarray,
    axis: np.ndarray,
    axis_origin: np.ndarray,
    radius: float,
    axial_position: float,
    tolerance: float,
) -> dict[str, Any] | None:
    matches = []
    for plane in planes:
        if not isinstance(plane, dict):
            continue
        try:
            normal = np.asarray(plane.get("normal"), dtype=np.float64)
            distance = float(plane.get("distance_mm", math.nan))
            fit_tolerance = float(plane.get("fit_tolerance_mm", math.nan))
            residual = float(plane.get("fit_residual_mm", math.inf))
            confidence = float(plane.get("confidence", 0.0))
        except (TypeError, ValueError, OverflowError):
            continue
        indices = plane.get("support_face_indices")
        if (normal.shape != (3,) or not np.isfinite(normal).all()
                or np.linalg.norm(normal) <= 1e-12
                or not all(math.isfinite(value) for value in (distance, fit_tolerance, residual, confidence))
                or fit_tolerance < 0 or residual > fit_tolerance or confidence < 0.95
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)):
            continue
        unit_normal = normal / np.linalg.norm(normal)
        normal_alignment = float(np.dot(unit_normal, axis))
        if (abs(normal_alignment) < 1.0 - 1e-6
                or abs(distance * normal_alignment - axial_position)
                > max(tolerance, fit_tolerance, 1e-6)):
            continue
        support_points = points[np.unique(triangles[indices].reshape(-1))]
        relative = support_points - axis_origin
        axial = support_points @ axis
        radial = relative - (relative @ axis)[:, None] * axis
        radial_lengths = np.linalg.norm(radial, axis=1)
        if (not np.isfinite(radial_lengths).all()
                or float(np.max(np.abs(axial - axial_position)))
                > max(tolerance, fit_tolerance, 1e-6)
                or float(np.max(radial_lengths)) < radius - max(tolerance, radius * 0.02)
                or float(np.max(radial_lengths)) > radius + max(tolerance, radius * 0.02)):
            continue
        matches.append(plane)
    return matches[0] if len(matches) == 1 else None


def infer_observed_rectangular_prism_operation(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> dict[str, Any] | None:
    """Propose a rectangular extrusion only when six measured planes cover a closed mesh."""
    if source_is_closed is not True or not isinstance(primitives, dict):
        return None
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    planes = primitives.get("planar_faces", [])
    if (points.ndim != 2 or points.shape[1:] != (3,) or not len(points)
            or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1:] != (3,) or not len(triangles)
            or np.any(triangles < 0) or np.any(triangles >= len(points))
            or not isinstance(planes, list) or len(planes) < 6):
        return None

    bounds_min = np.min(points, axis=0)
    bounds_max = np.max(points, axis=0)
    extents = bounds_max - bounds_min
    if not np.isfinite(extents).all() or np.any(extents <= 1e-6):
        return None

    plane_groups: dict[tuple[int, str], dict[str, Any]] = {}
    for plane in planes:
        if not isinstance(plane, dict):
            continue
        try:
            fit_tolerance = float(plane.get("fit_tolerance_mm", math.nan))
            normal = np.asarray(plane.get("normal"), dtype=np.float64)
            position = float(plane.get("distance_mm", math.nan))
        except (TypeError, ValueError, OverflowError):
            continue
        if (not math.isfinite(fit_tolerance) or fit_tolerance < 0
                or not math.isfinite(position) or normal.shape != (3,)
                or not np.isfinite(normal).all() or np.linalg.norm(normal) <= 1e-12):
            continue
        unit_normal = normal / np.linalg.norm(normal)
        axis = int(np.argmax(np.abs(unit_normal)))
        if (abs(unit_normal[axis]) < 1.0 - 1e-6
                or np.linalg.norm(np.delete(unit_normal, axis)) > 1e-6):
            continue
        min_match = abs(position - bounds_min[axis]) <= max(fit_tolerance, 1e-6)
        max_match = abs(position - bounds_max[axis]) <= max(fit_tolerance, 1e-6)
        if not min_match and not max_match:
            continue
        if min_match == max_match:
            return None
        side = "min" if min_match else "max"
        try:
            confidence = float(plane.get("confidence", 0.0))
            residual = float(plane.get("fit_residual_mm", math.inf))
        except (TypeError, ValueError, OverflowError):
            return None
        indices = plane.get("support_face_indices")
        feature_id = plane.get("feature_id")
        if (not math.isfinite(confidence) or confidence < 0.95
                or not math.isfinite(residual) or residual > fit_tolerance
                or not isinstance(feature_id, str) or not feature_id
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)):
            return None
        group = plane_groups.setdefault((axis, side), {
            "supports": set(), "feature_ids": [], "positions": [], "tolerances": [],
        })
        support = set(indices)
        if group["supports"] & support:
            return None
        group["supports"].update(support)
        group["feature_ids"].append(feature_id)
        group["positions"].append(position)
        group["tolerances"].append(fit_tolerance)

    required_sides = {(axis, side) for axis in range(3) for side in ("min", "max")}
    if set(plane_groups) != required_sides:
        return None
    supports = [plane_groups[key]["supports"] for key in sorted(plane_groups)]
    feature_ids = [feature_id for group in plane_groups.values()
                   for feature_id in group["feature_ids"]]
    tolerances = [tolerance for group in plane_groups.values()
                  for tolerance in group["tolerances"]]
    if (any(supports[i] & supports[j] for i in range(len(supports))
            for j in range(i + 1, len(supports)))
            or len(set(feature_ids)) != len(feature_ids)):
        return None
    for (axis, side), group in plane_groups.items():
        bound = bounds_min[axis] if side == "min" else bounds_max[axis]
        if any(abs(position - bound) > max(tolerance, 1e-6)
               for position, tolerance in zip(group["positions"], group["tolerances"])):
            return None

    holes = primitives.get("holes", [])
    cylinders = primitives.get("cylindrical_patches", [])
    if not isinstance(holes, list) or not isinstance(cylinders, list) or len(holes) != len(cylinders):
        return None
    hole_supports = []
    floor_supports = []
    for hole in holes:
        if not isinstance(hole, dict) or hole.get("status") != "PROPOSED":
            return None
        try:
            confidence = float(hole.get("confidence", 0.0))
            radius = float(hole.get("radius_mm", 0.0))
            axis = np.asarray(hole.get("axis_direction"), dtype=np.float64)
            tolerance = float(hole.get("fit_tolerance_mm", math.nan))
            residual = float(hole.get("fit_residual_mm", math.inf))
        except (TypeError, ValueError, OverflowError):
            return None
        indices = hole.get("support_face_indices")
        feature_id = hole.get("feature_id")
        if (not math.isfinite(confidence) or confidence < 0.95
                or not math.isfinite(radius) or radius <= 0
                or not math.isfinite(tolerance) or tolerance < 0
                or not math.isfinite(residual) or residual > tolerance
                or axis.shape != (3,) or not np.isfinite(axis).all()
                or np.linalg.norm(axis) <= 1e-12
                or not isinstance(feature_id, str) or not feature_id
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)):
            return None
        support = set(indices)
        matching_cylinders = [
            cylinder for cylinder in cylinders
            if isinstance(cylinder, dict)
            and isinstance(cylinder.get("support_face_indices"), list)
            and set(cylinder["support_face_indices"]) == support
        ]
        if len(matching_cylinders) != 1:
            return None
        cylinder = matching_cylinders[0]
        try:
            cylinder_axis = np.asarray(cylinder.get("axis_direction"), dtype=np.float64)
            cylinder_radius = float(cylinder.get("radius_mm", 0.0))
            angular_coverage = float(cylinder.get("angular_coverage_degrees", 0.0))
            max_gap = float(cylinder.get("max_angular_gap_degrees", math.inf))
        except (TypeError, ValueError, OverflowError):
            return None
        if (cylinder.get("status") != "PROPOSED"
                or not isinstance(cylinder.get("feature_id"), str)
                or not math.isfinite(cylinder_radius) or cylinder_radius <= 0
                or not math.isfinite(angular_coverage) or angular_coverage < 350.0
                or not math.isfinite(max_gap) or max_gap > 10.0
                or cylinder_axis.shape != (3,) or not np.isfinite(cylinder_axis).all()
                or np.linalg.norm(cylinder_axis) <= 1e-12
                or abs(float(np.dot(axis / np.linalg.norm(axis),
                                    cylinder_axis / np.linalg.norm(cylinder_axis)))) < 0.999
                or abs(radius - cylinder_radius) > max(tolerance, 1e-6)):
            return None
        hole_supports.append(support)
        axis /= np.linalg.norm(axis)
        axis_origin = np.asarray(hole.get("axis_origin_mm"), dtype=np.float64)
        try:
            cylinder_tolerance = float(cylinder.get("fit_tolerance_mm", math.nan))
        except (TypeError, ValueError, OverflowError):
            return None
        if (axis_origin.shape != (3,) or not np.isfinite(axis_origin).all()
                or not math.isfinite(cylinder_tolerance) or cylinder_tolerance < 0):
            return None
        tolerance = max(tolerance, cylinder_tolerance, 1e-6)
        axial_extent = _observed_hole_cylinder_extent(
            points, triangles, cylinder, axis, axis_origin,
        )
        if axial_extent is None:
            return None
        axial_low, axial_high = axial_extent
        source_low = float(np.min(points @ axis))
        source_high = float(np.max(points @ axis))
        cylinder_low = float(np.dot(axis_origin, axis)) + axial_low
        cylinder_high = float(np.dot(axis_origin, axis)) + axial_high
        if (abs(cylinder_high - source_high) > tolerance
                or cylinder_low < source_low - tolerance):
            return None
        if cylinder_low > source_low + tolerance:
            floor = _observed_hole_floor(
                planes, points, triangles, axis, axis_origin, radius, cylinder_low, tolerance,
            )
            if floor is None:
                return None
            floor_supports.append(set(floor["support_face_indices"]))

    all_supports = [*supports, *hole_supports, *floor_supports]
    if (any(all_supports[i] & all_supports[j]
            for i in range(len(all_supports)) for j in range(i + 1, len(all_supports)))
            or set.union(*all_supports) != set(range(len(triangles)))):
        return None

    feature_ids.sort()
    operation_id = "feat_scan_rect_" + stable_geometry_feature_id(
        "extruded_rectangle",
        {"origin": np.round(bounds_min, 6).tolist(),
         "extents": np.round(extents, 6).tolist()},
    ).removeprefix("extruded_rectangle_")
    return {
        "id": operation_id,
        "name": "Observed_Rectangular_Prism",
        "operation": "EXTRUDED_RECTANGLE",
        "parameters": {
            "length": float(extents[0]),
            "width": float(extents[1]),
            "height": float(extents[2]),
            "position": [float((bounds_min[0] + bounds_max[0]) / 2),
                         float((bounds_min[1] + bounds_max[1]) / 2), float(bounds_min[2])],
        },
        "depends_on": [],
        "source_feature_ids": feature_ids,
        "fit_tolerance_mm": max(tolerances),
        "user_confirmed": False,
        "parameters_locked": False,
    }


def infer_observed_fillet_operations(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> list[dict[str, Any]] | None:
    """Propose a corner fillet only when planes and transition faces cover one closed prism."""
    if source_is_closed is not True or not isinstance(primitives, dict):
        return None
    fillets = primitives.get("fillets", [])
    if (not isinstance(fillets, list) or len(fillets) != 1
            or primitives.get("grooves") or primitives.get("holes")):
        return None
    candidate = fillets[0]
    if (not isinstance(candidate, dict) or candidate.get("kind") != "FILLET"
            or candidate.get("status") != "PROPOSED"):
        return None
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1] != 3 or len(triangles) == 0
            or int(triangles.min()) < 0 or int(triangles.max()) >= len(points)):
        return None
    mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
    volume = float(mesh.volume)
    if (not mesh.is_watertight or not mesh.is_winding_consistent or mesh.body_count != 1
            or not math.isfinite(volume) or abs(volume) <= 1e-12):
        return None

    bounds_min = points.min(axis=0)
    bounds_max = points.max(axis=0)
    extents = bounds_max - bounds_min
    axis = np.asarray(candidate.get("axis_direction"), dtype=np.float64)
    center = np.asarray(candidate.get("axis_origin_mm"), dtype=np.float64)
    radius = float(candidate.get("radius_mm", math.nan))
    tolerance = float(candidate.get("fit_tolerance_mm", math.nan))
    if (axis.shape != (3,) or center.shape != (3,) or not np.isfinite(axis).all()
            or not np.isfinite(center).all() or not math.isfinite(radius) or radius <= 0
            or not math.isfinite(tolerance) or tolerance <= 0
            or np.linalg.norm(axis) <= 1e-12):
        return None
    axis /= np.linalg.norm(axis)
    if abs(float(np.dot(axis, [0.0, 0.0, 1.0]))) < 1.0 - 1e-6:
        return None
    if axis[2] < 0:
        axis = -axis
    if np.any(extents <= tolerance):
        return None

    planar_supports: dict[tuple[int, int], tuple[set[int], str, float]] = {}
    for plane in primitives.get("planar_faces", []):
        if not isinstance(plane, dict) or float(plane.get("confidence", 0.0)) < 0.9:
            return None
        support = plane.get("support_face_indices")
        normal = np.asarray(plane.get("normal"), dtype=np.float64)
        if (not isinstance(support, list) or not support or normal.shape != (3,)
                or not np.isfinite(normal).all() or np.linalg.norm(normal) <= 1e-12):
            return None
        face_ids = {int(value) for value in support}
        if any(value < 0 or value >= len(triangles) for value in face_ids):
            return None
        normal /= np.linalg.norm(normal)
        plane_axis = int(np.argmax(np.abs(normal)))
        if abs(normal[plane_axis]) < 1.0 - 1e-6:
            return None
        support_vertices = np.unique(triangles[list(face_ids)].reshape(-1))
        coordinate = float(np.median(points[support_vertices, plane_axis]))
        if abs(coordinate - bounds_min[plane_axis]) <= tolerance:
            side = -1
        elif abs(coordinate - bounds_max[plane_axis]) <= tolerance:
            side = 1
        else:
            return None
        key = (plane_axis, side)
        if key in planar_supports:
            return None
        planar_supports[key] = (
            face_ids, str(plane.get("feature_id", "")),
            float(plane.get("fit_tolerance_mm", tolerance)),
        )
    expected_sides = {(axis_index, side) for axis_index in range(3) for side in (-1, 1)}
    if set(planar_supports) != expected_sides:
        return None

    transition_support = candidate.get("support_face_indices")
    if not isinstance(transition_support, list) or not transition_support:
        return None
    transition_faces = {int(value) for value in transition_support}
    supports = [*(item[0] for item in planar_supports.values()), transition_faces]
    if (any(supports[i] & supports[j] for i in range(len(supports))
            for j in range(i + 1, len(supports)))
            or set.union(*supports) != set(range(len(triangles)))):
        return None
    transition_points = points[np.unique(triangles[list(transition_faces)].reshape(-1))]
    if (abs(float(transition_points[:, 2].min()) - bounds_min[2]) > tolerance
            or abs(float(transition_points[:, 2].max()) - bounds_max[2]) > tolerance):
        return None

    x_sides = [sign for sign in (-1, 1)
               if abs(center[0] + sign * radius
                      - (bounds_min[0] if sign < 0 else bounds_max[0])) <= tolerance]
    y_sides = [sign for sign in (-1, 1)
               if abs(center[1] + sign * radius
                      - (bounds_min[1] if sign < 0 else bounds_max[1])) <= tolerance]
    if len(x_sides) != 1 or len(y_sides) != 1:
        return None

    selector = "|Z and >X and >Y"
    if x_sides[0] < 0:
        selector = selector.replace(">X", "<X")
    if y_sides[0] < 0:
        selector = selector.replace(">Y", "<Y")
    base_id = "feat_scan_rect_" + stable_geometry_feature_id(
        "extruded_rectangle",
        {"origin": np.round(bounds_min, 6).tolist(),
         "extents": np.round(extents, 6).tolist()},
    ).removeprefix("extruded_rectangle_")
    base = {
        "id": base_id,
        "name": "Observed_Rectangular_Prism",
        "operation": "EXTRUDED_RECTANGLE",
        "parameters": {
            "length": float(extents[0]),
            "width": float(extents[1]),
            "height": float(extents[2]),
            "position": [float((bounds_min[0] + bounds_max[0]) / 2),
                         float((bounds_min[1] + bounds_max[1]) / 2), float(bounds_min[2])],
        },
        "depends_on": [],
        "source_feature_ids": sorted(item[1] for item in planar_supports.values()),
        "fit_tolerance_mm": max(item[2] for item in planar_supports.values()),
        "user_confirmed": False,
        "parameters_locked": False,
    }
    fillet_id = "feat_scan_fillet_" + stable_geometry_feature_id(
        "fillet", {"center_mm": np.round(center, 6).tolist(),
                   "radius_mm": round(radius, 6), "axis": np.round(axis, 6).tolist()},
    ).removeprefix("fillet_")
    return [base, {
        "id": fillet_id,
        "name": "Observed_Corner_Fillet",
        "operation": "FILLET",
        "parameters": {"radius": radius, "selector": selector},
        "depends_on": [base_id],
        "target": base_id,
        "source_feature_ids": [candidate["feature_id"]],
        "fit_tolerance_mm": tolerance,
        "user_confirmed": False,
        "parameters_locked": False,
    }]


def infer_observed_rectangular_prism_operations(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> list[dict[str, Any]] | None:
    """Propose a measured rectangular extrusion and supported through-hole cuts."""
    base = infer_observed_rectangular_prism_operation(
        vertices, faces, primitives, source_is_closed=source_is_closed,
    )
    if base is None:
        return None
    holes = primitives.get("holes", [])
    cylinders = primitives.get("cylindrical_patches", [])
    if not holes:
        return [base]

    points = np.asarray(vertices, dtype=np.float64)
    groups: dict[tuple[int, float, str, float], list[tuple[
        dict[str, Any], dict[str, Any], dict[str, Any] | None, float,
    ]]] = {}
    for hole in holes:
        support = hole.get("support_face_indices", [])
        cylinder = next((item for item in cylinders
                         if isinstance(item, dict)
                         and item.get("support_face_indices") == support), None)
        if cylinder is None:
            return None
        axis = np.asarray(hole.get("axis_direction"), dtype=np.float64)
        origin = np.asarray(hole.get("axis_origin_mm"), dtype=np.float64)
        radius = float(hole.get("radius_mm", 0.0))
        if (axis.shape != (3,) or origin.shape != (3,)
                or not np.isfinite(axis).all() or not np.isfinite(origin).all()
                or not math.isfinite(radius) or radius <= 0
                or np.linalg.norm(axis) <= 1e-12):
            return None
        axis /= np.linalg.norm(axis)
        dominant = int(np.argmax(np.abs(axis)))
        if abs(axis[dominant]) < 1.0 - 1e-6 or axis[dominant] < 0:
            return None
        cylinder_axis = np.asarray(cylinder.get("axis_direction"), dtype=np.float64)
        cylinder_origin = np.asarray(cylinder.get("axis_origin_mm"), dtype=np.float64)
        if (cylinder_axis.shape != (3,) or cylinder_origin.shape != (3,)
                or not np.isfinite(cylinder_axis).all() or not np.isfinite(cylinder_origin).all()
                or abs(float(np.dot(axis, cylinder_axis / np.linalg.norm(cylinder_axis)))) < 0.999
                or np.linalg.norm((origin - cylinder_origin)
                                  - axis * float(np.dot(origin - cylinder_origin, axis)))
                                  > max(float(cylinder.get("fit_tolerance_mm", 0.0)), 1e-6)):
            return None
        axial_extent = _observed_hole_cylinder_extent(
            points, np.asarray(faces, dtype=np.int64), cylinder, axis, cylinder_origin,
        )
        if axial_extent is None:
            return None
        axial_low, axial_high = axial_extent
        source_low = float(np.min(points @ axis))
        source_high = float(np.max(points @ axis))
        cylinder_low = float(np.dot(cylinder_origin, axis)) + axial_low
        cylinder_high = float(np.dot(cylinder_origin, axis)) + axial_high
        tolerance = max(float(hole.get("fit_tolerance_mm", 0.0)),
                        float(cylinder.get("fit_tolerance_mm", 0.0)), 1e-6)
        if (abs(cylinder_high - source_high) > tolerance
                or cylinder_low < source_low - tolerance):
            return None
        floor = None
        if cylinder_low <= source_low + tolerance:
            depth_mode = "THROUGH"
            depth = 0.0
        else:
            floor = _observed_hole_floor(
                primitives.get("planar_faces", []), points,
                np.asarray(faces, dtype=np.int64), axis, cylinder_origin,
                radius, cylinder_low, tolerance,
            )
            if floor is None:
                return None
            depth_mode = "BLIND"
            depth = cylinder_high - cylinder_low
        group_key = (dominant, round(radius, 6), depth_mode, round(depth, 6))
        groups.setdefault(group_key, []).append((hole, cylinder, floor, depth))

    operations = [base]
    for (axis_index, _, depth_mode, depth), group in sorted(groups.items()):
        axis = np.asarray(group[0][0]["axis_direction"], dtype=np.float64)
        axis /= np.linalg.norm(axis)
        if any(
            abs(float(np.dot(
                axis,
                np.asarray(hole["axis_direction"], dtype=np.float64)
                / np.linalg.norm(hole["axis_direction"]),
            ))) < 0.999
            for hole, _, _, _ in group
        ):
            return None
        radius = float(group[0][0]["radius_mm"])
        if any(abs(float(hole["radius_mm"]) - radius) > 1e-6
               for hole, _, _, _ in group):
            return None
        group.sort(key=lambda item: tuple(np.round(item[0]["axis_origin_mm"], 6)))
        reference = np.eye(3, dtype=np.float64)[int(np.argmin(np.abs(axis)))]
        basis_u = np.cross(axis, reference)
        basis_u /= np.linalg.norm(basis_u)
        basis_v = np.cross(axis, basis_u)
        axis_origin = np.asarray(group[0][0]["axis_origin_mm"], dtype=np.float64)
        top = float(np.max(points @ axis))
        workplane_origin = axis_origin + axis * (top - float(np.dot(axis_origin, axis)))
        hole_points = sorted([
            [float(np.dot(np.asarray(hole["axis_origin_mm"]) - axis_origin, basis_u)),
             float(np.dot(np.asarray(hole["axis_origin_mm"]) - axis_origin, basis_v))]
            for hole, _, _, _ in group
        ])
        source_ids = sorted({
            feature["feature_id"]
            for hole, cylinder, floor, _ in group
            for feature in (hole, cylinder, floor)
            if feature is not None
        })
        fit_tolerance = max(
            float(feature.get("fit_tolerance_mm", 0.0))
            for hole, cylinder, floor, _ in group
            for feature in (hole, cylinder, floor) if feature is not None
        )
        digest = stable_geometry_feature_id("hole_pattern", {
            "axis": np.round(axis, 6).tolist(),
            "radius_mm": round(radius, 6),
            "depth_mm": depth,
            "centers_mm": sorted(np.round(
                [np.asarray(hole["axis_origin_mm"]) for hole, _, _, _ in group], 6
            ).tolist()),
        }).removeprefix("hole_pattern_")
        target_id = operations[-1]["id"]
        operations.append({
            "id": f"feat_scan_hole_pattern_{digest}",
            "name": "Observed_Hole_Pattern",
            "operation": "HOLE_PATTERN",
            "parameters": {"diameter": 2.0 * radius, "points": hole_points},
            "workplane": {
                "origin": workplane_origin.tolist(),
                "x_direction": basis_u.tolist(),
                "normal": axis.tolist(),
            },
            "depth_mode": depth_mode,
            "target": target_id,
            "depends_on": [target_id],
            "source_feature_ids": source_ids,
            "fit_tolerance_mm": fit_tolerance,
            "user_confirmed": False,
            "parameters_locked": False,
        })
        if depth_mode == "BLIND":
            operations[-1]["depth"] = depth
    return operations


def infer_observed_rectangular_pocket_operations(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> list[dict[str, Any]] | None:
    """Propose a centered top pocket only for a fully covered orthogonal box scan."""
    if (source_is_closed is not True or not isinstance(primitives, dict)
            or primitives.get("holes") or primitives.get("fillets")
            or primitives.get("grooves") or primitives.get("cylindrical_patches")):
        return None
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    planes = primitives.get("planar_faces")
    if (points.ndim != 2 or points.shape[1:] != (3,) or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1:] != (3,) or len(triangles) == 0
            or np.any(triangles < 0) or np.any(triangles >= len(points))
            or not isinstance(planes, list) or len(planes) != 11):
        return None
    mesh = trimesh.Trimesh(vertices=points, faces=triangles, process=False)
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.body_count != 1:
        return None

    bounds_min, bounds_max = points.min(axis=0), points.max(axis=0)
    extents = bounds_max - bounds_min
    if not np.isfinite(extents).all() or np.any(extents <= 1e-6):
        return None
    supports: list[set[int]] = []
    outer: dict[tuple[int, int], tuple[dict[str, Any], np.ndarray, float]] = {}
    inner = []
    tolerance = 1e-6
    for plane in planes:
        if not isinstance(plane, dict):
            return None
        try:
            confidence = float(plane.get("confidence", 0.0))
            fit_tolerance = float(plane.get("fit_tolerance_mm", math.nan))
            residual = float(plane.get("fit_residual_mm", math.inf))
            normal = np.asarray(plane.get("normal"), dtype=np.float64)
            face_ids = plane.get("support_face_indices")
            feature_id = plane.get("feature_id")
        except (TypeError, ValueError, OverflowError):
            return None
        if (not math.isfinite(confidence) or confidence < 0.95
                or not math.isfinite(fit_tolerance) or fit_tolerance <= 0
                or not math.isfinite(residual) or residual > fit_tolerance
                or normal.shape != (3,) or not np.isfinite(normal).all()
                or np.linalg.norm(normal) <= 1e-12
                or not isinstance(feature_id, str) or not feature_id
                or not isinstance(face_ids, list) or not face_ids
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in face_ids)
                or len(set(face_ids)) != len(face_ids)):
            return None
        support = set(face_ids)
        patch = points[np.unique(triangles[sorted(support)].reshape(-1))]
        if not len(patch):
            return None
        normal /= np.linalg.norm(normal)
        axis = int(np.argmax(np.abs(normal)))
        if abs(normal[axis]) < 1.0 - 1e-6:
            return None
        position = float(np.median(patch[:, axis]))
        tolerance = max(tolerance, fit_tolerance)
        side = (-1 if abs(position - bounds_min[axis]) <= fit_tolerance else
                1 if abs(position - bounds_max[axis]) <= fit_tolerance else 0)
        if side:
            key = (axis, side)
            if key in outer:
                return None
            outer[key] = (plane, patch, fit_tolerance)
        else:
            if axis == 2 and position <= bounds_min[2] + fit_tolerance:
                return None
            inner.append((axis, position, plane, patch, fit_tolerance))
        supports.append(support)
    expected_outer = {(axis, side) for axis in range(3) for side in (-1, 1)}
    if set(outer) != expected_outer or len(inner) != 5:
        return None

    x_walls = sorted((item for item in inner if item[0] == 0), key=lambda item: item[1])
    y_walls = sorted((item for item in inner if item[0] == 1), key=lambda item: item[1])
    floors = [item for item in inner if item[0] == 2]
    if len(x_walls) != 2 or len(y_walls) != 2 or len(floors) != 1:
        return None
    floor = floors[0]
    x0, x1 = x_walls[0][1], x_walls[1][1]
    y0, y1 = y_walls[0][1], y_walls[1][1]
    z_floor = floor[1]
    if (x1 - x0 <= tolerance or y1 - y0 <= tolerance
            or z_floor >= bounds_max[2] - tolerance
            or z_floor <= bounds_min[2] + tolerance
            or abs((x0 + x1) / 2 - (bounds_min[0] + bounds_max[0]) / 2) > tolerance
            or abs((y0 + y1) / 2 - (bounds_min[1] + bounds_max[1]) / 2) > tolerance):
        return None
    expected_ranges = [
        (x_walls[0][3], 1, y0, y1, 2, z_floor, bounds_max[2]),
        (x_walls[1][3], 1, y0, y1, 2, z_floor, bounds_max[2]),
        (y_walls[0][3], 0, x0, x1, 2, z_floor, bounds_max[2]),
        (y_walls[1][3], 0, x0, x1, 2, z_floor, bounds_max[2]),
        (floor[3], 0, x0, x1, 1, y0, y1),
    ]
    for patch, axis_a, low_a, high_a, axis_b, low_b, high_b in expected_ranges:
        if (abs(float(patch[:, axis_a].min()) - low_a) > tolerance
                or abs(float(patch[:, axis_a].max()) - high_a) > tolerance
                or abs(float(patch[:, axis_b].min()) - low_b) > tolerance
                or abs(float(patch[:, axis_b].max()) - high_b) > tolerance):
            return None
    if (any(supports[i] & supports[j] for i in range(len(supports))
            for j in range(i + 1, len(supports)))
            or set.union(*supports) != set(range(len(triangles)))):
        return None

    feature_ids = sorted(plane["feature_id"] for plane, _, _ in outer.values())
    pocket_ids = sorted(item[2]["feature_id"] for item in inner)
    base_id = "feat_scan_rect_" + stable_geometry_feature_id(
        "extruded_rectangle", {"origin": np.round(bounds_min, 6).tolist(),
                               "extents": np.round(extents, 6).tolist()},
    ).removeprefix("extruded_rectangle_")
    pocket_id = "feat_scan_pocket_" + stable_geometry_feature_id(
        "rectangular_pocket", {"bounds_mm": np.round([x0, y0, x1, y1, z_floor, bounds_max[2]], 6).tolist()},
    ).removeprefix("rectangular_pocket_")
    fit_tolerance = max(item[2] for item in outer.values())
    fit_tolerance = max(fit_tolerance, *(item[4] for item in inner))
    return [
        {"id": base_id, "name": "Observed_Rectangular_Prism", "operation": "EXTRUDED_RECTANGLE",
         "parameters": {"length": float(extents[0]), "width": float(extents[1]),
                        "height": float(extents[2]),
                        "position": [float((bounds_min[0] + bounds_max[0]) / 2),
                                     float((bounds_min[1] + bounds_max[1]) / 2),
                                     float(bounds_min[2])]},
         "depends_on": [], "source_feature_ids": feature_ids,
         "fit_tolerance_mm": fit_tolerance, "user_confirmed": False, "parameters_locked": False},
        {"id": pocket_id, "name": "Observed_Rectangular_Pocket", "operation": "POCKET",
         "parameters": {"length": float(x1 - x0), "width": float(y1 - y0),
                        "depth": float(bounds_max[2] - z_floor), "face": ">Z"},
         "depends_on": [base_id], "target": base_id, "source_feature_ids": pocket_ids,
         "fit_tolerance_mm": fit_tolerance, "user_confirmed": False, "parameters_locked": False},
    ]


def infer_observed_hollow_cylinder_operations(
    vertices: np.ndarray,
    faces: np.ndarray,
    primitives: dict[str, Any],
    *,
    source_is_closed: bool,
) -> list[dict[str, Any]] | None:
    """Propose outer cylinder, inner tool and cut only for a fully observed tube."""
    if source_is_closed is not True or not isinstance(primitives, dict):
        return None
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    cylinders = primitives.get("cylindrical_patches", [])
    planes = primitives.get("planar_faces", [])
    if (points.ndim != 2 or points.shape[1:] != (3,) or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1:] != (3,)
            or np.any(triangles < 0) or np.any(triangles >= len(points))
            or len(cylinders) != 2 or len(planes) != 2):
        return None

    tolerance_values = []
    supports = []
    normalized_cylinders = []
    for cylinder in cylinders:
        if not isinstance(cylinder, dict):
            return None
        try:
            confidence = float(cylinder.get("confidence", 0.0))
            coverage = float(cylinder.get("angular_coverage_degrees", 0.0))
            max_gap = float(cylinder.get("max_angular_gap_degrees", math.inf))
            radius = float(cylinder.get("radius_mm", 0.0))
        except (TypeError, ValueError, OverflowError):
            return None
        if (cylinder.get("status") != "PROPOSED"
                or not isinstance(cylinder.get("feature_id"), str)
                or not cylinder["feature_id"]
                or not all(math.isfinite(value) for value in (confidence, coverage, max_gap, radius))
                or confidence < 0.95 or coverage < 350.0 or max_gap > 10.0):
            return None
        axis = np.asarray(cylinder.get("axis_direction"), dtype=np.float64)
        origin = np.asarray(cylinder.get("axis_origin_mm"), dtype=np.float64)
        indices = cylinder.get("support_face_indices")
        tolerance = cylinder.get("fit_tolerance_mm")
        if (axis.shape != (3,) or origin.shape != (3,)
                or not np.isfinite(axis).all() or not np.isfinite(origin).all()
                or not math.isfinite(radius) or radius <= 0
                or np.linalg.norm(axis) <= 1e-12
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)
                or not isinstance(tolerance, (int, float)) or isinstance(tolerance, bool)
                or not math.isfinite(float(tolerance)) or tolerance < 0):
            return None
        axis /= np.linalg.norm(axis)
        supports.append(set(indices))
        tolerance_values.append(float(tolerance))
        normalized_cylinders.append((cylinder, axis, origin, radius))

    first_axis = normalized_cylinders[0][1]
    first_origin = normalized_cylinders[0][2]
    for _, axis, origin, _ in normalized_cylinders[1:]:
        if abs(float(np.dot(first_axis, axis))) < 0.999:
            return None
        radial_offset = origin - first_origin
        radial_offset -= first_axis * float(np.dot(radial_offset, first_axis))
        if np.linalg.norm(radial_offset) > max(*tolerance_values, 1e-5):
            return None

    normalized_planes = []
    for plane in planes:
        if not isinstance(plane, dict):
            return None
        indices = plane.get("support_face_indices")
        tolerance = plane.get("fit_tolerance_mm")
        normal = np.asarray(plane.get("normal"), dtype=np.float64)
        if (not isinstance(plane.get("feature_id"), str) or not plane["feature_id"]
                or normal.shape != (3,) or not np.isfinite(normal).all()
                or np.linalg.norm(normal) <= 1e-12
                or abs(float(np.dot(normal / np.linalg.norm(normal), first_axis))) < 0.999
                or not isinstance(indices, list) or not indices
                or any(type(index) is not int or index < 0 or index >= len(triangles)
                       for index in indices)
                or len(set(indices)) != len(indices)
                or not isinstance(tolerance, (int, float)) or isinstance(tolerance, bool)
                or not math.isfinite(float(tolerance)) or tolerance < 0):
            return None
        supports.append(set(indices))
        tolerance_values.append(float(tolerance))
        normalized_planes.append((plane, set(indices), float(tolerance)))
    if (any(supports[i] & supports[j] for i in range(4) for j in range(i + 1, 4))
            or set.union(*supports) != set(range(len(triangles)))):
        return None

    plane_positions = []
    for plane, support, tolerance in normalized_planes:
        patch_points = points[np.unique(triangles[sorted(support)].reshape(-1))]
        axial = (patch_points - first_origin) @ first_axis
        if float(np.ptp(axial)) > max(tolerance, 1e-5):
            return None
        plane_positions.append(float(np.mean(axial)))
    plane_positions.sort()
    if plane_positions[1] - plane_positions[0] <= 1e-6:
        return None

    for cylinder, _, _, _ in normalized_cylinders:
        side_points = points[np.unique(triangles[sorted(
            cylinder["support_face_indices"]
        )].reshape(-1))]
        axial = (side_points - first_origin) @ first_axis
        if (abs(float(np.min(axial)) - plane_positions[0])
                > max(float(cylinder["fit_tolerance_mm"]), 1e-5)
                or abs(float(np.max(axial)) - plane_positions[1])
                > max(float(cylinder["fit_tolerance_mm"]), 1e-5)):
            return None

    outer, inner = sorted(normalized_cylinders, key=lambda item: item[3], reverse=True)
    if inner[3] >= outer[3]:
        return None
    height = plane_positions[1] - plane_positions[0]
    base_origin = first_origin + first_axis * plane_positions[0]
    cap_ids = sorted(plane["feature_id"] for plane, _, _ in normalized_planes)
    outer_id = f"feat_scan_outer_cylinder_{outer[0]['feature_id'].removeprefix('cylinder_')}"
    inner_id = f"feat_scan_inner_cylinder_{inner[0]['feature_id'].removeprefix('cylinder_')}"
    cut_id = (f"feat_scan_hollow_cut_{outer_id.removeprefix('feat_scan_outer_cylinder_')}"
              f"_{inner_id.removeprefix('feat_scan_inner_cylinder_')}")
    sources = sorted([outer[0]["feature_id"], inner[0]["feature_id"], *cap_ids])
    fit_tolerance = max(tolerance_values)
    cylinder_operations = []
    for feature_id, op_id, name, cylinder in (
        (outer[0]["feature_id"], outer_id, "Observed_Outer_Cylinder", outer),
        (inner[0]["feature_id"], inner_id, "Observed_Inner_Cylinder", inner),
    ):
        cylinder_operations.append({
            "id": op_id,
            "name": name,
            "operation": "CYLINDER",
            "parameters": {
                "radius": cylinder[3],
                "height": height,
                "origin": base_origin.tolist(),
                "axis_direction": first_axis.tolist(),
            },
            "depends_on": [],
            "source_feature_ids": sorted([feature_id, *cap_ids]),
            "fit_tolerance_mm": fit_tolerance,
            "user_confirmed": False,
            "parameters_locked": False,
        })
    return [
        *cylinder_operations,
        {
            "id": cut_id,
            "name": "Observed_Hollow_Cylinder_Cut",
            "operation": "CUT",
            "parameters": {},
            "target": outer_id,
            "tool": inner_id,
            "depends_on": [outer_id, inner_id],
            "source_feature_ids": sources,
            "fit_tolerance_mm": fit_tolerance,
            "user_confirmed": False,
            "parameters_locked": False,
        },
    ]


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
    maximum_mm: float = 0.25,
) -> float:
    """Bound scan-fit tolerance by scale, sampled edge spacing, and absolute deviation."""
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not len(points)
            or triangles.ndim != 2 or triangles.shape[1:] != (3,)
            or not np.isfinite(points).all() or not math.isfinite(maximum_mm)
            or maximum_mm <= 0):
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_SETTINGS")
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    kernel_tolerance = max(1e-7, diagonal * 1e-9)
    coordinate_resolution = float(np.max(np.spacing(np.abs(points))))

    def checked(tolerance: float) -> float:
        if (not math.isfinite(coordinate_resolution)
                or coordinate_resolution > tolerance):
            raise GeneralReconstructionError(
                "COORDINATE_PRECISION_EXCEEDS_FIT_TOLERANCE"
            )
        return tolerance

    if not len(triangles):
        return checked(kernel_tolerance)

    sample_count = min(len(triangles), 50_000)
    stride = max(1, len(triangles) // sample_count)
    sample = triangles[::stride][:sample_count]
    edges = np.stack((sample[:, [1, 2, 0]], sample), axis=2)
    lengths = np.linalg.norm(
        points[edges[:, :, 0]] - points[edges[:, :, 1]], axis=2
    ).reshape(-1)
    usable = lengths[np.isfinite(lengths) & (lengths > kernel_tolerance)]
    if not len(usable):
        return checked(kernel_tolerance)
    sample_spacing = float(np.median(usable))
    scan_relative_cap = diagonal * 0.002
    tolerance = max(
        kernel_tolerance,
        min(maximum_mm, scan_relative_cap, sample_spacing * 1.5),
    )
    return checked(tolerance)


def _validate_candidate_sections(vertices, faces, stl_path: Path) -> dict[str, Any]:
    tolerance = _automatic_planar_patch_tolerance(vertices, faces)
    candidate = trimesh.load(str(stl_path), force="mesh", process=False)
    return validate_automatic_mesh_sections(
        vertices, faces, candidate.vertices, candidate.faces,
        sample_spacing_mm=tolerance,
        allowed_deviation_mm=tolerance,
    )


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


def _maximum_open_surface_face_budget(input_faces: int, initial_faces: int) -> int:
    """Allow one bounded retry above the initial candidate ceiling."""
    if (isinstance(input_faces, bool) or not isinstance(input_faces, int) or input_faces < 0
            or isinstance(initial_faces, bool) or not isinstance(initial_faces, int)
            or initial_faces < 4):
        raise ValueError("INVALID_FACE_BUDGET")
    refinement_ceiling = _OPEN_SURFACE_CANDIDATE_FACE_LIMIT * 2
    return max(initial_faces, refinement_ceiling)


_TESSELLATED_STEP_FACE_THRESHOLD = 20_000


def _write_tessellated_open_surface_draft(
    vertices: np.ndarray,
    faces: np.ndarray,
    output_dir: Path,
    *,
    observed_open_boundaries: list[dict[str, Any]],
    simplification_deviation: dict[str, Any] | None,
    simplification_face_budget: dict[str, Any],
    reconstruction_strategy: dict[str, Any],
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
    geometry_evidence = build_geometry_evidence(
        triangle_count=len(faces),
        surface_representation="TESSELLATED_AP242",
        unknown_regions=unknown_regions,
    )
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
        "reconstruction_strategy": reconstruction_strategy,
        "geometry_evidence": geometry_evidence,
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
        "reconstruction_strategy": reconstruction_strategy,
        "unknown_regions": unknown_regions,
        "geometry_evidence": geometry_evidence,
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
        "reconstruction_strategy": reconstruction_strategy,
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


def _validated_review_only_best_effort(
    candidate: Any,
    *,
    maximum_faces: int,
) -> dict[str, Any] | None:
    """Return a safe open mesh only when its over-budget error is measurable."""
    if not isinstance(candidate, dict):
        return None
    try:
        vertices = np.asarray(candidate.get('vertices'), dtype=np.float64)
        raw_faces = np.asarray(candidate.get('faces'))
        deviation = candidate.get('deviation')
        if (vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 3
                or not np.isfinite(vertices).all()
                or raw_faces.ndim != 2 or raw_faces.shape[1] != 3
                or not np.issubdtype(raw_faces.dtype, np.integer)
                or len(raw_faces) == 0 or len(raw_faces) > maximum_faces
                or not isinstance(deviation, dict)
                or deviation.get('within_limit') is not False):
            return None
        faces = np.asarray(raw_faces, dtype=np.int64)
        if faces.min() < 0 or faces.max() >= len(vertices):
            return None
        max_deviation = float(deviation['max_mm'])
        rms_deviation = float(deviation['rms_mm'])
        allowed_deviation = float(deviation['allowed_deviation_mm'])
        sampling_spacing = float(deviation['sampling_spacing_mm'])
        if (not all(math.isfinite(value) for value in (
                    max_deviation, rms_deviation, allowed_deviation, sampling_spacing))
                or max_deviation <= allowed_deviation or rms_deviation < 0
                or rms_deviation > max_deviation or allowed_deviation <= 0
                or sampling_spacing <= 0):
            return None
        _, edge_counts, _ = mesh_edge_incidence(
            faces, vertex_count=len(vertices), prefer_gpu=False,
        )
        if len(edge_counts) == 0 or np.any(edge_counts > 2) or not np.any(edge_counts == 1):
            return None
    except (KeyError, TypeError, ValueError, OverflowError, IndexError):
        return None
    return {
        'vertices': vertices.copy(),
        'faces': faces.copy(),
        'deviation': dict(deviation),
        'face_budget': candidate.get('face_budget'),
    }


def _all_vertices_coplanar_within_tolerance(
    vertices: np.ndarray,
    faces: np.ndarray,
    tolerance_mm: float,
) -> bool:
    """Bounded exact-planarity gate before fitting a source-preserved mesh."""
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1] != 3 or not len(points)
            or triangles.ndim != 2 or triangles.shape[1] != 3 or not len(triangles)
            or not math.isfinite(tolerance_mm) or tolerance_mm < 0):
        return False
    triangle_points = points[triangles]
    normals = np.cross(
        triangle_points[:, 1] - triangle_points[:, 0],
        triangle_points[:, 2] - triangle_points[:, 0],
    )
    lengths = np.linalg.norm(normals, axis=1)
    valid = np.isfinite(lengths) & (lengths > np.finfo(np.float64).eps)
    if not np.any(valid):
        return False
    normal = normals[np.flatnonzero(valid)[0]] / lengths[np.flatnonzero(valid)[0]]
    distances = np.abs((points - triangle_points[np.flatnonzero(valid)[0], 0]) @ normal)
    return bool(np.isfinite(distances).all() and distances.max(initial=0.0) <= tolerance_mm)


def prepare_open_surface_draft(
    raw: bytes,
    kind: str,
    scale_mm: float,
    output_dir: Path,
    *,
    checkpoint_store=None,
    progress_callback=None,
) -> dict[str, Any]:
    """Create a checked open-surface draft without inventing missing surfaces."""
    import io
    import tempfile
    from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh

    if (kind not in ('stl','obj','ply') or isinstance(scale_mm, bool)
            or not isinstance(scale_mm, (int, float, np.integer, np.floating))):
        raise GeneralReconstructionError('INVALID_INPUT')
    try:
        scale_mm = float(scale_mm)
    except (OverflowError, ValueError):
        raise GeneralReconstructionError('INVALID_INPUT') from None
    if not math.isfinite(scale_mm) or scale_mm <= 0:
        raise GeneralReconstructionError('INVALID_INPUT')
    pipeline_start = time.perf_counter()
    stage_timings: dict[str, float] = {}
    try:
        checkpoint = checkpoint_store.load_latest() if checkpoint_store else None
        checkpoint_stage = checkpoint[0] if checkpoint else None
        if checkpoint_stage == 'mesh_prepared':
            arrays, state = checkpoint[1], checkpoint[2]
            vertices, faces = arrays['vertices'], arrays['faces']
            input_vertex_count = state['input_vertex_count']
            deduplication_backend = state['deduplication_backend']
            edge_topology_backend = state['edge_topology_backend']
            prepared = {
                'vertices': arrays['prepared_vertices'],
                'faces': arrays['prepared_faces'],
                **state['prepared'],
            }
            preparation_fallback = state['preparation_fallback']
            review_only_candidate = state['review_only_candidate']
            stage_timings.update(state['stage_timings_seconds'])
            initial_face_budget = prepared['face_budget']['initial']
            maximum_face_budget = prepared['face_budget'].get(
                'reduction_ceiling', prepared['face_budget']['maximum'],
            )
            if progress_callback:
                progress_callback({
                    'type': 'STAGE_COMPLETED', 'stage': 'mesh_prepared',
                    'completed_stages': 2, 'total_stages': 4,
                })
        else:
            if checkpoint_stage == 'point_cloud_analyzed':
                arrays, state = checkpoint[1], checkpoint[2]
                vertices, faces = arrays['vertices'], arrays['faces']
                input_vertex_count = state['input_vertex_count']
                deduplication_backend = state['deduplication_backend']
                edge_topology_backend = state['edge_topology_backend']
                stage_timings.update(state['stage_timings_seconds'])
                if progress_callback:
                    progress_callback({
                        'type': 'STAGE_COMPLETED', 'stage': 'point_cloud_analyzed',
                        'completed_stages': 1, 'total_stages': 4,
                    })
            else:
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
                        input_vertices,min_gpu_vertices=GPU_MESH_DEDUP_MIN_VERTICES
                    ),
                    min_gpu_vertices=GPU_MESH_DEDUP_MIN_VERTICES,
                )
                with np.errstate(over='ignore', invalid='ignore'):
                    vertices*=scale_mm
                if not np.isfinite(vertices).all():
                    raise GeneralReconstructionError('SCALE_OVERFLOW')
                stage_timings['vertex_deduplication'] = time.perf_counter() - stage_start
                stage_start = time.perf_counter()
                _,counts,edge_topology_backend=mesh_edge_incidence(
                    faces,vertex_count=len(vertices),prefer_gpu=True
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
                if checkpoint_store:
                    checkpoint_store.save(
                        'point_cloud_analyzed', {'vertices': vertices, 'faces': faces},
                        {
                            'input_vertex_count': input_vertex_count,
                            'deduplication_backend': deduplication_backend,
                            'edge_topology_backend': edge_topology_backend,
                            'stage_timings_seconds': stage_timings,
                        },
                    )
                    if progress_callback:
                        progress_callback({
                            'type': 'STAGE_COMPLETED', 'stage': 'point_cloud_analyzed',
                            'completed_stages': 1, 'total_stages': 4,
                        })
            stage_start = time.perf_counter()
            initial_face_budget=_initial_open_surface_face_budget(len(faces))
            maximum_face_budget=_maximum_open_surface_face_budget(
                len(faces), initial_face_budget,
            )
            preparation_fallback = None
            review_only_candidate = None
        if checkpoint_stage == 'mesh_prepared':
            pass
        elif (len(faces) > maximum_face_budget
                and len(faces) < GPU_MESH_CLUSTER_MIN_FACES):
            # Do not spend CPU time reducing a dense open scan into a candidate
            # that cannot meet its deviation budget. Preserve the measured mesh.
            preparation_fallback = {
                'status': 'SOURCE_PRESERVED',
                'reason': 'SOURCE_EXCEEDS_REDUCTION_BUDGET',
                'source_face_count': len(faces),
                'reduction_ceiling': maximum_face_budget,
            }
            prepared = {
                'vertices': vertices.copy(),
                'faces': faces.copy(),
                'deviation': None,
                'face_budget': {
                    'initial': initial_face_budget,
                    'used': len(faces),
                    'maximum': len(faces),
                    'reduction_ceiling': maximum_face_budget,
                    'refinements': 0,
                    'ceiling_reached': True,
                    'strategy': 'SOURCE_PRESERVED_DENSE_INPUT',
                },
                'quality_review': {
                    'status': 'REVIEW_REQUIRED',
                    'reason': 'DENSE_SOURCE_PRESERVED',
                },
            }
        else:
            try:
                prepared=prepare_with_adaptive_face_budget(
                    prepare_reviewed_mesh,
                    vertices,
                    faces,
                    initial_faces=initial_face_budget,
                    maximum_faces=maximum_face_budget,
                    return_best_effort_at_cap=False,
                    all_vertices_referenced=(kind=='stl'),
                )
            except FaceBudgetExhausted as exc:
                best_effort = exc.best_effort if isinstance(exc.best_effort, dict) else {}
                best_effort_faces = best_effort.get('faces')
                best_effort_face_count = (
                    len(best_effort_faces)
                    if isinstance(best_effort_faces, (list, tuple, np.ndarray))
                    else None
                )
                review_candidate = _validated_review_only_best_effort(
                    best_effort, maximum_faces=maximum_face_budget,
                )
                if review_candidate is not None:
                    candidate_face_count = len(review_candidate['faces'])
                    is_distinct_candidate = not (
                        np.array_equal(review_candidate['vertices'], vertices)
                        and np.array_equal(review_candidate['faces'], faces)
                    )
                    try:
                        if not is_distinct_candidate:
                            raise ValueError('BEST_EFFORT_MATCHES_SOURCE')
                        output_dir.mkdir(parents=True, exist_ok=True)
                        preview_path = output_dir / 'review_only_best_effort.ply'
                        preview_bytes = trimesh.Trimesh(
                            vertices=review_candidate['vertices'],
                            faces=review_candidate['faces'],
                            process=False,
                        ).export(file_type='ply')
                        preview_path.write_bytes(preview_bytes)
                        review_only_candidate = {
                            'status': 'REVIEW_ONLY_CANDIDATE',
                            'file': preview_path.name,
                            'face_count': candidate_face_count,
                            'source_geometry_preserved': False,
                            'deviation': review_candidate['deviation'],
                            'export_allowed': False,
                        }
                    except (OSError, TypeError, ValueError, OverflowError):
                        review_only_candidate = None
                preparation_fallback = {
                    'status': 'SOURCE_PRESERVED',
                    'reason': exc.rejection_reason,
                    'source_face_count': len(faces),
                    'reduction_ceiling': maximum_face_budget,
                    'rejected_candidate_face_count': best_effort_face_count,
                    'rejected_simplification_deviation': best_effort.get('deviation'),
                    'review_only_candidate': (
                        review_only_candidate if review_only_candidate is not None
                        else {'status': 'UNAVAILABLE', 'export_allowed': False}
                    ),
                }
                prepared={
                    'vertices':vertices.copy(),
                    'faces':faces.copy(),
                    'deviation':None,
                    'face_budget':{
                        'initial':initial_face_budget,
                        'used':len(faces),
                        'maximum':len(faces),
                        'reduction_ceiling':maximum_face_budget,
                        'refinements':exc.refinements,
                        'ceiling_reached':True,
                        'strategy':'SOURCE_PRESERVED_AFTER_QUALITY_FAILURE',
                        'best_effort_candidate_face_count':best_effort_face_count,
                    },
                    'quality_review':{
                        'status':'REVIEW_REQUIRED',
                        'reason':exc.rejection_reason,
                    },
                }
            except Exception as exc:
                # A failed or unavailable reducer must not block a reviewable scan.
                # Preserve the exact source and make the fallback visible.
                preparation_fallback = {
                    'status': 'SOURCE_PRESERVED',
                    'reason': 'SIMPLIFICATION_UNAVAILABLE',
                    'error_class': type(exc).__name__,
                }
                prepared={
                    'vertices':vertices.copy(),
                    'faces':faces.copy(),
                    'deviation':None,
                    'face_budget':{
                        'initial':initial_face_budget,
                        'used':len(faces),
                        'maximum':len(faces),
                        'reduction_ceiling':maximum_face_budget,
                        'refinements':0,
                        'ceiling_reached':True,
                        'strategy':'SOURCE_PRESERVED_AFTER_REDUCTION_FAILURE',
                    },
                    'quality_review':{
                        'status':'REVIEW_REQUIRED',
                        'reason':'SIMPLIFICATION_UNAVAILABLE',
                    },
                }
        source_geometry_preserved=(
            np.array_equal(prepared['vertices'],vertices)
            and np.array_equal(prepared['faces'],faces)
        )
        prepared_face_budget=prepared.setdefault('face_budget',{})
        prepared_face_budget['candidate_face_count']=int(len(prepared['faces']))
        prepared_face_budget['reduction_applied']=not source_geometry_preserved
        if 'reduction_backend' in prepared:
            prepared_face_budget['reduction_backend']=prepared['reduction_backend']
        if checkpoint_stage != 'mesh_prepared':
            stage_timings['quality_limited_reduction'] = time.perf_counter() - stage_start
            if checkpoint_store:
                state = {
                    'input_vertex_count': input_vertex_count,
                    'deduplication_backend': deduplication_backend,
                    'edge_topology_backend': edge_topology_backend,
                    'prepared': {
                        key: value for key, value in prepared.items()
                        if key not in {'vertices', 'faces'}
                    },
                    'preparation_fallback': preparation_fallback,
                    'review_only_candidate': review_only_candidate,
                    'stage_timings_seconds': stage_timings,
                }
                state = json.loads(json.dumps(
                    state,
                    default=lambda value: value.item() if isinstance(value, np.generic) else str(value),
                    allow_nan=False,
                ))
                checkpoint_store.save(
                    'mesh_prepared',
                    {
                        'vertices': vertices,
                        'faces': faces,
                        'prepared_vertices': prepared['vertices'],
                        'prepared_faces': prepared['faces'],
                    },
                    state,
                )
                if progress_callback:
                    progress_callback({
                        'type': 'STAGE_COMPLETED', 'stage': 'mesh_prepared',
                        'completed_stages': 2, 'total_stages': 4,
                    })
        stage_start = time.perf_counter()
        prepared_edges,prepared_counts,_=mesh_edge_incidence(
            prepared['faces'],vertex_count=len(prepared['vertices']),prefer_gpu=True
        )
        observed_open_boundaries=open_boundary_envelopes(
            prepared['vertices'],prepared_edges[prepared_counts==1]
        )
        stage_timings['candidate_topology_and_boundaries'] = time.perf_counter() - stage_start
        prepared_deviation=prepared.get('deviation')
        deviation=prepared_deviation or {}
        diagonal=float(np.linalg.norm(np.ptp(prepared['vertices'],axis=0)))
        kernel_tolerance=max(1e-7,diagonal*1e-9)
        source_preserved_fallback = prepared['face_budget'].get('strategy') in {
            'SOURCE_PRESERVED_DENSE_INPUT',
            'SOURCE_PRESERVED_AFTER_QUALITY_FAILURE',
            'SOURCE_PRESERVED_AFTER_REDUCTION_FAILURE',
        }
        if source_preserved_fallback:
            if len(prepared['faces']) <= maximum_face_budget:
                rejected_dev = (
                    preparation_fallback.get('rejected_simplification_deviation')
                    if preparation_fallback else None
                )
                if isinstance(rejected_dev, dict):
                    fit_tolerance = _planar_patch_fit_tolerance(rejected_dev, diagonal)
                else:
                    fit_tolerance = _automatic_planar_patch_tolerance(
                        prepared['vertices'], prepared['faces'],
                    )
            else:
                fit_tolerance = 0.0
        elif (len(prepared['faces']) > maximum_face_budget
                and not isinstance(prepared_deviation, dict)):
            # Dense scans without a reviewed reduction stay as observed
            # triangles. Fitting the full raw mesh can consume unbounded time
            # and memory without adding evidence for the unobserved surface.
            fit_tolerance=0.0
        elif isinstance(prepared_deviation, dict):
            # Only spend the remaining measured error budget on analytic fits.
            fit_tolerance=_planar_patch_fit_tolerance(deviation,diagonal)
        else:
            fit_tolerance=_automatic_planar_patch_tolerance(
                prepared['vertices'],prepared['faces']
            )
        analytic_fit_requested=fit_tolerance>kernel_tolerance*1.01
        stage_start = time.perf_counter()
        if ((source_preserved_fallback and not analytic_fit_requested) or
                (len(prepared['faces']) >= _TESSELLATED_STEP_FACE_THRESHOLD
                 and not analytic_fit_requested)):
            # The checked AP242 roundtrip validates the source mesh directly;
            # serializing and reloading an intermediate STL here repeated the
            # same geometry check and added several seconds on dense scans.
            stage_timings['stl_roundtrip'] = 0.0
            reconstruction_strategy = select_reconstruction_strategy(
                source_geometry_kind="MESH",
                face_count=len(prepared['faces']),
                boundary_edge_count=int(np.count_nonzero(prepared_counts == 1)),
                nonmanifold_edge_count=int(np.count_nonzero(prepared_counts > 2)),
                tessellated_face_threshold=_TESSELLATED_STEP_FACE_THRESHOLD,
            )
            result=_write_tessellated_open_surface_draft(
                prepared['vertices'], prepared['faces'], output_dir,
                observed_open_boundaries=observed_open_boundaries,
                simplification_deviation=prepared['deviation'],
                simplification_face_budget=dict(prepared['face_budget']),
                reconstruction_strategy=reconstruction_strategy,
            )
        else:
            candidate=trimesh.Trimesh(vertices=prepared['vertices'],faces=prepared['faces'],process=False)
            stage_timings['stl_roundtrip'] = 0.0
            result=reconstruct_arbitrary_scan(
                Path(f'source.{kind}'), output_dir, scale_mm=1., sewing_tolerance=1e-6,
                max_faces=prepared['face_budget']['used'],
                planar_patch_tolerance_mm=fit_tolerance,
                cylindrical_patch_tolerance_mm=fit_tolerance,
                preloaded_mesh=candidate,
                simplification_face_budget=dict(prepared['face_budget']),
            )
        stage_timings['cad_surface_candidate'] = time.perf_counter() - stage_start
        if result['status']!='SUCCESS' or result['candidate_kind']!='OPEN_SURFACE':
            raise GeneralReconstructionError('OPEN_SURFACE_VALIDATION_FAILED')
        unknown=[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}]
        validation_path=output_dir/'validation.json'
        validation=json.loads(validation_path.read_text(encoding='utf-8'))
        validation['section_validation'] = _validate_candidate_sections(
            vertices, faces, Path(result['files']['stl']),
        )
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
        if preparation_fallback:
            validation['simplification_fallback']=preparation_fallback
        if prepared.get('quality_review'):
            validation['simplification_quality_review']=prepared['quality_review']
        if review_only_candidate is not None:
            validation['review_only_candidate'] = review_only_candidate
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
                'simplification_face_budget':prepared['face_budget'],
                'review_only_candidate':review_only_candidate,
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

    priority_order = sorted(
        range(len(planar_patches)),
        key=lambda index: (
            -len(planar_patches[index].get("face_indices", [])),
            -len(planar_patches[index].get("vertex_indices", [])),
            index,
        ),
    )
    selected_planes_by_vertex: dict[int, list[tuple[int, np.ndarray, float]]] = {}
    selected_indices: set[int] = set()
    rejected: set[int] = set()
    projected_by_vertex: dict[int, np.ndarray] = {}
    for patch_index in priority_order:
        patch = planar_patches[patch_index]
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
        pending_projections: dict[int, np.ndarray] = {}
        patch_conflicts = False
        for vertex_id in np.unique(vertex_ids):
            vertex_id = int(vertex_id)
            source = points[vertex_id]
            planes = selected_planes_by_vertex.get(vertex_id, [])
            constraints = np.asarray([entry[1] for entry in planes] + [normal])
            offsets = np.asarray([entry[2] for entry in planes] + [offset])
            displacement, _, _, _ = np.linalg.lstsq(
                constraints, offsets - constraints @ source, rcond=None
            )
            projected = source + displacement
            residual = np.abs(constraints @ projected - offsets)
            movement = float(np.linalg.norm(displacement))
            if (not np.isfinite(projected).all()
                    or np.any(residual > conflict_tolerance)
                    or movement > max_projection_mm + conflict_tolerance):
                patch_conflicts = True
                break
            pending_projections[vertex_id] = projected

        if patch_conflicts:
            rejected.add(patch_index)
            continue
        selected_indices.add(patch_index)
        for vertex_id in np.unique(vertex_ids):
            vertex_id = int(vertex_id)
            selected_planes_by_vertex.setdefault(vertex_id, []).append(
                (patch_index, normal, offset)
            )
            projected_by_vertex[vertex_id] = pending_projections[vertex_id]

    selected = [patch for index, patch in enumerate(planar_patches) if index in selected_indices]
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
                if key[0] == key[1] or np.linalg.norm(projected[key[0]] - projected[key[1]]) < 1e-7:
                    raise GeneralReconstructionError("DEGENERATE_EDGE")
                make_edge = BRepBuilderAPI_MakeEdge(
                    indexed_vertices[key[0]], indexed_vertices[key[1]]
                )
                if not make_edge.IsDone():
                    raise GeneralReconstructionError("EDGE_CONSTRUCTION_FAILED")
                indexed_edges[key] = make_edge.Edge()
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
    except (GeneralReconstructionError, Exception) as exc:
        if not planar_patches:
            raise GeneralReconstructionError(str(exc)) from exc
        try:
            result = _make_indexed_surface_shell(vertices, faces, [], projected_vertices={})
        except Exception as inner_exc:
            raise GeneralReconstructionError(str(inner_exc)) from inner_exc
        result[3]["build_fallback_reason"] = str(exc)
        result[3]["patch_count"] = 0
        result[3]["merged_face_count"] = 0
        return result

    if boundary_count(result[0]) == source_boundary_count:
        return result
    if not planar_patches:
        raise GeneralReconstructionError("Sewing changed open mesh boundaries")

    try:
        fallback = _make_indexed_surface_shell(vertices, faces, [], projected_vertices={})
    except Exception as exc:
        raise GeneralReconstructionError(str(exc)) from exc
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
    planar_patch_tolerance_mm: float | None = None,
    cylindrical_patch_tolerance_mm: float | None = None,
    preloaded_mesh: trimesh.Trimesh | None = None,
    simplification_face_budget: dict[str, Any] | None = None,
    *,
    checkpoint_store=None,
    progress_callback=None,
) -> dict[str, Any]:
    """Build a checked STEP draft from a triangle scan, preserving dense open scans.

    Closed meshes may produce a solid B-Rep. Dense open scans remain observed
    tessellated surfaces; this function never fills their unknown boundaries.
    """
    if (isinstance(scale_mm, bool)
            or not isinstance(scale_mm, (int, float, np.integer, np.floating))):
        raise GeneralReconstructionError("INVALID_SCALE_MM")
    try:
        scale_mm = float(scale_mm)
    except (OverflowError, ValueError):
        raise GeneralReconstructionError("INVALID_SCALE_MM") from None
    if not math.isfinite(scale_mm) or scale_mm <= 0:
        raise GeneralReconstructionError("INVALID_SCALE_MM")
    if not HAS_OCP:
        raise GeneralReconstructionError("OpenCASCADE (OCP) and CadQuery required for B-Rep reconstruction")
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    if (planar_patch_tolerance_mm is not None
            and (not math.isfinite(planar_patch_tolerance_mm)
                 or planar_patch_tolerance_mm < 0)):
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_TOLERANCE")
    if (cylindrical_patch_tolerance_mm is not None
            and (not math.isfinite(cylindrical_patch_tolerance_mm)
                 or cylindrical_patch_tolerance_mm < 0)):
        raise GeneralReconstructionError("INVALID_CYLINDRICAL_PATCH_TOLERANCE")

    output_dir.mkdir(parents=True, exist_ok=True)
    if any((output_dir / name).exists() for name in
           ('model.step', 'model.stl', 'model.py', 'model.cad.json', 'validation.json')):
        raise GeneralReconstructionError('OUTPUT_ALREADY_EXISTS')
    suffix = input_path.suffix.lower()
    checkpoint = checkpoint_store.load_latest() if checkpoint_store else None
    checkpoint_stage = checkpoint[0] if checkpoint else None
    if checkpoint_stage not in {'mesh_prepared', 'cpu_features_analyzed'}:
        checkpoint = None
        checkpoint_stage = None
    feature_checkpoint = checkpoint_stage == 'cpu_features_analyzed'
    if checkpoint is not None:
        arrays, state = checkpoint[1], checkpoint[2]
        vertices, faces = arrays['vertices'], arrays['faces']
        source_geometry_kind = state['source_geometry_kind']
        point_cloud_surface = state['point_cloud_surface']
        observed_point_count = state['observed_point_count']
        section_reference = (
            (arrays['section_vertices'], arrays['section_faces'])
            if state['has_section_reference'] else None
        )
        simplification_deviation = state['simplification_deviation']
        fit_floor = state['fit_floor']
        planar_patch_tolerance_mm = state['planar_patch_tolerance_mm']
        cylindrical_patch_tolerance_mm = state['cylindrical_patch_tolerance_mm']
        analytic_fit_requested = state['analytic_fit_requested']
        if feature_checkpoint:
            primitives = state['primitives']
            candidate_planar_patches = state['candidate_planar_patches']
        if progress_callback:
            progress_callback({
                'type': 'STAGE_COMPLETED',
                'stage': 'cpu_features_analyzed' if feature_checkpoint else 'mesh_prepared',
                'completed_stages': 3 if feature_checkpoint else 2,
                'total_stages': 4,
            })

    if checkpoint is None:
        # Load mesh or point cloud
        faces = None
        if suffix in (".obj", ".stl", ".ply", ".off"):
            if preloaded_mesh is not None:
                if not isinstance(preloaded_mesh, trimesh.Trimesh) or len(preloaded_mesh.faces) == 0:
                    raise GeneralReconstructionError("TOPOLOGY_REQUIRED")
                with np.errstate(over="ignore", invalid="ignore"):
                    vertices = np.asarray(preloaded_mesh.vertices, dtype=np.float64) * scale_mm
                faces = np.asarray(preloaded_mesh.faces, dtype=np.int32)
            else:
                try:
                    # Merge STL's duplicated triangle vertices so adjacent faces retain
                    # usable edge connectivity for safe decimation and B-Rep sewing.
                    m = trimesh.load(str(input_path), process=True)
                    if isinstance(m, trimesh.Scene):
                        geoms = [g for g in m.geometry.values() if hasattr(g, "faces") and len(g.faces) > 0]
                        m = trimesh.util.concatenate(geoms) if geoms else m
                    if hasattr(m, "faces") and len(m.faces) > 0:
                        if hasattr(m, "area_faces"):
                            non_null = m.area_faces > 1e-7
                            if not non_null.all():
                                m = m.copy()
                                m.update_faces(non_null)
                                m.remove_unreferenced_vertices()
                        try:
                            m.fix_normals()
                        except Exception:
                            pass
                        with np.errstate(over="ignore", invalid="ignore"):
                            vertices = np.asarray(m.vertices, dtype=np.float64) * scale_mm
                        faces = np.asarray(m.faces, dtype=np.int32)
                    else:
                        pts = load_scan(input_path, suffix.lstrip("."))
                        with np.errstate(over="ignore", invalid="ignore"):
                            vertices = np.asarray(pts, dtype=np.float64) * scale_mm
                except Exception:
                    pts = load_scan(input_path, suffix.lstrip("."))
                    with np.errstate(over="ignore", invalid="ignore"):
                        vertices = np.asarray(pts, dtype=np.float64) * scale_mm
        else:
            raise GeneralReconstructionError(f"Unsupported format: {suffix}")

        if not np.isfinite(vertices).all():
            raise GeneralReconstructionError("SCALE_OVERFLOW")

        point_cloud_surface = None
        source_geometry_kind = "POINT_CLOUD" if faces is None or len(faces) == 0 else "MESH"
        section_reference = (vertices, faces) if source_geometry_kind == "MESH" else None
        observed_point_count = None
        if faces is None or len(faces) == 0:
            from .pointcloud_surface import PointCloudSurfaceError, reconstruct_point_cloud_surface

            try:
                vertices, faces, point_cloud_surface = reconstruct_point_cloud_surface(vertices)
                observed_point_count = int(point_cloud_surface["input_point_count"])
            except PointCloudSurfaceError as exc:
                raise GeneralReconstructionError(
                    f'POINT_CLOUD_TOPOLOGY_REQUIRED:{exc}',
                    details={"surface_reconstruction": {"status": "NEEDS_CLARIFICATION", "reason_code": str(exc)}},
                ) from exc
            if (point_cloud_surface.get("status") == "PARTIAL_OPEN_SURFACE"
                    and not len(faces)):
                raise GeneralReconstructionError(
                    "POINT_CLOUD_PARTIAL_OPEN_SURFACE:NO_SAFE_TRIANGLES",
                    details={
                        "status": "PARTIAL_OPEN_SURFACE",
                        "surface_reconstruction": point_cloud_surface,
                    },
                )

        # Keep dense open boundaries unknown, but give the existing conservative
        # surface-fit path one bounded opportunity before falling back to triangles.
        fit_floor=max(1e-7,float(np.linalg.norm(np.ptp(vertices,axis=0)))*1e-9)
        planar_fit_was_automatic = planar_patch_tolerance_mm is None
        cylindrical_fit_was_automatic = cylindrical_patch_tolerance_mm is None
        if len(faces) >= _TESSELLATED_STEP_FACE_THRESHOLD:
            source_edges, source_edge_counts, _ = mesh_edge_incidence(
                faces, vertex_count=len(vertices)
            )
            if np.any(source_edge_counts > 2):
                raise GeneralReconstructionError("NONMANIFOLD_MESH")
            boundary_edges = source_edges[source_edge_counts == 1]
            if len(boundary_edges) and (
                planar_fit_was_automatic or cylindrical_fit_was_automatic
            ):
                automatic_fit_tolerance = _automatic_planar_patch_tolerance(vertices, faces)
                if planar_fit_was_automatic:
                    planar_patch_tolerance_mm = automatic_fit_tolerance
                if cylindrical_fit_was_automatic:
                    cylindrical_patch_tolerance_mm = automatic_fit_tolerance
        if planar_patch_tolerance_mm is None:
            planar_patch_tolerance_mm = 0.0
        if cylindrical_patch_tolerance_mm is None:
            cylindrical_patch_tolerance_mm = 0.0
        analytic_fit_requested=(
            planar_patch_tolerance_mm>=fit_floor
            or cylindrical_patch_tolerance_mm>=fit_floor
        )
        if len(faces) >= _TESSELLATED_STEP_FACE_THRESHOLD and not analytic_fit_requested:
            boundary_edges = source_edges[source_edge_counts == 1]
            if len(boundary_edges):
                reconstruction_strategy = select_reconstruction_strategy(
                    source_geometry_kind=source_geometry_kind,
                    face_count=len(faces),
                    boundary_edge_count=len(boundary_edges),
                    nonmanifold_edge_count=0,
                    tessellated_face_threshold=_TESSELLATED_STEP_FACE_THRESHOLD,
                )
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
                    reconstruction_strategy=reconstruction_strategy,
                )

        # Reduce dense meshes with topology-aware edge collapses. Stride sampling
        # (faces[::N]) creates artificial holes and disconnected shells.
        simplification_deviation = None
        if len(faces) > max_faces:
            from .scan_cleaning import prepare_reviewed_mesh

            try:
                prepared_mesh = prepare_reviewed_mesh(
                    vertices, faces, max_faces=max_faces, prefer_gpu_cluster=False
                )
            except ValueError as exc:
                details = {"reason": str(exc)}
                best_effort = getattr(exc, "best_effort", None)
                if isinstance(best_effort, dict):
                    details["simplification_deviation"] = best_effort.get("deviation")
                raise GeneralReconstructionError(str(exc), details=details) from exc
            vertices = np.asarray(prepared_mesh["vertices"], dtype=np.float64)
            faces = np.asarray(prepared_mesh["faces"], dtype=np.int64)
            simplification_deviation = prepared_mesh.get("deviation")

    if checkpoint_store and checkpoint is None:
        checkpoint_arrays = {'vertices': vertices, 'faces': faces}
        has_section_reference = section_reference is not None
        if has_section_reference:
            checkpoint_arrays['section_vertices'], checkpoint_arrays['section_faces'] = section_reference
        state = {
            'source_geometry_kind': source_geometry_kind,
            'point_cloud_surface': point_cloud_surface,
            'observed_point_count': observed_point_count,
            'has_section_reference': has_section_reference,
            'simplification_deviation': simplification_deviation,
            'fit_floor': fit_floor,
            'planar_patch_tolerance_mm': planar_patch_tolerance_mm,
            'cylindrical_patch_tolerance_mm': cylindrical_patch_tolerance_mm,
            'analytic_fit_requested': analytic_fit_requested,
        }
        state = json.loads(json.dumps(
            state,
            default=lambda value: value.item() if isinstance(value, np.generic) else str(value),
            allow_nan=False,
        ))
        checkpoint_store.save('mesh_prepared', checkpoint_arrays, state)
        if progress_callback:
            progress_callback({
                'type': 'STAGE_COMPLETED', 'stage': 'mesh_prepared',
                'completed_stages': 2, 'total_stages': 4,
            })

    if not feature_checkpoint:
        candidate_planar_patches: list[dict[str, Any]] = []
        reusable_planar_fit = planar_patch_tolerance_mm >= fit_floor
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
        if checkpoint_store:
            checkpoint_arrays = {'vertices': vertices, 'faces': faces}
            has_section_reference = section_reference is not None
            if has_section_reference:
                checkpoint_arrays['section_vertices'], checkpoint_arrays['section_faces'] = section_reference
            state = {
                'source_geometry_kind': source_geometry_kind,
                'point_cloud_surface': point_cloud_surface,
                'observed_point_count': observed_point_count,
                'has_section_reference': has_section_reference,
                'simplification_deviation': simplification_deviation,
                'fit_floor': fit_floor,
                'planar_patch_tolerance_mm': planar_patch_tolerance_mm,
                'cylindrical_patch_tolerance_mm': cylindrical_patch_tolerance_mm,
                'analytic_fit_requested': analytic_fit_requested,
                'primitives': primitives,
                'candidate_planar_patches': candidate_planar_patches,
            }
            state = json.loads(json.dumps(
                state,
                default=lambda value: value.item() if isinstance(value, np.generic) else str(value),
                allow_nan=False,
            ))
            checkpoint_store.save('cpu_features_analyzed', checkpoint_arrays, state)
            if progress_callback:
                progress_callback({
                    'type': 'STAGE_COMPLETED', 'stage': 'cpu_features_analyzed',
                    'completed_stages': 3, 'total_stages': 4,
                })

    # Open manifold scans can be represented as a compound of exact triangle
    # faces. Sewing these faces adds quadratic work without adding CAD surfaces.
    t0 = time.time()
    source_edges, source_edge_counts, topology_count_backend = mesh_edge_incidence(
        faces, vertex_count=len(vertices)
    )
    source_boundary_count = int(np.count_nonzero(source_edge_counts == 1))
    source_nonmanifold_count = int(np.count_nonzero(source_edge_counts > 2))
    if source_nonmanifold_count:
        raise GeneralReconstructionError("NONMANIFOLD_MESH")
    use_indexed_open_shell = source_boundary_count > 0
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
    reconstruction_strategy = select_reconstruction_strategy(
        source_geometry_kind=source_geometry_kind,
        face_count=len(faces),
        boundary_edge_count=source_boundary_count,
        nonmanifold_edge_count=source_nonmanifold_count,
        primitive_patch_count=(len(primitives["planar_faces"])
                               + len(primitives["cylindrical_patches"])),
        primitive_evidence=primitives,
        tessellated_face_threshold=_TESSELLATED_STEP_FACE_THRESHOLD,
        analytic_fit_requested=analytic_fit_requested,
    )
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
            reconstruction_strategy = select_reconstruction_strategy(
                source_geometry_kind=source_geometry_kind,
                face_count=len(faces),
                boundary_edge_count=source_boundary_count,
                nonmanifold_edge_count=0,
                tessellated_face_threshold=_TESSELLATED_STEP_FACE_THRESHOLD,
            )
            return _write_tessellated_open_surface_draft(
                vertices,
                faces,
                output_dir,
                observed_open_boundaries=source_open_regions,
                simplification_deviation=None,
                simplification_face_budget=(
                    simplification_face_budget
                    if simplification_face_budget is not None
                    else {
                        "initial": len(faces),
                        "used": len(faces),
                        "maximum": max_faces,
                        "refinements": 0,
                        "reduction_applied": False,
                        "strategy": "SOURCE_PRESERVED",
                    }
                ),
                reconstruction_strategy=reconstruction_strategy,
            )
        if not patches:
            projected_vertices = {}
        else:
            surface_representation="HYBRID_ANALYTIC_PLANAR_PATCHES"
        try:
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
        except GeneralReconstructionError as exc:
            if len(faces) >= _TESSELLATED_STEP_FACE_THRESHOLD:
                reconstruction_strategy = select_reconstruction_strategy(
                    source_geometry_kind=source_geometry_kind,
                    face_count=len(faces),
                    boundary_edge_count=source_boundary_count,
                    nonmanifold_edge_count=0,
                    tessellated_face_threshold=_TESSELLATED_STEP_FACE_THRESHOLD,
                )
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
                    reconstruction_strategy=reconstruction_strategy,
                )
            raise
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
                made_solid = solid_maker.Solid()
                if cq.Shape(made_solid).Volume() < 0:
                    made_solid = TopoDS.Solid_s(made_solid.Reversed())
                solid_obj = made_solid

    if solid_obj is not None:
        shape = cq.Shape(solid_obj)
    elif use_indexed_open_shell:
        shape = sewed_cq
    else:
        # Keep every shell and free face. Selecting just the first shell would
        # silently discard disconnected regions of the scan.
        shape = sewed_cq

    is_valid = shape.isValid()
    if not is_valid:
        try:
            from OCP.ShapeFix import ShapeFix_Shape
            sfs = ShapeFix_Shape(shape.wrapped)
            sfs.SetPrecision(1e-2)
            sfs.Perform()
            fixed_cand = cq.Shape(sfs.Shape())
            if fixed_cand.isValid():
                shape = fixed_cand
                is_valid = True
        except Exception:
            pass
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
    if input_path.is_file():
        with input_path.open("rb") as source_file:
            source_sha256 = hashlib.file_digest(source_file, "sha256").hexdigest()
        source_hash_basis = "SOURCE_FILE_BYTES"
    else:
        source_digest = hashlib.sha256(b"scan2cad-mesh-v1\0")
        source_digest.update(np.ascontiguousarray(vertices, dtype="<f8").tobytes())
        source_digest.update(np.ascontiguousarray(faces, dtype="<i8").tobytes())
        source_sha256 = source_digest.hexdigest()
        source_hash_basis = "RECONSTRUCTED_MESH_ARRAYS"
    unknown_regions = ([] if solid_count else [{
        "reason": "UNOBSERVED_SOURCE_SURFACE",
        "status": "UNKNOWN",
        "open_boundary_loop_count": len(source_open_regions),
    }])
    fallback_feature_id = "feat_arbitrary_brep_solid_1"
    hollow_operations = infer_observed_hollow_cylinder_operations(
        vertices, faces, primitives, source_is_closed=solid_count == 1,
    )
    cylinder_operation = (None if hollow_operations is not None else
                          infer_observed_cylinder_operation(
                              vertices, faces, primitives, source_is_closed=solid_count == 1,
                          ))
    fillet_operations = (
        None if hollow_operations is not None or cylinder_operation is not None else
        infer_observed_fillet_operations(
            vertices, faces, primitives, source_is_closed=solid_count == 1,
        )
    )
    rectangular_prism_operations = (
        None if hollow_operations is not None or cylinder_operation is not None
        or fillet_operations is not None else
        infer_observed_rectangular_prism_operations(
            vertices, faces, primitives, source_is_closed=solid_count == 1,
        )
    )
    rectangular_pocket_operations = (
        None if hollow_operations is not None or cylinder_operation is not None
        or fillet_operations is not None or rectangular_prism_operations is not None else
        infer_observed_rectangular_pocket_operations(
            vertices, faces, primitives, source_is_closed=solid_count == 1,
        )
    )
    revolve_operation = (
        None if hollow_operations is not None or cylinder_operation is not None
        or fillet_operations is not None
        or rectangular_prism_operations is not None or rectangular_pocket_operations is not None else
        infer_observed_revolve_operation(
            vertices, faces, primitives, source_is_closed=solid_count == 1,
        )
    )
    editable_operations = (
        hollow_operations if hollow_operations is not None else
        [cylinder_operation] if cylinder_operation is not None else
        fillet_operations if fillet_operations is not None else
        rectangular_prism_operations if rectangular_prism_operations is not None else
        rectangular_pocket_operations if rectangular_pocket_operations is not None else
        [revolve_operation] if revolve_operation is not None else []
    )
    scan_feature_graph = build_scan_feature_graph(
        primitives,
        source_sha256=source_sha256,
        source_hash_basis=source_hash_basis,
        fallback_feature_id=fallback_feature_id,
        unknown_regions=unknown_regions,
        editable_operations=editable_operations,
    )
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
            "simplification_deviation": simplification_deviation,
        },
        "primitives": primitives,
        "scan_feature_graph": scan_feature_graph,
        "reconstruction_strategy": reconstruction_strategy,
        "geometry_evidence": build_geometry_evidence(
            triangle_count=len(faces),
            surface_representation=surface_representation,
            unknown_regions=unknown_regions,
            primitives=primitives,
            source_geometry_kind=source_geometry_kind,
            observed_point_count=observed_point_count,
            surface_reconstruction=point_cloud_surface,
        ),
        "features": [
            {
                "id": fallback_feature_id,
                "name": "General_BRep_Solid" if solid_count else "General_BRep_Surface",
                "operation": "GENERAL_BREP_SOLID" if solid_count else "GENERAL_BREP_SURFACE",
                "parameters": {
                    "sewing_tolerance": sewing_tolerance,
                    "volume_mm3": vol,
                },
            }
        ],
        "result_feature": fallback_feature_id,
    }
    cad_json_path = output_dir / "model.cad.json"
    cad_json_path.write_text(json.dumps(cad_ir, indent=2), encoding="utf-8")

    # Validation
    geometry_evidence = cad_ir["geometry_evidence"]
    validation = {
        "status": "VALID" if is_valid else "INVALID_CANDIDATE",
        "is_valid": is_valid,
        "step_roundtrip_valid": step_roundtrip_valid,
        "candidate_kind": "SOLID" if solid_count else "OPEN_SURFACE",
        "topology_backend": topology_backend,
        "reconstruction_strategy": reconstruction_strategy,
        "unknown_regions": ([] if solid_count else [{
            "reason": "UNOBSERVED_SOURCE_SURFACE",
            "status": "UNKNOWN",
            "open_boundary_loop_count": len(source_open_regions),
        }]),
        "geometry_evidence": geometry_evidence,
        "point_cloud_surface_reconstruction": point_cloud_surface,
        "sewing_performed": not use_indexed_open_shell,
        "valid_faces_represented": int(valid_faces_count),
        "topology_count_backend": topology_count_backend,
        "step_geometry_tolerance_mm": signature_tolerance,
        "step_geometry_match": step_geometry_report,
        "surface_representation": surface_representation,
        "cylindrical_patch_fit": cylinder_fit,
        "simplification_deviation": simplification_deviation,
        "open_boundary_loop_count": len(source_open_regions),
        "planar_patch_aggregation": planar_patch_stats,
        "volume_mm3": vol,
        "solid_count": solid_count,
        "elapsed_seconds": round(time.time() - t0, 3),
        "input_file": input_path.name,
        "step_file": step_path.name,
        "stl_file": stl_path.name,
    }
    if section_reference is None:
        validation["section_validation"] = {
            "status": "NOT_ASSESSED",
            "units": "mm",
            "certified": False,
            "review_only": True,
            "reason": "POINT_CLOUD_SOURCE_HAS_NO_INDEPENDENT_MESH_SECTIONS",
        }
    else:
        validation["section_validation"] = _validate_candidate_sections(
            *section_reference, stl_path,
        )
    section_status = validation["section_validation"]["status"]
    candidate_is_valid = is_valid and section_status == "WITHIN_TOLERANCE"
    validation["geometry_is_valid"] = is_valid
    validation["is_valid"] = candidate_is_valid
    validation["status"] = (
        "INVALID_CANDIDATE" if section_status == "INVALID" else
        "VALID" if candidate_is_valid else
        "REVIEW_REQUIRED"
    )
    val_path = output_dir / "validation.json"
    val_path.write_text(json.dumps(validation, indent=2), encoding="utf-8")

    return {
        "status": "SUCCESS" if is_valid else "INVALID_CANDIDATE",
        "is_valid": is_valid,
        "candidate_is_valid": candidate_is_valid,
        "validation_status": validation["status"],
        "candidate_kind": "SOLID" if solid_count else "OPEN_SURFACE",
        "reconstruction_strategy": reconstruction_strategy,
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
