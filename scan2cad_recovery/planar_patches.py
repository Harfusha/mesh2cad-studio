"""Conservative grouping of edge-connected, nearly planar triangle regions."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import rust_geometry
from .mesh_components import connected_face_components


DEFAULT_MINIMUM_EXPORT_REDUCTION_RATIO = 0.1
MAX_ADAPTIVE_NORMAL_ANGLE_DEGREES = 15.0


def _boundary_loops(faces: np.ndarray) -> list[list[int]] | None:
    groups = None
    if (1 <= len(faces) <= 250_000 and faces.dtype == np.int64 and rust_geometry.rust_library_loaded()
            and getattr(rust_geometry._get_rust_lib(), "s2c_rust_feature_edge_groups", None) is not None):
        groups = rust_geometry.feature_edge_groups_rust(faces)
    if groups is None:
        edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        edges.sort(axis=1)
        unique, counts = np.unique(edges, axis=0, return_counts=True)
        if np.any(counts > 2):
            return None
        boundary = unique[counts == 1]
    else:
        if np.any(groups[:, 4] > 2):
            return None
        boundary = groups[groups[:, 4] == 1, :2]
        boundary = boundary[np.lexsort((boundary[:, 1], boundary[:, 0]))]
    adjacency: dict[int, list[int]] = {}
    for left, right in boundary:
        a, b = int(left), int(right)
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if not adjacency or any(len(neighbors) != 2 for neighbors in adjacency.values()):
        return None

    loops: list[list[int]] = []
    visited: set[int] = set()
    for start in sorted(adjacency):
        if start in visited:
            continue
        loop = [start]
        visited.add(start)
        previous = start
        current = min(adjacency[start])
        while current != start:
            if current in visited:
                return None
            loop.append(current)
            visited.add(current)
            first, second = adjacency[current]
            following = second if first == previous else first
            previous, current = current, following
        if len(loop) < 3:
            return None
        loops.append(loop)
    return loops


MAX_PLANAR_PATCH_CANDIDATES = 4096


def group_coplanar_triangle_patches(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    tolerance: float,
    angular_tolerance_degrees: float = 1.0,
    minimum_faces: int = 2,
    minimum_export_reduction_ratio: float = 0.0,
) -> list[dict[str, Any]]:
    """Group only manifold, edge-connected triangles supported by one plane.

    ``tolerance`` is the maximum allowed point-to-plane residual in the same
    units as ``vertices``. Ambiguous boundaries are rejected for triangle
    fallback by the caller. Coordinates are never changed by this helper.
    """
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not np.isfinite(points).all()
        or triangles.ndim != 2
        or triangles.shape[1:] != (3,)
        or not len(triangles)
        or np.any(triangles < 0)
        or np.any(triangles >= len(points))
    ):
        raise ValueError("INVALID_MESH_TOPOLOGY")
    if (
        not math.isfinite(tolerance)
        or tolerance <= 0
        or not math.isfinite(angular_tolerance_degrees)
        or angular_tolerance_degrees < 0
        or angular_tolerance_degrees >= 90
        or isinstance(minimum_faces, bool)
        or not isinstance(minimum_faces, int)
        or minimum_faces < 2
        or not math.isfinite(minimum_export_reduction_ratio)
        or minimum_export_reduction_ratio < 0
        or minimum_export_reduction_ratio >= 1
    ):
        raise ValueError("INVALID_PLANAR_PATCH_SETTINGS")

    tri_points = points[triangles]
    normals = np.cross(
        tri_points[:, 1] - tri_points[:, 0], tri_points[:, 2] - tri_points[:, 0]
    )
    lengths = np.linalg.norm(normals, axis=1)
    valid_faces = lengths > np.finfo(np.float64).eps
    normals[valid_faces] /= lengths[valid_faces, None]
    normals[~valid_faces] = 0.0

    directed = np.concatenate(
        (triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]])
    )
    edges = np.sort(directed, axis=1)
    face_ids = np.tile(np.arange(len(triangles), dtype=np.int64), 3)
    edge_order = np.lexsort((face_ids, edges[:, 1], edges[:, 0]))
    edges = edges[edge_order]
    face_ids = face_ids[edge_order]
    starts = np.r_[0, np.flatnonzero(np.any(edges[1:] != edges[:-1], axis=1)) + 1]
    ends = np.r_[starts[1:], len(edges)]

    candidate_pairs = np.empty((0, 2), dtype=np.int64)
    paired_edges = np.flatnonzero((ends - starts) == 2)
    if len(paired_edges):
        pair_starts = starts[paired_edges]
        left_faces = face_ids[pair_starts]
        right_faces = face_ids[pair_starts + 1]
        shared_edges = edges[pair_starts]
        candidate = valid_faces[left_faces] & valid_faces[right_faces]
        signed_alignments = np.sum(normals[left_faces] * normals[right_faces], axis=1)
        alignments = np.abs(signed_alignments)
        edge_lengths = np.linalg.norm(
            points[shared_edges[:, 1]] - points[shared_edges[:, 0]], axis=1
        )
        min_altitudes = np.minimum(
            lengths[left_faces], lengths[right_faces]
        ) / np.maximum(edge_lengths, np.finfo(np.float64).eps)
        # Triangle normals amplify vertex noise by the altitude opposite the shared edge.
        adaptive_angles = np.degrees(
            np.arctan2(
                4.0 * tolerance, np.maximum(min_altitudes, np.finfo(np.float64).eps)
            )
        )
        allowed_angles = np.maximum(
            angular_tolerance_degrees,
            np.minimum(MAX_ADAPTIVE_NORMAL_ANGLE_DEGREES, adaptive_angles),
        )
        candidate &= alignments >= np.cos(np.radians(allowed_angles))

        left_tips = triangles[left_faces].sum(axis=1) - shared_edges.sum(axis=1)
        right_tips = triangles[right_faces].sum(axis=1) - shared_edges.sum(axis=1)
        pair_normals = (
            normals[left_faces]
            + normals[right_faces] * np.where(signed_alignments < 0, -1.0, 1.0)[:, None]
        )
        pair_normal_lengths = np.linalg.norm(pair_normals, axis=1)
        candidate &= pair_normal_lengths > np.finfo(np.float64).eps
        pair_normals /= np.maximum(
            pair_normal_lengths[:, None], np.finfo(np.float64).eps
        )
        pair_points = np.stack(
            (
                points[shared_edges[:, 0]],
                points[shared_edges[:, 1]],
                points[left_tips],
                points[right_tips],
            ),
            axis=1,
        )
        pair_origins = np.mean(pair_points, axis=1)
        pair_residuals = np.abs(
            np.sum(
                (pair_points - pair_origins[:, None, :]) * pair_normals[:, None, :],
                axis=2,
            )
        )
        candidate &= np.max(pair_residuals, axis=1) <= tolerance
        candidate_pairs = np.column_stack(
            (left_faces[candidate], right_faces[candidate])
        )

    component_count, component_labels = connected_face_components(
        len(triangles), candidate_pairs
    )
    valid_face_indices = np.flatnonzero(valid_faces)
    label_order = np.argsort(component_labels[valid_face_indices], kind="stable")
    ordered_faces = valid_face_indices[label_order]
    ordered_labels = component_labels[ordered_faces]
    group_starts = np.r_[
        0, np.flatnonzero(ordered_labels[1:] != ordered_labels[:-1]) + 1
    ]
    group_ends = np.r_[group_starts[1:], len(ordered_faces)]
    group_sizes = group_ends - group_starts

    if minimum_export_reduction_ratio:
        eligible_sizes = group_sizes[group_sizes >= minimum_faces]
        maximum_possible_reduction = int(np.sum(eligible_sizes - 1))
        if maximum_possible_reduction < len(triangles) * minimum_export_reduction_ratio:
            return []

    edge_labels = (
        component_labels[candidate_pairs[:, 0]]
        if len(candidate_pairs)
        else np.empty(0, dtype=np.int32)
    )
    edge_order = np.argsort(edge_labels, kind="stable")
    ordered_edges = candidate_pairs[edge_order]
    ordered_edge_labels = edge_labels[edge_order]
    patches: list[dict[str, Any]] = []
    split_budget = MAX_PLANAR_PATCH_CANDIDATES

    def emit_or_split(
        face_indices: np.ndarray, edges: np.ndarray, depth: int = 0
    ) -> None:
        nonlocal split_budget
        if len(patches) >= MAX_PLANAR_PATCH_CANDIDATES:
            return
        if len(face_indices) < minimum_faces:
            return

        patch_faces = triangles[face_indices]
        used_vertices = np.unique(patch_faces)
        patch_points = points[used_vertices]
        origin = patch_points.mean(axis=0)
        _, _, right_vectors = np.linalg.svd(patch_points - origin, full_matrices=False)
        normal = right_vectors[-1]
        residuals = np.abs((patch_points - origin) @ normal)
        max_deviation = float(np.max(residuals))
        if max_deviation > tolerance:
            if (
                split_budget <= 0
                or depth >= 32
                or len(face_indices) < 2 * minimum_faces
            ):
                return
            face_centers = tri_points[face_indices].mean(axis=1)
            projections = (face_centers - origin) @ right_vectors[0]
            spatial_order = np.argsort(projections, kind="stable")
            middle = len(face_indices) // 2
            if middle == 0 or middle == len(face_indices):
                return
            split_budget -= 1
            rank = np.empty(len(face_indices), dtype=np.int64)
            rank[spatial_order] = np.arange(len(face_indices), dtype=np.int64)
            local_edges = (
                np.searchsorted(face_indices, edges)
                if len(edges)
                else np.empty((0, 2), dtype=np.int64)
            )
            edge_ranks = rank[local_edges] if len(local_edges) else local_edges
            left_edge_mask = (
                np.all(edge_ranks < middle, axis=1)
                if len(edge_ranks)
                else np.zeros(0, dtype=bool)
            )
            right_edge_mask = (
                np.all(edge_ranks >= middle, axis=1)
                if len(edge_ranks)
                else np.zeros(0, dtype=bool)
            )
            children = (
                (np.sort(face_indices[spatial_order[:middle]]), edges[left_edge_mask]),
                (np.sort(face_indices[spatial_order[middle:]]), edges[right_edge_mask]),
            )
            for child_indices, child_edges in children:
                if not len(child_indices):
                    continue
                child_pairs = (
                    np.searchsorted(child_indices, child_edges)
                    if len(child_edges)
                    else np.empty((0, 2), dtype=np.int64)
                )
                child_count, child_labels = connected_face_components(
                    len(child_indices), child_pairs
                )
                if child_count == 1:
                    emit_or_split(child_indices, child_edges, depth + 1)
                    continue
                local_child_labels = child_labels
                child_order = np.argsort(local_child_labels, kind="stable")
                child_indices = child_indices[child_order]
                ordered_child_labels = local_child_labels[child_order]
                starts = np.r_[
                    0,
                    np.flatnonzero(
                        ordered_child_labels[1:] != ordered_child_labels[:-1]
                    )
                    + 1,
                ]
                ends = np.r_[starts[1:], len(child_indices)]
                if len(child_edges):
                    child_edge_labels = local_child_labels[child_pairs[:, 0]]
                    child_edge_order = np.argsort(child_edge_labels, kind="stable")
                    sorted_child_edges = child_edges[child_edge_order]
                    sorted_child_edge_labels = child_edge_labels[child_edge_order]
                else:
                    sorted_child_edges = child_edges
                    sorted_child_edge_labels = np.empty(0, dtype=np.int32)
                for start, end in zip(starts, ends):
                    label = ordered_child_labels[start]
                    edge_start = np.searchsorted(
                        sorted_child_edge_labels, label, side="left"
                    )
                    edge_end = np.searchsorted(
                        sorted_child_edge_labels, label, side="right"
                    )
                    emit_or_split(
                        np.sort(child_indices[start:end]),
                        sorted_child_edges[edge_start:edge_end],
                        depth + 1,
                    )
            return

        loops = _boundary_loops(patch_faces)
        if loops is None:
            return
        patches.append(
            {
                "face_indices": face_indices.tolist(),
                "vertex_indices": used_vertices.tolist(),
                "boundary_loops": loops,
                "origin": origin.tolist(),
                "normal": normal.tolist(),
                "max_deviation": max_deviation,
                "rms_deviation": float(np.sqrt(np.mean(np.square(residuals)))),
            }
        )

    group_order = np.argsort(-group_sizes, kind="stable")
    for group_index in group_order:
        group_start = group_starts[group_index]
        group_end = group_ends[group_index]
        if len(patches) >= MAX_PLANAR_PATCH_CANDIDATES:
            break
        if group_end - group_start < minimum_faces:
            continue
        label = ordered_labels[group_start]
        edge_start = np.searchsorted(ordered_edge_labels, label, side="left")
        edge_end = np.searchsorted(ordered_edge_labels, label, side="right")
        emit_or_split(
            ordered_faces[group_start:group_end], ordered_edges[edge_start:edge_end]
        )

    patches.sort(
        key=lambda patch: (-len(patch["face_indices"]), patch["face_indices"][0])
    )
    return patches


def select_planar_patches_for_export(
    patches: list[dict[str, Any]],
    *,
    total_face_count: int,
    minimum_reduction_ratio: float = 0.1,
) -> tuple[list[dict[str, Any]], int, str | None]:
    """Avoid expensive patch B-Reps when they barely reduce STEP face count."""
    if total_face_count < 0:
        raise ValueError("total_face_count must be nonnegative")
    if (
        not math.isfinite(minimum_reduction_ratio)
        or not 0 <= minimum_reduction_ratio < 1
    ):
        raise ValueError("minimum_reduction_ratio must be in [0, 1)")
    if not patches or total_face_count == 0:
        return [], total_face_count, None

    covered: set[int] = set()
    for patch in patches:
        face_indices = [int(index) for index in patch.get("face_indices", [])]
        if (
            not face_indices
            or any(index < 0 or index >= total_face_count for index in face_indices)
            or covered.intersection(face_indices)
        ):
            raise ValueError(
                "planar patch face indices must be nonempty, in range, and disjoint"
            )
        covered.update(face_indices)

    exported_face_count = total_face_count - len(covered) + len(patches)
    reduction_ratio = (total_face_count - exported_face_count) / total_face_count
    if reduction_ratio < minimum_reduction_ratio:
        return [], total_face_count, "INSUFFICIENT_FACE_REDUCTION"
    return patches, exported_face_count, None
