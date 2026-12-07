from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh

from ..mesh_components import (
    component_boundary_signature,
    component_euler_signature,
    connected_face_components,
)
from ..planar_patches import (
    group_coplanar_triangle_patches,
    select_planar_patches_for_export,
)
from .errors import GeneralReconstructionError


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
    if (
        pairs.ndim != 2
        or pairs.shape[1] != 2
        or not np.issubdtype(pairs.dtype, np.integer)
    ):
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

    def envelope(
        edge_count: int, minimum: np.ndarray, maximum: np.ndarray, **extra: Any
    ) -> dict[str, Any]:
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
        return [
            envelope(
                len(pairs),
                observed.min(axis=0),
                observed.max(axis=0),
                detail_limited=True,
            )
        ]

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

    roots = np.fromiter(
        (find(int(edge[0])) for edge in pairs), dtype=np.int64, count=len(pairs)
    )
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
            int(counts[index]),
            minimum[index],
            maximum[index],
            boundary_type="OPEN_CHAIN_OR_BRANCH" if branches[index] else "LOOP",
        )
        for index in range(len(unique_roots))
    ]
    regions.sort(
        key=lambda item: (-item["edge_count"], tuple(item["min"]), tuple(item["max"]))
    )
    if len(regions) <= max_regions:
        return regions

    kept = regions[: max_regions - 1]
    grouped = regions[max_regions - 1 :]
    kept.append(
        envelope(
            sum(region["edge_count"] for region in grouped),
            np.min([region["min"] for region in grouped], axis=0),
            np.max([region["max"] for region in grouped], axis=0),
            boundary_type="MULTIPLE_OPEN_BOUNDARIES",
            component_count=len(grouped),
            detail_limited=True,
        )
    )
    return kept


def _simplify_mesh_pymeshlab(
    vertices: np.ndarray,
    faces: np.ndarray,
    max_faces: int,
    *,
    vertex_quality: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    import pymeshlab  # type: ignore[import-untyped]

    if vertex_quality is not None:
        vertex_quality = np.asarray(vertex_quality, dtype=np.float64)
        if (
            vertex_quality.shape != (len(vertices),)
            or not np.isfinite(vertex_quality).all()
            or np.any(vertex_quality < 0)
            or np.any(vertex_quality > 1)
        ):
            raise GeneralReconstructionError(
                "Invalid per-vertex simplification weights"
            )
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
    vertices: np.ndarray | trimesh.Trimesh,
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
    importance = np.clip((selected_angles - threshold) / spread, 0.0, 1.0)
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
        raise GeneralReconstructionError(
            f"Topology-aware mesh reduction failed: {exc}"
        ) from exc

    if len(reduced_faces) == 0 or len(reduced_faces) > max_faces:
        raise GeneralReconstructionError(
            "Mesh reducer returned an empty or oversized result"
        )
    reduced = trimesh.Trimesh(
        vertices=reduced_vertices, faces=reduced_faces, process=False
    )
    reduced_component_count, reduced_component_labels = connected_face_components(
        len(reduced.faces), np.asarray(reduced.face_adjacency, dtype=np.int64)
    )
    reduced_components = reduced_component_count
    if reduced_components != source_components:
        raise GeneralReconstructionError(
            "Mesh reduction changed the number of connected components"
        )
    if (
        component_euler_signature(reduced_faces, reduced_component_labels)
        != source_component_euler
    ):
        raise GeneralReconstructionError(
            "Mesh reduction changed topology within a connected component"
        )
    source_boundary = component_boundary_signature(faces, source_component_labels)
    reduced_boundary = component_boundary_signature(
        reduced_faces, reduced_component_labels
    )
    if reduced_boundary != source_boundary:
        raise GeneralReconstructionError("Mesh reduction changed boundary topology")
    if source.is_watertight and not reduced.is_watertight:
        raise GeneralReconstructionError("Mesh reduction damaged watertight topology")
    if source_euler != reduced.euler_number:
        raise GeneralReconstructionError(
            "Mesh reduction changed topology, including openings or tunnels"
        )
    return np.asarray(reduced.vertices, dtype=np.float64), np.asarray(
        reduced.faces, dtype=np.int64
    )


def _automatic_planar_patch_tolerance(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    maximum_mm: float = 0.25,
) -> float:
    """Bound scan-fit tolerance by scale, sampled edge spacing, and absolute deviation."""
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not len(points)
        or triangles.ndim != 2
        or triangles.shape[1:] != (3,)
        or not np.isfinite(points).all()
        or not math.isfinite(maximum_mm)
        or maximum_mm <= 0
    ):
        raise GeneralReconstructionError("INVALID_PLANAR_PATCH_SETTINGS")
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    kernel_tolerance = max(1e-7, diagonal * 1e-9)
    coordinate_resolution = float(np.max(np.spacing(np.abs(points))))

    def checked(tolerance: float) -> float:
        if (
            not math.isfinite(coordinate_resolution)
            or coordinate_resolution > tolerance
        ):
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
