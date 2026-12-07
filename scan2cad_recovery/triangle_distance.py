"""Pure NumPy distance helpers for triangle meshes."""

from __future__ import annotations

import math
from typing import Callable, cast

import numpy as np


def point_triangle_distance(point: np.ndarray, triangle: np.ndarray) -> float:
    """Return exact Euclidean distance to a triangle, including degenerate faces."""
    p = np.asarray(point, dtype=np.float64)
    tri = np.asarray(triangle, dtype=np.float64)
    if p.shape != (3,) or tri.shape != (3, 3):
        raise ValueError("POINT_TRIANGLE_SHAPE_INVALID")
    if not np.isfinite(p).all() or not np.isfinite(tri).all():
        raise ValueError("POINT_TRIANGLE_NONFINITE")

    a, b, c = tri
    ab, ac = b - a, c - a
    normal = np.cross(ab, ac)
    normal_sq = float(np.dot(normal, normal))
    if not math.isfinite(normal_sq):
        raise ValueError("POINT_TRIANGLE_NUMERIC_RANGE")
    if normal_sq > np.finfo(np.float64).tiny:
        signed = float(np.dot(p - a, normal))
        beta = float(np.dot(np.cross(p - a, ac), normal)) / normal_sq
        gamma = float(np.dot(np.cross(ab, p - a), normal)) / normal_sq
        alpha = 1.0 - beta - gamma
        if alpha >= 0.0 and beta >= 0.0 and gamma >= 0.0:
            return abs(signed) / math.sqrt(normal_sq)

    def segment_distance(start: np.ndarray, end: np.ndarray) -> float:
        edge = end - start
        length_sq = float(np.dot(edge, edge))
        if length_sq <= np.finfo(np.float64).tiny:
            return float(np.linalg.norm(p - start))
        t = float(np.clip(np.dot(p - start, edge) / length_sq, 0.0, 1.0))
        return float(np.linalg.norm((p - start) - t * edge))

    return min(segment_distance(a, b), segment_distance(b, c), segment_distance(c, a))


def point_triangle_distances(points: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Return paired point-to-triangle distances, including degenerate faces."""
    pts = np.asarray(points, dtype=np.float64)
    tri = np.asarray(triangles, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1:] != (3,) or tri.shape != (len(pts), 3, 3):
        raise ValueError("POINT_TRIANGLE_SHAPE_INVALID")
    if not np.isfinite(pts).all() or not np.isfinite(tri).all():
        raise ValueError("POINT_TRIANGLE_NONFINITE")
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    ab, ac, ap = b - a, c - a, pts - a
    def dot(left: np.ndarray, right: np.ndarray) -> np.ndarray:
        return cast(np.ndarray, np.einsum("ij,ij->i", left, right))

    normal = np.cross(ab, ac)
    normal_sq = dot(normal, normal)
    valid = np.isfinite(normal_sq) & (normal_sq > np.finfo(np.float64).tiny)
    signed = dot(ap, normal)
    beta = np.divide(
        dot(np.cross(ap, ac), normal), normal_sq, out=np.zeros_like(signed), where=valid
    )
    gamma = np.divide(
        dot(np.cross(ab, ap), normal), normal_sq, out=np.zeros_like(signed), where=valid
    )
    inside = valid & (beta >= 0) & (gamma >= 0) & ((1 - beta - gamma) >= 0)
    result = np.full(len(pts), np.inf)
    result[inside] = np.abs(signed[inside]) / np.sqrt(normal_sq[inside])
    outside = ~inside
    for start, end in ((a, b), (b, c), (c, a)):
        edge = end - start
        length_sq = dot(edge, edge)
        amount = np.divide(
            dot(pts - start, edge),
            length_sq,
            out=np.zeros_like(signed),
            where=length_sq > np.finfo(np.float64).tiny,
        )
        residual = (pts - start) - np.clip(amount, 0.0, 1.0)[:, None] * edge
        distances = np.linalg.norm(residual, axis=1)
        result[outside] = np.minimum(result[outside], distances[outside])
    if not np.isfinite(result).all():
        raise ValueError("POINT_TRIANGLE_NUMERIC_RANGE")
    return result


def point_triangle_distances_safe(
    points: np.ndarray, triangles: np.ndarray
) -> np.ndarray:
    """Use native distances and correct sensitive faces on legacy runtimes."""
    from . import rust_geometry

    paired = rust_geometry.point_triangle_distances_with_sensitivity_rust(
        points, triangles
    )
    if paired is None:
        native = rust_geometry.point_triangle_distances_rust(points, triangles)
        if native is None:
            return point_triangle_distances(points, triangles)
        tri = np.asarray(triangles, dtype=np.float64)
        ab, ac = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        normal = np.cross(ab, ac)
        normal_sq = np.einsum("ij,ij->i", normal, normal)
        edge_product = np.einsum("ij,ij->i", ab, ab) * np.einsum(
            "ij,ij->i", ac, ac
        )
        sensitive = (
            ~np.isfinite(normal_sq)
            | ~np.isfinite(edge_product)
            | (
                normal_sq
                <= np.finfo(np.float64).eps
                * np.maximum(edge_product, np.finfo(np.float64).tiny)
            )
        )
    else:
        native, sensitive = paired
        tri = np.asarray(triangles, dtype=np.float64)
    if np.any(sensitive):
        native[sensitive] = point_triangle_distances(
            np.asarray(points)[sensitive], tri[sensitive]
        )
    return native


def _bounded_candidate_faces(
    tree: object,
    point: np.ndarray,
    nearest_centroid_distance: float,
    maximum_triangle_radius: float,
    *,
    candidate_limit: int,
) -> list[int]:
    """Check candidate count before asking a spatial tree to allocate the list."""
    radius = float(nearest_centroid_distance) + float(maximum_triangle_radius)
    radius += np.finfo(np.float64).eps * max(radius, 1.0) * 16.0
    query_ball_point_length = cast(
        Callable[..., int], getattr(tree, "query_ball_point")
    )
    candidate_count = int(
        query_ball_point_length(point, radius, workers=1, return_length=True)
    )
    if candidate_count > candidate_limit:
        raise ValueError("DEVIATION_CANDIDATE_RESOURCE_LIMIT")
    query_ball_point_faces = cast(
        Callable[..., list[int]], getattr(tree, "query_ball_point")
    )
    candidate_faces = query_ball_point_faces(
        point, radius, workers=1, return_sorted=False
    )
    if not candidate_faces:
        raise ValueError("DEVIATION_SPATIAL_INDEX_INVARIANT_FAILED")
    return candidate_faces
