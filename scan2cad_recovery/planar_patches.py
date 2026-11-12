"""Conservative grouping of edge-connected, nearly planar triangle regions."""

from __future__ import annotations

import math

import numpy as np


DEFAULT_MINIMUM_EXPORT_REDUCTION_RATIO = 0.1


def _boundary_loops(faces: np.ndarray) -> list[list[int]] | None:
    edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    edges.sort(axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    if np.any(counts > 2):
        return None
    boundary = unique[counts == 1]
    adjacency: dict[int, list[int]] = {}
    for left, right in boundary:
        a, b = int(left), int(right)
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if not adjacency or any(len(neighbors) != 2 for neighbors in adjacency.values()):
        return None

    remaining = {tuple(map(int, edge)) for edge in boundary}
    loops: list[list[int]] = []
    while remaining:
        start = min(min(edge) for edge in remaining)
        loop = [start]
        previous = None
        current = start
        while True:
            candidates = sorted(
                neighbor for neighbor in adjacency[current]
                if tuple(sorted((current, neighbor))) in remaining
                and neighbor != previous
            )
            if not candidates:
                return None
            following = candidates[0]
            remaining.remove(tuple(sorted((current, following))))
            if following == start:
                break
            if following in loop:
                return None
            loop.append(following)
            previous, current = current, following
        if len(loop) < 3:
            return None
        loops.append(loop)
    return loops


def group_coplanar_triangle_patches(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    tolerance: float,
    angular_tolerance_degrees: float = 1.0,
    minimum_faces: int = 2,
    minimum_export_reduction_ratio: float = 0.0,
) -> list[dict]:
    """Group only manifold, edge-connected triangles supported by one plane.

    ``tolerance`` is the maximum allowed point-to-plane residual in the same
    units as ``vertices``. Ambiguous boundaries are rejected for triangle
    fallback by the caller. Coordinates are never changed by this helper.
    """
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not np.isfinite(points).all()
            or triangles.ndim != 2 or triangles.shape[1:] != (3,)
            or not len(triangles) or np.any(triangles < 0)
            or np.any(triangles >= len(points))):
        raise ValueError("INVALID_MESH_TOPOLOGY")
    if (not math.isfinite(tolerance) or tolerance <= 0
            or not math.isfinite(angular_tolerance_degrees)
            or angular_tolerance_degrees < 0 or angular_tolerance_degrees >= 90
            or isinstance(minimum_faces, bool) or not isinstance(minimum_faces, int)
            or minimum_faces < 2
            or not math.isfinite(minimum_export_reduction_ratio)
            or minimum_export_reduction_ratio < 0
            or minimum_export_reduction_ratio >= 1):
        raise ValueError("INVALID_PLANAR_PATCH_SETTINGS")

    tri_points = points[triangles]
    normals = np.cross(tri_points[:, 1] - tri_points[:, 0], tri_points[:, 2] - tri_points[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    valid_faces = lengths > np.finfo(np.float64).eps
    normals[valid_faces] /= lengths[valid_faces, None]
    normals[~valid_faces] = 0.0

    directed = np.concatenate((triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]))
    edges = np.sort(directed, axis=1)
    face_ids = np.tile(np.arange(len(triangles), dtype=np.int64), 3)
    edge_order = np.lexsort((face_ids, edges[:, 1], edges[:, 0]))
    edges = edges[edge_order]
    face_ids = face_ids[edge_order]
    starts = np.r_[0, np.flatnonzero(np.any(edges[1:] != edges[:-1], axis=1)) + 1]
    ends = np.r_[starts[1:], len(edges)]

    parent = np.arange(len(triangles), dtype=np.int64)
    rank = np.zeros(len(triangles), dtype=np.uint8)

    def find(item: int) -> int:
        root = item
        while parent[root] != root:
            root = int(parent[root])
        while parent[item] != item:
            next_item = int(parent[item])
            parent[item] = root
            item = next_item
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

    min_alignment = math.cos(math.radians(angular_tolerance_degrees))
    paired_edges = np.flatnonzero((ends - starts) == 2)
    if len(paired_edges):
        pair_starts = starts[paired_edges]
        left_faces = face_ids[pair_starts]
        right_faces = face_ids[pair_starts + 1]
        shared_edges = edges[pair_starts]
        candidate = valid_faces[left_faces] & valid_faces[right_faces]
        alignments = np.abs(np.sum(normals[left_faces] * normals[right_faces], axis=1))
        candidate &= alignments >= min_alignment

        origins = points[shared_edges[:, 0]]
        left_tips = triangles[left_faces].sum(axis=1) - shared_edges.sum(axis=1)
        right_tips = triangles[right_faces].sum(axis=1) - shared_edges.sum(axis=1)
        left_residuals = np.abs(np.sum(
            (points[left_tips] - origins) * normals[left_faces], axis=1
        ))
        right_residuals = np.abs(np.sum(
            (points[right_tips] - origins) * normals[left_faces], axis=1
        ))
        candidate &= (left_residuals <= tolerance) & (right_residuals <= tolerance)
        for left, right in zip(left_faces[candidate], right_faces[candidate]):
            union(int(left), int(right))

    groups: dict[int, list[int]] = {}
    for face_index in range(len(triangles)):
        if valid_faces[face_index]:
            groups.setdefault(find(face_index), []).append(face_index)

    if minimum_export_reduction_ratio:
        maximum_possible_reduction = sum(
            len(group) - 1 for group in groups.values()
            if len(group) >= minimum_faces
        )
        if maximum_possible_reduction < len(triangles) * minimum_export_reduction_ratio:
            return []

    patches = []
    for group in groups.values():
        if len(group) < minimum_faces:
            continue
        face_indices = np.asarray(group, dtype=np.int64)
        patch_faces = triangles[face_indices]
        used_vertices = np.unique(patch_faces)
        patch_points = points[used_vertices]
        origin = patch_points.mean(axis=0)
        _, _, right_vectors = np.linalg.svd(patch_points - origin, full_matrices=False)
        normal = right_vectors[-1]
        residuals = np.abs((patch_points - origin) @ normal)
        max_deviation = float(np.max(residuals))
        if max_deviation > tolerance:
            continue
        loops = _boundary_loops(patch_faces)
        if loops is None:
            continue
        patches.append({
            "face_indices": face_indices.tolist(),
            "vertex_indices": used_vertices.tolist(),
            "boundary_loops": loops,
            "origin": origin.tolist(),
            "normal": normal.tolist(),
            "max_deviation": max_deviation,
        })

    patches.sort(key=lambda patch: (-len(patch["face_indices"]), patch["face_indices"][0]))
    return patches


def select_planar_patches_for_export(
    patches: list[dict],
    *,
    total_face_count: int,
    minimum_reduction_ratio: float = 0.1,
) -> tuple[list[dict], int, str | None]:
    """Avoid expensive patch B-Reps when they barely reduce STEP face count."""
    if total_face_count < 0:
        raise ValueError("total_face_count must be nonnegative")
    if not math.isfinite(minimum_reduction_ratio) or not 0 <= minimum_reduction_ratio < 1:
        raise ValueError("minimum_reduction_ratio must be in [0, 1)")
    if not patches or total_face_count == 0:
        return [], total_face_count, None

    covered: set[int] = set()
    for patch in patches:
        face_indices = [int(index) for index in patch.get("face_indices", [])]
        if (not face_indices or any(index < 0 or index >= total_face_count for index in face_indices)
                or covered.intersection(face_indices)):
            raise ValueError("planar patch face indices must be nonempty, in range, and disjoint")
        covered.update(face_indices)

    exported_face_count = total_face_count - len(covered) + len(patches)
    reduction_ratio = (total_face_count - exported_face_count) / total_face_count
    if reduction_ratio < minimum_reduction_ratio:
        return [], total_face_count, "INSUFFICIENT_FACE_REDUCTION"
    return patches, exported_face_count, None
