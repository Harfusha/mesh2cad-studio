"""Conservative, read-only projection of photo regions onto observed mesh faces."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sized
from typing import Any, Literal

import numpy as np

from .store import Store

from scan2cad_recovery.rust_geometry import (
    classify_photo_depth_ties_rust,
    classify_triangle_visibility_batch_rust,
    clip_polygons_to_image_rust,
    clip_rasterize_polygons_to_image_rust,
    duplicate_photo_face_keys_rust,
    rasterize_triangle_depth_into_rust,
    rasterize_triangles_depth_into_rust,
    rasterize_triangle_samples_rust,
    triangle_visibility_batch_rust_available,
)


_MIN_CONFIDENCE = 0.7
_MAX_ANNOTATIONS = 64
_MAX_FACES = 2_000_000
# An N-face triangle mesh can reference at most 3*N distinct vertices.
# Reject excessive unreferenced vertex payloads before full-scene projection.
_MAX_VERTICES = 3 * _MAX_FACES
_MAX_IMAGE_DIMENSION = 16_000
_MAX_OUTPUT_FACES_PER_REGION = 10_000
_MAX_OUTPUT_RLE_RUNS_PER_REGION = 10_000
_MAX_ROI_POLYGON_EDGE_CHECKS = 50_000_000
_FACE_CHUNK_SIZE = 100_000
# shortcut: sample centers miss some subpixel visibility; upgrade before masks become metrology evidence.
_MAX_VISIBILITY_GRID_CELLS = 1_000_000
_MAX_DEPTH_RASTER_TESTS = 50_000_000
_CAMERA_NEAR_MM = 1e-6


def compute_multi_asset_face_ranges(
    assets: list[dict[str, Any]],
) -> tuple[int, int, list[dict[str, Any]]]:
    """Compute contiguous global vertex and face offsets across multi-asset scans (§S2C-406)."""
    vertex_offset = 0
    global_face_offset = 0
    ranges = []
    for order, item in enumerate(assets):
        v_count = len(item["vertices"])
        f_count = len(item["faces"])
        ranges.append(
            {
                "asset_id": item["asset_id"],
                "sha256": item.get("sha256", ""),
                "order": order,
                "face_start": global_face_offset,
                "face_end_exclusive": global_face_offset + f_count,
                "face_count": f_count,
                "vertex_start": vertex_offset,
                "vertex_end_exclusive": vertex_offset + v_count,
                "vertex_count": v_count,
            }
        )
        global_face_offset += f_count
        vertex_offset += v_count
    return vertex_offset, global_face_offset, ranges


def resolve_global_face_to_source(
    global_face_idx: int, ranges: list[dict[str, Any]]
) -> tuple[str, int]:
    """Invert global face index back to (source_asset_id, local_face_idx) (§S2C-406)."""
    for r in ranges:
        if r["face_start"] <= global_face_idx < r["face_end_exclusive"]:
            return r["asset_id"], global_face_idx - r["face_start"]
    raise KeyError(f"Face index {global_face_idx} not covered by any asset range")


def evaluate_pose_confirmation_gate(pose: object | None) -> tuple[str, bool]:
    """Fail-closed gate checking explicit hash-bound user confirmation of photo pose (§S2C-409)."""
    if not isinstance(pose, dict):
        return "PREVIEW_ONLY", False
    if pose.get("user_confirmed") is not True:
        return "PROJECTION_REVIEW_REQUIRED", False
    return "PROJECTION_CONFIRMED", True


def _valid_projection_inputs(
    vertices: object,
    faces: object,
    pose: object,
    image_width: int,
    image_height: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    # Validate size before np.asarray: Python lists, iterables and object
    # arrays can otherwise trigger huge allocations merely to be rejected
    # after conversion. Normal shape/type validation still happens below.
    for payload, limit, error in (
        (vertices, _MAX_VERTICES, "PHOTO_PROJECTION_VERTEX_LIMIT_EXCEEDED"),
        (faces, _MAX_FACES, "INVALID_PHOTO_PROJECTION_FACES"),
    ):
        if not isinstance(payload, Sized):
            continue
        try:
            raw_count = len(payload)
        except TypeError:
            continue
        if raw_count > limit:
            raise ValueError(error)
    try:
        points = np.asarray(vertices, dtype=np.float64)
        triangles = np.asarray(faces)
    except (TypeError, ValueError):
        raise ValueError("INVALID_PHOTO_PROJECTION_MESH") from None

    if points.ndim != 2 or points.shape[1] != 3 or not len(points):
        raise ValueError("INVALID_PHOTO_PROJECTION_VERTICES")
    if len(points) > _MAX_VERTICES:
        raise ValueError("PHOTO_PROJECTION_VERTEX_LIMIT_EXCEEDED")
    if not np.isfinite(points).all():
        raise ValueError("INVALID_PHOTO_PROJECTION_VERTICES")
    if (
        triangles.ndim != 2
        or triangles.shape[1] != 3
        or not len(triangles)
        or not np.issubdtype(triangles.dtype, np.integer)
        or len(triangles) > _MAX_FACES
        or triangles.min() < 0
        or triangles.max() >= len(points)
    ):
        raise ValueError("INVALID_PHOTO_PROJECTION_FACES")
    if (
        isinstance(image_width, bool)
        or isinstance(image_height, bool)
        or not isinstance(image_width, int)
        or not isinstance(image_height, int)
        or not 1 <= image_width <= _MAX_IMAGE_DIMENSION
        or not 1 <= image_height <= _MAX_IMAGE_DIMENSION
    ):
        raise ValueError("INVALID_PHOTO_PROJECTION_IMAGE_SIZE")
    if not isinstance(pose, dict):
        raise ValueError("INVALID_PHOTO_CAMERA_POSE")
    try:
        projection = np.asarray(pose.get("projection_matrix"), dtype=np.float64)
        rotation = np.asarray(pose.get("rotation_world_to_camera"), dtype=np.float64)
        translation = np.asarray(
            pose.get("translation_world_to_camera_mm"), dtype=np.float64
        )
        confidence = pose.get("confidence")
    except (TypeError, ValueError):
        raise ValueError("INVALID_PHOTO_CAMERA_POSE") from None
    if (
        projection.shape != (3, 4)
        or rotation.shape != (3, 3)
        or translation.shape != (3,)
        or not np.isfinite(projection).all()
        or not np.isfinite(rotation).all()
        or not np.isfinite(translation).all()
        or not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5, rtol=0)
        or not np.isclose(np.linalg.det(rotation), 1.0, atol=1e-5, rtol=0)
        or isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(float(confidence))
        or not 0.0 <= float(confidence) <= 1.0
    ):
        raise ValueError("INVALID_PHOTO_CAMERA_POSE")
    return (
        points,
        triangles.astype(np.int64, copy=False),
        projection,
        rotation,
        translation,
    )


def _project_face_centroids(
    vertices: np.ndarray,
    faces: np.ndarray,
    projection: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    count = len(faces)
    uv = np.full((count, 2), np.nan, dtype=np.float64)
    depth = np.full(count, np.nan, dtype=np.float64)
    valid = np.zeros(count, dtype=bool)
    for start in range(0, count, _FACE_CHUNK_SIZE):
        end = min(count, start + _FACE_CHUNK_SIZE)
        centers = vertices[faces[start:end]].mean(axis=1)
        camera = (rotation @ centers.T).T + translation
        projected = (projection @ np.column_stack((centers, np.ones(len(centers)))).T).T
        denominator = projected[:, 2]
        good = (
            np.isfinite(camera).all(axis=1)
            & np.isfinite(projected).all(axis=1)
            & (camera[:, 2] > _CAMERA_NEAR_MM)
            & (np.abs(denominator) > 1e-12)
        )
        rows = np.flatnonzero(good)
        if len(rows):
            uv[start + rows] = projected[rows, :2] / denominator[rows, None]
            depth[start + rows] = camera[rows, 2]
            valid[start + rows] = np.isfinite(uv[start + rows]).all(axis=1)
    return uv, depth, valid


def _inside_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    x, y = points[:, 0], points[:, 1]
    inside = np.zeros(len(points), dtype=bool)
    previous = polygon[-1]
    for current in polygon:
        x1, y1 = current
        x2, y2 = previous
        crosses = (y1 > y) != (y2 > y)
        intersection = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1
        inside ^= crosses & (x < intersection)
        previous = current
    return inside


def _segments_intersect_2d(
    p1: np.ndarray, p2: np.ndarray, p3: np.ndarray, p4: np.ndarray
) -> bool:
    """Closed segment intersection, including endpoint touch and collinearity."""
    a, b, c, d = [np.asarray(p, dtype=np.float64) for p in (p1, p2, p3, p4)]
    scale = max(1.0, float(np.max(np.abs(np.vstack((a, b, c, d))))))
    tol = 1e-12 * scale * scale

    def cross(u: np.ndarray, v: np.ndarray, w: np.ndarray) -> float:
        x, y = v - u, w - u
        return float(x[0] * y[1] - x[1] * y[0])

    def on_segment(u: np.ndarray, v: np.ndarray, w: np.ndarray) -> bool:
        return bool(
            min(u[0], v[0]) - 1e-12 <= w[0] <= max(u[0], v[0]) + 1e-12
            and min(u[1], v[1]) - 1e-12 <= w[1] <= max(u[1], v[1]) + 1e-12
        )

    o1, o2 = cross(a, b, c), cross(a, b, d)
    o3, o4 = cross(c, d, a), cross(c, d, b)
    if (o1 * o2 < -tol * tol) and (o3 * o4 < -tol * tol):
        return True
    if abs(o1) <= tol and on_segment(a, b, c):
        return True
    if abs(o2) <= tol and on_segment(a, b, d):
        return True
    if abs(o3) <= tol and on_segment(c, d, a):
        return True
    if abs(o4) <= tol and on_segment(c, d, b):
        return True
    return False


def _polygon_is_convex(polygon: np.ndarray) -> bool:
    """Only a convex ROI guarantees that three inside vertices cover a full face.

    A concave ROI can contain all three triangle vertices while excluding the
    interior of that triangle. We must not certify that as fully observed.
    """
    points = np.asarray(polygon, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
        return False
    previous = np.roll(points, 1, axis=0)
    following = np.roll(points, -1, axis=0)
    first = points - previous
    second = following - points
    cross = first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0]
    return bool(
        np.isfinite(cross).all()
        and np.any(np.abs(cross) > 1e-12)
        and (np.all(cross >= -1e-12) or np.all(cross <= 1e-12))
    )


def _point_in_triangle_2d(pt: np.ndarray, tri: np.ndarray) -> bool:
    p0, p1, p2 = tri[0], tri[1], tri[2]
    v0 = p2 - p0
    v1 = p1 - p0
    v2 = pt - p0
    dot00 = float(np.dot(v0, v0))
    dot01 = float(np.dot(v0, v1))
    dot02 = float(np.dot(v0, v2))
    dot11 = float(np.dot(v1, v1))
    dot12 = float(np.dot(v1, v2))
    denom = dot00 * dot11 - dot01 * dot01
    if abs(denom) < 1e-15:
        return False
    inv = 1.0 / denom
    u = (dot11 * dot02 - dot01 * dot12) * inv
    v = (dot00 * dot12 - dot01 * dot02) * inv
    return (u >= -1e-9) and (v >= -1e-9) and (u + v <= 1.0 + 1e-9)


def triangle_polygon_overlap_2d(triangle_pts: np.ndarray, polygon: np.ndarray) -> bool:
    """Check if 2D triangle overlaps with a polygon via vertex inclusion or edge crossing (§S2C-414)."""
    t_pts = np.asarray(triangle_pts, dtype=np.float64)
    poly = np.asarray(polygon, dtype=np.float64)
    if len(t_pts) != 3 or len(poly) < 3:
        return False

    # 1. Any triangle vertex inside polygon
    if np.any(_inside_polygon(t_pts, poly)):
        return True

    # 2. Any polygon vertex inside triangle
    for pt in poly:
        if _point_in_triangle_2d(pt, t_pts):
            return True

    # 3. Any triangle edge intersects any polygon edge
    t_edges = [(t_pts[0], t_pts[1]), (t_pts[1], t_pts[2]), (t_pts[2], t_pts[0])]
    n_poly = len(poly)
    for i in range(n_poly):
        p_edge = (poly[i], poly[(i + 1) % n_poly])
        for t_edge in t_edges:
            if _segments_intersect_2d(t_edge[0], t_edge[1], p_edge[0], p_edge[1]):
                return True

    return False


def _neighbor_grid(
    grid: np.ndarray, *, operation: Literal["minimum", "sum"]
) -> np.ndarray:
    height, width = grid.shape
    if operation == "minimum":
        result = np.full_like(grid, np.inf)
        reducer: np.ufunc = np.minimum
    else:
        result = np.zeros_like(grid)
        reducer = np.add
    for dy in (-1, 0, 1):
        target_y = slice(max(0, -dy), min(height, height - dy))
        source_y = slice(max(0, dy), min(height, height + dy))
        for dx in (-1, 0, 1):
            target_x = slice(max(0, -dx), min(width, width - dx))
            source_x = slice(max(0, dx), min(width, width + dx))
            reducer(
                result[target_y, target_x],
                grid[source_y, source_x],
                out=result[target_y, target_x],
            )
    return result


def _compute_rle(indices: np.ndarray) -> tuple[list[list[int]], int]:
    """Bound the JSON mask, preserving the *full* run count for fail-closed use.

    Even with a 10k visible_face_indices list cap, a checkerboard mask can
    contain a million singleton RLE runs. Never serialize an unbounded list.
    The caller must refuse the projection if total_runs exceeds this limit.
    """
    if len(indices) == 0:
        return [], 0
    sorted_idx = np.sort(indices)
    diffs = np.diff(sorted_idx)
    break_points = np.flatnonzero(diffs > 1)
    total_runs = len(break_points) + 1
    limited = min(total_runs, _MAX_OUTPUT_RLE_RUNS_PER_REGION)
    starts = np.concatenate(([0], break_points[: limited - 1] + 1))
    ends = np.concatenate((break_points[: limited - 1], [len(sorted_idx) - 1]))
    # If truncated, the last retained run ends at the *next* breakpoint,
    # never at the end of the full mask; the entire proposal will be refused.
    if limited < total_runs:
        ends[-1] = break_points[limited - 1]
    lengths = sorted_idx[ends] - sorted_idx[starts] + 1
    runs = np.stack((sorted_idx[starts], lengths), axis=1).tolist()
    return runs, total_runs


def _project_vertices(
    points: np.ndarray,
    projection: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> np.ndarray:
    """Project vertices with bounded temporary arrays and conservative clipping.

    One scan can contain millions of vertices even with comparatively few
    triangles. Previously this function allocated full-scene camera,
    homogeneous and projection arrays before ROI/near-plane checks.
    """
    count = len(points)
    uv = np.full((count, 2), np.nan, dtype=np.float64)
    for start in range(0, count, _FACE_CHUNK_SIZE):
        stop = min(start + _FACE_CHUNK_SIZE, count)
        chunk = points[start:stop]
        camera = (rotation @ chunk.T).T + translation
        homogeneous = np.column_stack((chunk, np.ones(len(chunk))))
        projected = (projection @ homogeneous.T).T
        denominator = projected[:, 2]
        good = (
            np.isfinite(camera).all(axis=1)
            & np.isfinite(projected).all(axis=1)
            & (camera[:, 2] > _CAMERA_NEAR_MM)
            & (np.abs(denominator) > 1e-12)
        )
        rows = np.flatnonzero(good)
        if len(rows):
            uv[start + rows] = projected[rows, :2] / denominator[rows, None]
    return uv


def _clip_camera_triangles(
    camera_triangles: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Clip camera-space triangles against the bounded positive near plane."""
    triangles = np.asarray(camera_triangles, dtype=np.float64)
    if triangles.ndim != 3 or triangles.shape[1:] != (3, 3):
        raise ValueError("INVALID_PHOTO_CAMERA_TRIANGLES")
    if not np.isfinite(triangles).all():
        raise ValueError("INVALID_PHOTO_CAMERA_TRIANGLES")

    count = len(triangles)
    rows = np.arange(count)
    inside = triangles[:, :, 2] > _CAMERA_NEAR_MM
    inside_count = inside.sum(axis=1)
    polygons = np.full((count, 4, 3), np.nan, dtype=np.float64)
    all_inside = inside_count == 3
    polygons[all_inside, :3] = triangles[all_inside]

    one_inside = np.flatnonzero(inside_count == 1)
    if len(one_inside):
        vertex = inside[one_inside].argmax(axis=1)
        center = triangles[one_inside, vertex]
        following = triangles[one_inside, (vertex + 1) % 3]
        previous = triangles[one_inside, (vertex + 2) % 3]
        t_next = (_CAMERA_NEAR_MM - center[:, 2]) / (following[:, 2] - center[:, 2])
        t_previous = (_CAMERA_NEAR_MM - center[:, 2]) / (previous[:, 2] - center[:, 2])
        polygons[one_inside, 0] = center
        polygons[one_inside, 1] = center + t_next[:, None] * (following - center)
        polygons[one_inside, 2] = center + t_previous[:, None] * (previous - center)
        polygons[one_inside, 1:3, 2] = _CAMERA_NEAR_MM

    two_inside = np.flatnonzero(inside_count == 2)
    if len(two_inside):
        outside_vertex = (~inside[two_inside]).argmax(axis=1)
        outside = triangles[two_inside, outside_vertex]
        following = triangles[two_inside, (outside_vertex + 1) % 3]
        previous = triangles[two_inside, (outside_vertex + 2) % 3]
        t_following = (_CAMERA_NEAR_MM - outside[:, 2]) / (
            following[:, 2] - outside[:, 2]
        )
        t_previous = (_CAMERA_NEAR_MM - outside[:, 2]) / (
            previous[:, 2] - outside[:, 2]
        )
        polygons[two_inside, 0] = outside + t_following[:, None] * (following - outside)
        polygons[two_inside, 1] = following
        polygons[two_inside, 2] = previous
        polygons[two_inside, 3] = outside + t_previous[:, None] * (previous - outside)
        polygons[two_inside[:, None], [0, 3], 2] = _CAMERA_NEAR_MM
    return polygons, np.where(
        inside_count == 1, 3, np.where(inside_count == 2, 4, np.where(all_inside, 3, 0))
    )


def _clip_triangle_to_near_plane(camera_triangle: np.ndarray) -> np.ndarray:
    triangle = np.asarray(camera_triangle, dtype=np.float64)
    if triangle.shape != (3, 3):
        raise ValueError("INVALID_PHOTO_CAMERA_TRIANGLES")
    polygons, counts = _clip_camera_triangles(triangle[None, :, :])
    return polygons[0, : counts[0]].copy()


def _project_camera_polygons(
    polygons: np.ndarray,
    counts: np.ndarray,
    projection: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
) -> np.ndarray:
    camera = np.asarray(polygons, dtype=np.float64)
    valid = np.arange(camera.shape[1])[None, :] < np.asarray(counts)[:, None]
    world = (camera.reshape(-1, 3) - translation) @ rotation
    homogeneous = np.column_stack((world, np.ones(len(world))))
    projected = (projection @ homogeneous.T).T.reshape(len(camera), camera.shape[1], 3)
    denominator = projected[:, :, 2]
    good = valid & np.isfinite(projected).all(axis=2) & (np.abs(denominator) > 1e-12)
    uv = np.full(camera.shape[:2] + (2,), np.nan, dtype=np.float64)
    rows, cols = np.nonzero(good)
    uv[rows, cols] = projected[rows, cols, :2] / denominator[rows, cols, None]
    if np.any(valid & ~good):
        raise ValueError("INVALID_PHOTO_CAMERA_PROJECTION")
    return uv


def _clip_polygon_to_image(
    uv: np.ndarray, depth: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Clip a projected polygon to image bounds with perspective-correct depth."""
    polygon = [
        (point.copy(), 1.0 / float(z)) for point, z in zip(uv, depth, strict=True)
    ]
    for axis, boundary, keep_greater in (
        (0, 0.0, True),
        (0, 1.0, False),
        (1, 0.0, True),
        (1, 1.0, False),
    ):
        if not polygon:
            break
        clipped = []
        previous_uv, previous_inv_z = polygon[-1]
        previous_inside = (
            previous_uv[axis] >= boundary
            if keep_greater
            else previous_uv[axis] <= boundary
        )
        for current_uv, current_inv_z in polygon:
            current_inside = (
                current_uv[axis] >= boundary
                if keep_greater
                else current_uv[axis] <= boundary
            )
            if current_inside != previous_inside:
                fraction = (boundary - previous_uv[axis]) / (
                    current_uv[axis] - previous_uv[axis]
                )
                intersection = previous_uv + fraction * (current_uv - previous_uv)
                intersection[axis] = boundary
                inv_z = previous_inv_z + fraction * (current_inv_z - previous_inv_z)
                if inv_z > 0 and math.isfinite(inv_z):
                    clipped.append((intersection, inv_z))
            if current_inside:
                clipped.append((current_uv, current_inv_z))
            previous_uv, previous_inv_z = current_uv, current_inv_z
            previous_inside = current_inside
        polygon = clipped
    if len(polygon) < 3:
        return np.empty((0, 2), dtype=np.float64), np.empty(0, dtype=np.float64)
    return (
        np.asarray([item[0] for item in polygon], dtype=np.float64),
        1.0 / np.asarray([item[1] for item in polygon], dtype=np.float64),
    )


def _rasterize_triangle_samples(
    triangle_uv: np.ndarray,
    triangle_depth: np.ndarray,
    image_width: int,
    image_height: int,
    sample_step: int,
) -> tuple[np.ndarray, np.ndarray, int]:
    uv = np.asarray(triangle_uv, dtype=np.float64)
    depth = np.asarray(triangle_depth, dtype=np.float64)
    empty = np.empty(0, dtype=np.int64)
    if (
        uv.shape != (3, 2)
        or depth.shape != (3,)
        or not np.isfinite(uv).all()
        or not np.isfinite(depth).all()
        or np.any(depth <= 0)
    ):
        return empty, np.empty(0, dtype=np.float64), 0
    if (
        uv[:, 0].max() < 0
        or uv[:, 0].min() > 1
        or uv[:, 1].max() < 0
        or uv[:, 1].min() > 1
    ):
        return empty, np.empty(0, dtype=np.float64), 0

    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    min_x, max_x = np.clip([uv[:, 0].min(), uv[:, 0].max()], 0.0, 1.0)
    min_y, max_y = np.clip([uv[:, 1].min(), uv[:, 1].max()], 0.0, 1.0)
    col0 = max(0, int(math.ceil(min_x * image_width / sample_step - 0.5)))
    col1 = min(grid_width - 1, int(math.floor(max_x * image_width / sample_step - 0.5)))
    row0 = max(0, int(math.ceil(min_y * image_height / sample_step - 0.5)))
    row1 = min(
        grid_height - 1, int(math.floor(max_y * image_height / sample_step - 0.5))
    )
    if col0 > col1 or row0 > row1:
        return empty, np.empty(0, dtype=np.float64), 0

    rows, cols = np.mgrid[row0 : row1 + 1, col0 : col1 + 1]
    checks = rows.size
    px = np.minimum((cols + 0.5) * sample_step, image_width - 0.5) / image_width
    py = np.minimum((rows + 0.5) * sample_step, image_height - 0.5) / image_height
    a, b, c = uv
    denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(denominator) <= 1e-15:
        return empty, np.empty(0, dtype=np.float64), checks
    w0 = ((b[1] - c[1]) * (px - c[0]) + (c[0] - b[0]) * (py - c[1])) / denominator
    w1 = ((c[1] - a[1]) * (px - c[0]) + (a[0] - c[0]) * (py - c[1])) / denominator
    w2 = 1.0 - w0 - w1
    covered = (w0 >= -1e-12) & (w1 >= -1e-12) & (w2 >= -1e-12)
    inverse_depth = w0 / depth[0] + w1 / depth[1] + w2 / depth[2]
    covered &= np.isfinite(inverse_depth) & (inverse_depth > 0)
    cells = (rows[covered] * grid_width + cols[covered]).astype(np.int64, copy=False)
    return cells, 1.0 / inverse_depth[covered], checks


def _build_triangle_depth_buffer(
    points: np.ndarray,
    triangles: np.ndarray,
    projection: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
    image_width: int,
    image_height: int,
) -> tuple[np.ndarray | None, int, int]:
    sample_step = max(
        1,
        math.ceil(
            math.sqrt(
                image_width * image_height / _MAX_VISIBILITY_GRID_CELLS,
            )
        ),
    )
    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    depth_buffer = np.full(grid_width * grid_height, np.inf, dtype=np.float64)
    raster_tests = 0

    for start in range(0, len(triangles), _FACE_CHUNK_SIZE):
        face_chunk = triangles[start : start + _FACE_CHUNK_SIZE]
        # Repeated source faces add no depth evidence; discard them per bounded chunk.
        unique_rows = np.unique(np.sort(face_chunk, axis=1), axis=0, return_index=True)[
            1
        ]
        world_triangles = points[face_chunk[unique_rows]]
        camera_triangles = world_triangles @ rotation.T + translation
        if not np.isfinite(camera_triangles).all():
            raise ValueError("INVALID_PHOTO_CAMERA_COORDINATES")
        camera_polygons, counts = _clip_camera_triangles(camera_triangles)
        polygon_uv = _project_camera_polygons(
            camera_polygons,
            counts,
            projection,
            rotation,
            translation,
        )
        checks = clip_rasterize_polygons_to_image_rust(
            polygon_uv,
            camera_polygons[:, :, 2],
            counts,
            image_width,
            image_height,
            sample_step,
            depth_buffer,
            _MAX_DEPTH_RASTER_TESTS - raster_tests,
        )
        if checks is not None:
            raster_tests += checks
            if raster_tests > _MAX_DEPTH_RASTER_TESTS:
                return None, sample_step, raster_tests
            continue
        batch_uv = []
        batch_depths = []
        face_indices = np.flatnonzero(counts >= 3)
        clipped_batch = clip_polygons_to_image_rust(
            polygon_uv[face_indices],
            camera_polygons[face_indices, :, 2],
            counts[face_indices],
        )
        if clipped_batch is None:
            for face_index in face_indices:
                polygon_count = int(counts[face_index])
                clipped_uv, clipped_depth = _clip_polygon_to_image(
                    polygon_uv[face_index, :polygon_count],
                    camera_polygons[face_index, :polygon_count, 2],
                )
                for fan_index in range(1, len(clipped_uv) - 1):
                    batch_uv.append(clipped_uv[[0, fan_index, fan_index + 1]])
                    batch_depths.append(clipped_depth[[0, fan_index, fan_index + 1]])
        else:
            clipped_uvs, clipped_depths, clipped_counts = clipped_batch
            for face_offset in range(len(face_indices)):
                polygon_count = int(clipped_counts[face_offset])
                for fan_index in range(1, polygon_count - 1):
                    batch_uv.append(
                        clipped_uvs[face_offset, [0, fan_index, fan_index + 1]]
                    )
                    batch_depths.append(
                        clipped_depths[face_offset, [0, fan_index, fan_index + 1]]
                    )
        if not batch_uv:
            continue
        uv_batch = np.asarray(batch_uv, dtype=np.float64)
        depth_batch = np.asarray(batch_depths, dtype=np.float64)
        checks = rasterize_triangles_depth_into_rust(
            uv_batch,
            depth_batch,
            image_width,
            image_height,
            sample_step,
            depth_buffer,
            _MAX_DEPTH_RASTER_TESTS - raster_tests,
        )
        if checks is None:
            for triangle_uv, triangle_depth in zip(uv_batch, depth_batch, strict=True):
                checks = rasterize_triangle_depth_into_rust(
                    triangle_uv,
                    triangle_depth,
                    image_width,
                    image_height,
                    sample_step,
                    depth_buffer,
                )
                if checks is None:
                    cells, depths, checks = _rasterize_triangle_samples(
                        triangle_uv,
                        triangle_depth,
                        image_width,
                        image_height,
                        sample_step,
                    )
                    if len(cells):
                        np.minimum.at(depth_buffer, cells, depths)
                raster_tests += checks
                if raster_tests > _MAX_DEPTH_RASTER_TESTS:
                    return None, sample_step, raster_tests
        else:
            raster_tests += checks
            if raster_tests > _MAX_DEPTH_RASTER_TESTS:
                return None, sample_step, raster_tests
    return depth_buffer, sample_step, raster_tests


def _find_depth_ties(
    candidate_indices: np.ndarray,
    visible: np.ndarray,
    depth: np.ndarray,
    triangles: np.ndarray,
    face_uv: np.ndarray,
    tolerance: float | np.ndarray,
    vis_cells: np.ndarray | None = None,
    points: np.ndarray | None = None,
) -> np.ndarray:
    vis_idx = candidate_indices[visible]
    if len(vis_idx) <= 1:
        return np.zeros(len(vis_idx), dtype=bool)

    # 1. Exact duplicate faces by vertex index (vectorized O(N log N) via numpy unique)
    sorted_faces = np.sort(triangles[vis_idx], axis=1)
    tied_mask = None

    # Two *different* faces at practically the same depth in the same
    # coarse image tile are also ambiguous. The older implementation only
    # marked identical vertex triplets and could certify overlapping
    # coplanar surfaces as unequivocally visible. This is conservative:
    # equal-depth but disjoint faces in one tile may remain UNKNOWN.
    if vis_cells is not None:
        cells = np.asarray(vis_cells)
        tolerances = np.asarray(tolerance, dtype=np.float64)
        if cells.shape != (len(vis_idx),):
            raise ValueError("INVALID_PHOTO_VISIBILITY_CELLS")
        if tolerances.ndim == 0:
            tolerances = np.full(len(vis_idx), float(tolerances))
        if (
            tolerances.shape != (len(vis_idx),)
            or not np.isfinite(tolerances).all()
            or np.any(tolerances < 0)
        ):
            raise ValueError("INVALID_PHOTO_VISIBILITY_TOLERANCE")
        depths = np.asarray(depth, dtype=np.float64)[vis_idx]
        if not np.isfinite(depths).all():
            raise ValueError("INVALID_PHOTO_VISIBILITY_DEPTH")
        tied_mask = classify_photo_depth_ties_rust(
            sorted_faces, cells, depths, tolerances
        )
    if tied_mask is None:
        _, inv, counts = np.unique(
            sorted_faces, axis=0, return_inverse=True, return_counts=True
        )
        tied_mask = counts[inv] > 1
        if vis_cells is not None:
            order = np.lexsort((depths, cells))
            cell_ordered = cells[order]
            depth_ordered = depths[order]
            tol_ordered = tolerances[order]
            conflicts = (cell_ordered[:-1] == cell_ordered[1:]) & (
                np.abs(np.diff(depth_ordered))
                <= np.maximum(tol_ordered[:-1], tol_ordered[1:])
            )
            tied_mask[order[:-1][conflicts]] = True
            tied_mask[order[1:][conflicts]] = True

    # 2. Duplicate faces by quantized 3D coordinates (if different vertex indices but identical geometry)
    if points is not None and not np.all(tied_mask):
        untied_locs = np.flatnonzero(~tied_mask)
        untied_faces = vis_idx[untied_locs]
        # Quantize in a common *relative* frame: absolute world positions
        # can be large, and their 1e4 scaling could overflow int64.
        raw_xyz = points[triangles[untied_faces]]
        origin = raw_xyz[0, 0].copy()
        scaled = (raw_xyz - origin) * 1e4
        if not np.isfinite(scaled).all() or np.any(np.abs(scaled) >= 2**62):
            # Unverifiable topology must never silently classify faces safe.
            return np.ones(len(vis_idx), dtype=bool)
        quantized_tri_pts = np.rint(scaled).astype(np.int64)
        # Sort *complete vertex triplets* across all faces vectorially.
        # Python loop over 2M faces was prohibitively expensive.
        order = np.lexsort(
            (
                quantized_tri_pts[:, :, 2],
                quantized_tri_pts[:, :, 1],
                quantized_tri_pts[:, :, 0],
            ),
            axis=1,
        )
        sorted_tri_pts = np.take_along_axis(
            quantized_tri_pts,
            order[:, :, None],
            axis=1,
        )
        flat_keys = sorted_tri_pts.reshape(len(untied_faces), 9)
        native_duplicates = duplicate_photo_face_keys_rust(flat_keys)
        if native_duplicates is not None:
            tied_mask[untied_locs[native_duplicates]] = True
        else:
            face_order = np.lexsort(flat_keys.T[::-1])
            ordered_keys = flat_keys[face_order]
            duplicates = np.all(ordered_keys[:-1] == ordered_keys[1:], axis=1)
            tied_mask[untied_locs[face_order[:-1][duplicates]]] = True
            tied_mask[untied_locs[face_order[1:][duplicates]]] = True

    return tied_mask


def _annotation_polygon(annotation: object) -> tuple[str, np.ndarray]:
    from .photo_annotations import validate_photo_annotation

    if not isinstance(annotation, dict):
        raise ValueError("INVALID_PHOTO_PROJECTION_ANNOTATION")
    polygon = annotation.get("polygon")
    if (
        isinstance(polygon, (list, tuple))
        and polygon
        and all(
            isinstance(point, dict) and set(point) == {"x", "y"} for point in polygon
        )
    ):
        polygon = [[point["x"], point["y"]] for point in polygon]
    normalized = validate_photo_annotation(
        annotation.get("region_type"),
        polygon,
        annotation.get("note", ""),
    )
    return normalized["region_type"], np.asarray(
        [[point["x"], point["y"]] for point in normalized["polygon"]],
        dtype=np.float64,
    )


def propose_photo_region_projection(
    vertices: object,
    faces: object,
    annotations: object,
    pose: dict[str, Any],
    *,
    image_width: int,
    image_height: int,
) -> dict[str, Any]:
    """Return review-only face IDs visible inside annotated photo regions.

    A bounded triangle depth buffer deliberately errs toward uncertainty. It
    never edits vertices, faces, annotations, scan assets, or candidate history.
    """
    points, triangles, projection, rotation, translation = _valid_projection_inputs(
        vertices,
        faces,
        pose,
        image_width,
        image_height,
    )
    if (
        not isinstance(annotations, (list, tuple))
        or len(annotations) > _MAX_ANNOTATIONS
    ):
        raise ValueError("INVALID_PHOTO_PROJECTION_ANNOTATIONS")
    if (
        pose.get("status") not in ("READY_FOR_REVIEW", "READY")
        or float(pose.get("confidence", 0.0)) < _MIN_CONFIDENCE
        or pose.get("status") == "NEEDS_POSE_REVIEW"
        or pose.get("user_confirmed") is not True
    ):
        return {
            "status": "NEEDS_POSE_REVIEW",
            "regions": [],
            "geometry_changed": False,
            "needs_user_confirmation": True,
            "unknown_regions": len(annotations),
        }

    normalized_annotations = [
        (annotation, *_annotation_polygon(annotation)) for annotation in annotations
    ]
    # Each polygon edge is examined against face centroids and three face
    # vertices. With 2M faces x 64 ROIs x 128 vertices, this otherwise
    # becomes billions of vectorized comparisons and potentially minutes of
    # blocking server CPU time even when per-region overlap limits succeed.
    estimated_edge_checks = (
        len(triangles)
        * 4
        * sum(len(polygon) for _, _, polygon in normalized_annotations)
    )
    if estimated_edge_checks > _MAX_ROI_POLYGON_EDGE_CHECKS:
        return {
            "status": "PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED",
            "question": "Promítnutí všech polygonů na tento počet stěn je příliš náročné. Zjednodušte oblasti nebo sken.",
            "regions": [],
            "unknown_regions": len(annotations),
            "geometry_changed": False,
            "candidate_created": False,
            "needs_user_confirmation": True,
            "estimated_polygon_edge_checks": estimated_edge_checks,
            "polygon_edge_check_limit": _MAX_ROI_POLYGON_EDGE_CHECKS,
        }
    vertex_uv = _project_vertices(points, projection, rotation, translation)
    fully_in_image = np.zeros(len(triangles), dtype=bool)
    projected_face_degenerate = np.zeros(len(triangles), dtype=bool)
    near_plane_crossing = np.zeros(len(triangles), dtype=bool)
    for face_start in range(0, len(triangles), _FACE_CHUNK_SIZE):
        face_end = min(face_start + _FACE_CHUNK_SIZE, len(triangles))
        triangle_uv = vertex_uv[triangles[face_start:face_end]]
        vertex_valid = np.isfinite(triangle_uv).all(axis=2)
        # Zero-area projected triangles have no observable face interior.
        # Repeated vertex indices, collinear scans and edge-on triangles must
        # not be certified wholly visible merely because the centroid is
        # inside a photo annotation. The scale is in normalized image units.
        side_a = triangle_uv[:, 1, :] - triangle_uv[:, 0, :]
        side_b = triangle_uv[:, 2, :] - triangle_uv[:, 0, :]
        twice_area = side_a[:, 0] * side_b[:, 1] - side_a[:, 1] * side_b[:, 0]
        is_degenerate = (
            vertex_valid.all(axis=1)
            & np.isfinite(twice_area)
            & (np.abs(twice_area) <= 1e-14)
        )
        projected_face_degenerate[face_start:face_end] = is_degenerate
        fully_in_image[face_start:face_end] = ~is_degenerate & np.all(
            vertex_valid
            & (triangle_uv[:, :, 0] >= 0.0)
            & (triangle_uv[:, :, 0] <= 1.0)
            & (triangle_uv[:, :, 1] >= 0.0)
            & (triangle_uv[:, :, 1] <= 1.0),
            axis=1,
        )
        near_plane_crossing[face_start:face_end] = vertex_valid.any(
            axis=1
        ) & ~vertex_valid.all(axis=1)
    face_uv, depth, projectable = _project_face_centroids(
        points,
        triangles,
        projection,
        rotation,
        translation,
    )
    in_image = (
        projectable
        & (face_uv[:, 0] >= 0.0)
        & (face_uv[:, 0] <= 1.0)
        & (face_uv[:, 1] >= 0.0)
        & (face_uv[:, 1] <= 1.0)
    )
    z_min, sample_step, raster_tests = _build_triangle_depth_buffer(
        points,
        triangles,
        projection,
        rotation,
        translation,
        image_width,
        image_height,
    )
    if z_min is None:
        return {
            "status": "PHOTO_VISIBILITY_RASTER_BUDGET_EXCEEDED",
            "regions": [],
            "unknown_regions": len(annotations),
            "geometry_changed": False,
            "candidate_created": False,
            "needs_user_confirmation": True,
            "raster_tests": raster_tests,
            "raster_test_limit": _MAX_DEPTH_RASTER_TESTS,
        }
    total_raster_tests = raster_tests
    grid_width = (image_width + sample_step - 1) // sample_step
    cell = np.full(len(triangles), -1, dtype=np.int64)
    if np.any(in_image):
        pixel_x = np.minimum(
            (face_uv[in_image, 0] * image_width).astype(np.int64), image_width - 1
        )
        pixel_y = np.minimum(
            (face_uv[in_image, 1] * image_height).astype(np.int64), image_height - 1
        )
        cell[in_image] = (pixel_y // sample_step) * grid_width + pixel_x // sample_step

    regions = []
    # Process ROI masks and triangle bounding boxes in bounded face chunks:
    # 2M faces previously allocated a full (2M, 3, 2) float64 projection
    # plus two (2M, 2) AABBs (~160 MiB of avoidable temporaries).
    for annotation, region_type, polygon in normalized_annotations:
        centroid_inside = in_image & _inside_polygon(face_uv, polygon)
        inside = np.zeros(len(triangles), dtype=bool)
        fully_in_roi = np.zeros(len(triangles), dtype=bool)
        roi_is_convex = _polygon_is_convex(polygon)
        poly_min = np.min(polygon, axis=0)
        poly_max = np.max(polygon, axis=0)
        candidate_chunks = []
        candidate_count = 0
        for start in range(0, len(triangles), _FACE_CHUNK_SIZE):
            stop = min(start + _FACE_CHUNK_SIZE, len(triangles))
            tri_uv = vertex_uv[triangles[start:stop]]
            vertex_count = sum(
                _inside_polygon(tri_uv[:, corner, :], polygon).astype(np.uint8)
                for corner in range(3)
            )
            if roi_is_convex:
                fully_in_roi[start:stop] = vertex_count == 3
            local_inside = in_image[start:stop] & (
                centroid_inside[start:stop] | (vertex_count >= 2)
            )
            inside[start:stop] = local_inside
            local_boxes = (
                projectable[start:stop]
                & ~local_inside
                & np.all(np.min(tri_uv, axis=1) <= poly_max, axis=1)
                & np.all(np.max(tri_uv, axis=1) >= poly_min, axis=1)
            )
            matches = np.flatnonzero(local_boxes)
            candidate_count += len(matches)
            if matches.size:
                candidate_chunks.append(matches + start)
            if candidate_count > 100_000 or candidate_count * len(polygon) > 250_000:
                return {
                    "status": "PHOTO_ROI_INTERSECTION_BUDGET_EXCEEDED",
                    "regions": [],
                    "geometry_changed": False,
                    "needs_user_confirmation": False,
                    "unknown_regions": len(annotations),
                }
        candidate_overlap_indices = (
            np.concatenate(candidate_chunks)
            if candidate_chunks
            else np.empty(0, dtype=np.int64)
        )
        # An O(vertices*triangles) adversarial ROI must fail closed, not make
        # unbounded Python edge-crossing calls on a desktop server thread.
        if (
            len(candidate_overlap_indices) > 100_000
            or len(candidate_overlap_indices) * len(polygon) > 250_000
        ):
            return {
                "status": "PHOTO_ROI_INTERSECTION_BUDGET_EXCEEDED",
                "regions": [],
                "geometry_changed": False,
                "needs_user_confirmation": False,
                "unknown_regions": len(annotations),
            }
        crossing_uncertain = []
        for face_index in candidate_overlap_indices:
            if triangle_polygon_overlap_2d(vertex_uv[triangles[face_index]], polygon):
                if in_image[face_index]:
                    inside[face_index] = True
                else:
                    # A face crossing the ROI with its centroid outside the
                    # image has no trustworthy depth-tile assignment.
                    # Surface overlap is known; visibility remains UNKNOWN.
                    crossing_uncertain.append(int(face_index))
        near_plane_roi_uncertain = []
        near_indices = np.flatnonzero(near_plane_crossing)
        if len(near_indices) * len(polygon) > 250_000:
            return {
                "status": "PHOTO_ROI_INTERSECTION_BUDGET_EXCEEDED",
                "regions": [],
                "geometry_changed": False,
                "needs_user_confirmation": False,
                "unknown_regions": len(annotations),
            }
        for face_index in near_indices:
            face = triangles[face_index]
            camera_triangle = (rotation @ points[face].T).T + translation
            clipped = _clip_triangle_to_near_plane(camera_triangle)
            if len(clipped) < 3:
                continue
            camera_polygon = np.full((1, 4, 3), np.nan, dtype=np.float64)
            camera_polygon[0, : len(clipped)] = clipped
            projected_polygon = _project_camera_polygons(
                camera_polygon,
                np.asarray([len(clipped)]),
                projection,
                rotation,
                translation,
            )[0, : len(clipped)]
            clipped_uv, _ = _clip_polygon_to_image(projected_polygon, clipped[:, 2])
            if any(
                triangle_polygon_overlap_2d(clipped_uv[[0, i, i + 1]], polygon)
                for i in range(1, len(clipped_uv) - 1)
            ):
                inside[face_index] = True
                near_plane_roi_uncertain.append(int(face_index))
        candidate_indices = np.flatnonzero(inside)
        visible = np.zeros(len(candidate_indices), dtype=bool)
        hidden = np.zeros(len(candidate_indices), dtype=bool)
        region_raster_tests = 0
        batched = False
        if triangle_visibility_batch_rust_available():
            valid_local = np.flatnonzero(~near_plane_crossing[candidate_indices])
            batch_visible = np.zeros(len(candidate_indices), dtype=bool)
            batch_hidden = np.zeros(len(candidate_indices), dtype=bool)
            batch_checks = 0
            batch_failed = False
            for start in range(0, len(valid_local), _FACE_CHUNK_SIZE):
                local_indices = valid_local[start : start + _FACE_CHUNK_SIZE]
                face_indices = candidate_indices[local_indices]
                face_vertices = triangles[face_indices]
                triangle_uv = vertex_uv[face_vertices]
                camera_triangles = (
                    rotation @ points[face_vertices].transpose(0, 2, 1)
                ).transpose(0, 2, 1) + translation
                result = classify_triangle_visibility_batch_rust(
                    triangle_uv,
                    camera_triangles[:, :, 2],
                    image_width,
                    image_height,
                    sample_step,
                    z_min,
                    _MAX_DEPTH_RASTER_TESTS - total_raster_tests - batch_checks,
                )
                if result is None:
                    batch_failed = True
                    break
                checks, local_visible, local_hidden = result
                batch_checks += checks
                batch_visible[local_indices] = local_visible
                batch_hidden[local_indices] = local_hidden
                if total_raster_tests + batch_checks > _MAX_DEPTH_RASTER_TESTS:
                    return {
                        "status": "PHOTO_VISIBILITY_RASTER_BUDGET_EXCEEDED",
                        "regions": [],
                        "unknown_regions": len(annotations),
                        "geometry_changed": False,
                        "candidate_created": False,
                        "needs_user_confirmation": True,
                        "raster_tests": total_raster_tests + batch_checks,
                        "raster_test_limit": _MAX_DEPTH_RASTER_TESTS,
                    }
            if not batch_failed:
                region_raster_tests = batch_checks
                total_raster_tests += batch_checks
                visible = batch_visible
                hidden = batch_hidden
                batched = True
        if not batched:
            for local_index, face_index in enumerate(candidate_indices):
                if near_plane_crossing[face_index]:
                    continue
                face = triangles[face_index]
                camera_triangle = (rotation @ points[face].T).T + translation
                samples = rasterize_triangle_samples_rust(
                    vertex_uv[face],
                    camera_triangle[:, 2],
                    image_width,
                    image_height,
                    sample_step,
                )
                if samples is None:
                    cells, face_depths, checks = _rasterize_triangle_samples(
                        vertex_uv[face],
                        camera_triangle[:, 2],
                        image_width,
                        image_height,
                        sample_step,
                    )
                else:
                    cells, face_depths, checks = samples
                region_raster_tests += checks
                total_raster_tests += checks
                if total_raster_tests > _MAX_DEPTH_RASTER_TESTS:
                    return {
                        "status": "PHOTO_VISIBILITY_RASTER_BUDGET_EXCEEDED",
                        "regions": [],
                        "unknown_regions": len(annotations),
                        "geometry_changed": False,
                        "candidate_created": False,
                        "needs_user_confirmation": True,
                        "raster_tests": total_raster_tests,
                        "raster_test_limit": _MAX_DEPTH_RASTER_TESTS,
                    }
                if not len(cells):
                    continue
                nearest = z_min[cells]
                tolerance = np.maximum(1e-4, face_depths * 1e-4)
                sample_visible = np.isfinite(nearest) & (
                    np.abs(face_depths - nearest) <= tolerance
                )
                sample_hidden = np.isfinite(nearest) & (
                    face_depths > nearest + tolerance
                )
                visible[local_index] = bool(np.all(sample_visible))
                hidden[local_index] = bool(np.all(sample_hidden))

        vis_indices = candidate_indices[visible]
        vis_tol = np.maximum(1e-4, depth[vis_indices] * 1e-4)
        vis_cells = cell[vis_indices]
        tied_submask = _find_depth_ties(
            candidate_indices,
            visible,
            depth,
            triangles,
            face_uv,
            vis_tol,
            vis_cells=vis_cells,
            points=points,
        )
        # Whole-face labels require all original vertices inside the convex ROI
        # and image; raster samples alone cannot certify clipped boundaries.
        verified_footprint = fully_in_image & fully_in_roi
        full_visible = verified_footprint[vis_indices]
        safe_indices = vis_indices[~tied_submask & full_visible]
        uncertain_hidden = candidate_indices[
            ~(visible | hidden) | (hidden & ~verified_footprint[candidate_indices])
        ]
        uncertain_indices = np.unique(
            np.concatenate(
                (
                    vis_indices[tied_submask | ~full_visible],
                    uncertain_hidden,
                    np.asarray(crossing_uncertain, dtype=np.int64),
                    np.asarray(near_plane_roi_uncertain, dtype=np.int64),
                )
            )
        )
        hidden_indices = candidate_indices[
            hidden & verified_footprint[candidate_indices]
        ]
        boundary_uncertain_count = int(
            np.count_nonzero(~full_visible & ~projected_face_degenerate[vis_indices])
            + np.count_nonzero(
                hidden[~verified_footprint[candidate_indices]]
                & ~projected_face_degenerate[
                    candidate_indices[~verified_footprint[candidate_indices]]
                ]
            )
            + np.count_nonzero(~projected_face_degenerate[crossing_uncertain])
        )

        rle, rle_total_runs = _compute_rle(safe_indices)
        if rle_total_runs > _MAX_OUTPUT_RLE_RUNS_PER_REGION:
            return {
                "status": "PHOTO_MASK_RLE_LIMIT_EXCEEDED",
                "regions": [],
                "unknown_regions": len(annotations),
                "geometry_changed": False,
                "candidate_created": False,
                "needs_user_confirmation": True,
                "reason": "The face mask requires too many RLE runs for a bounded review response.",
            }
        mask_digest = hashlib.sha256(
            np.asarray(safe_indices, dtype=np.int64).tobytes()
        ).hexdigest()
        regions.append(
            {
                "annotation_id": annotation.get("annotation_id"),
                "region_type": region_type,
                "visible_face_indices": safe_indices[
                    :_MAX_OUTPUT_FACES_PER_REGION
                ].tolist(),
                "visible_face_count": int(len(safe_indices)),
                "visible_indices_truncated": len(safe_indices)
                > _MAX_OUTPUT_FACES_PER_REGION,
                "mask_rle": rle,
                "mask_sha256": mask_digest,
                "total_mesh_faces": len(triangles),
                "ambiguous_face_indices": uncertain_indices[
                    :_MAX_OUTPUT_FACES_PER_REGION
                ].tolist(),
                "ambiguous_face_count": int(len(uncertain_indices)),
                "occluded_face_indices": hidden_indices[
                    :_MAX_OUTPUT_FACES_PER_REGION
                ].tolist(),
                "occluded_face_count": int(len(hidden_indices)),
                "unprojectable_face_count": int(np.count_nonzero(~projectable)),
                "outside_image_face_count": int(
                    np.count_nonzero(projectable & ~in_image)
                ),
                "roi_crossing_faces_with_outside_centroid_uncertain": len(
                    crossing_uncertain
                ),
                "near_plane_clipped_face_uncertain": len(near_plane_roi_uncertain),
                "partial_roi_or_image_face_uncertain": boundary_uncertain_count,
                "degenerate_projected_face_uncertain": int(
                    np.count_nonzero(projected_face_degenerate[uncertain_indices])
                ),
                "roi_is_convex": roi_is_convex,
                "confidence": float(pose["confidence"]),
                "visibility_method": "BOUNDED_TRIANGLE_DEPTH_BUFFER",
                "visibility_is_approximate": True,
                "visibility_sample_step_pixels": sample_step,
                "visibility_raster_tests": region_raster_tests,
                "depth_sample_uncertain_face_count": int(
                    np.count_nonzero(~(visible | hidden))
                ),
                "coverage_status": "WHOLE_FACE_CONVEX_ROI_WITH_BOUNDED_TRIANGLE_DEPTH_SAMPLES",
                "unobserved_polygon_area_is_unknown": True,
            }
        )
    return {
        "status": "READY_FOR_REVIEW",
        "regions": regions,
        "confidence": float(pose["confidence"]),
        "unknown_regions": len(regions),
        "unprojectable_face_count": int(np.count_nonzero(~projectable)),
        "outside_image_face_count": int(np.count_nonzero(projectable & ~in_image)),
        "degenerate_projected_face_count": int(
            np.count_nonzero(projected_face_degenerate)
        ),
        "visibility_method": "BOUNDED_TRIANGLE_DEPTH_BUFFER",
        "visibility_is_approximate": True,
        "visibility_sample_step_pixels": sample_step,
        "visibility_raster_tests": total_raster_tests,
        "geometry_changed": False,
        "needs_user_confirmation": True,
        "limitations": [
            "Projekce vychází z odhadnuté kamery bez korekce zkreslení objektivu.",
            "Viditelnost je přibližná: porovnává hloubku ve středech vzorkované mřížky; podpixelové a hraniční případy zůstávají nejisté.",
            "Návrh označuje jen pozorované plochy; zakryté a nepromítnutelné plochy zůstávají neznámé.",
            "Geometrie se nezměnila; před navazující úpravou musí uživatel návrh potvrdit.",
        ],
    }


def propose_project_photo_regions(
    store: Store,
    project_id: str,
    photo_id: str,
    *,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
    confirmed_pose_workflow_id: str | None = None,
) -> dict[str, Any]:
    """Project saved photo regions onto verified project meshes without mutation."""
    import io
    import trimesh

    from .photo_annotations import list_photo_annotations
    from .photo_pose import _validated_rigid_transform
    from .photo_pose_review import confirmed_photo_pose
    from .store import Conflict

    if (
        isinstance(expected_revision, bool)
        or not isinstance(expected_revision, int)
        or expected_revision < 0
    ):
        raise ValueError("INVALID_PROJECT_REVISION")
    with store.connect() as connection:
        store.check(connection, project_id, expected_revision)
        photo = connection.execute(
            "SELECT id,relative_path,sha256,width,height FROM reference_photos "
            "WHERE id=? AND project_id=?",
            (photo_id, project_id),
        ).fetchone()
    if photo is None:
        raise KeyError("REFERENCE_PHOTO_NOT_FOUND")

    if not confirmed_pose_workflow_id:
        return {
            "status": "NEEDS_POSE_CONFIRMATION",
            "question": "Nejprve schvalte odhad polohy kamery.",
            "project_id": project_id,
            "photo_id": photo_id,
            "geometry_changed": False,
            "candidate_created": False,
        }
    pose = confirmed_photo_pose(
        store,
        project_id,
        photo_id,
        expected_revision=expected_revision,
        asset_id=asset_id,
        registration_workflow_id=registration_workflow_id,
        confirmed_pose_workflow_id=confirmed_pose_workflow_id,
    )
    if (
        pose.get("status") != "READY_FOR_REVIEW"
        or isinstance(pose.get("confidence"), bool)
        or not isinstance(pose.get("confidence"), (int, float))
        or not math.isfinite(float(pose["confidence"]))
        or float(pose["confidence"]) < _MIN_CONFIDENCE
    ):
        return {
            "status": pose.get("status", "NEEDS_POSE_REVIEW"),
            "question": pose.get("question")
            or "Zkontrolujte polohu kamery a označené body.",
            "project_id": project_id,
            "photo_id": photo_id,
            "geometry_changed": False,
            "candidate_created": False,
        }
    if (
        pose.get("project_id") != project_id
        or pose.get("photo_id") != photo_id
        or pose.get("project_revision") != expected_revision
        or pose.get("photo_sha256") != photo["sha256"]
    ):
        raise Conflict("PHOTO_PROJECTION_BINDING_CHANGED")

    source_docs = pose.get("source_assets")
    if (
        not isinstance(source_docs, list)
        or not source_docs
        or len(source_docs) > _MAX_ANNOTATIONS
    ):
        return {
            "status": "NEEDS_ASSET_BINDING",
            "question": "Přiřaďte kameru k ověřeným scanům.",
            "project_id": project_id,
            "photo_id": photo_id,
            "geometry_changed": False,
            "candidate_created": False,
        }
    annotations = list_photo_annotations(store, project_id, photo_id)
    annotated_asset_ids = {
        item.get("geometry_link", {}).get("asset_id")
        for item in annotations
        if item.get("scan_correspondences")
    }
    source_asset_ids = [item.get("asset_id") for item in source_docs]
    if (
        any(not isinstance(item, str) or not item for item in source_asset_ids)
        or len(set(source_asset_ids)) != len(source_asset_ids)
        or not set(source_asset_ids).issubset(annotated_asset_ids)
    ):
        raise Conflict("PHOTO_PROJECTION_ASSET_BINDING_INVALID")

    vertices_by_asset = []
    faces_by_asset = []
    verified_sources = []
    source_face_ranges: list[dict[str, str | int]] = []
    vertex_offset = 0
    global_face_offset = 0
    total_faces = 0
    asset_bindings = {}
    with store.connect() as connection:
        store.check(connection, project_id, expected_revision)
        for source in source_docs:
            current_asset_id = source["asset_id"]
            asset = connection.execute(
                "SELECT a.id,a.kind,a.relative_path,a.sha256,c.scale,c.reference_id,c.created_at,c.evidence_json "
                "FROM assets a JOIN calibrations c ON c.asset_id=a.id AND c.project_id=a.project_id "
                "WHERE a.id=? AND a.project_id=?",
                (current_asset_id, project_id),
            ).fetchone()
            binding = source.get("calibration_binding")
            if (
                asset is None
                or not isinstance(binding, dict)
                or asset["sha256"] != source.get("sha256")
                or binding.get("calibration_reference") != asset["reference_id"]
                or binding.get("calibration_created_at") != asset["created_at"]
                or isinstance(binding.get("scale_mm_per_source_unit"), bool)
                or not isinstance(binding.get("scale_mm_per_source_unit"), (int, float))
                or not math.isclose(
                    float(binding["scale_mm_per_source_unit"]),
                    float(asset["scale"]),
                    rel_tol=1e-12,
                    abs_tol=1e-12,
                )
            ):
                raise Conflict("PHOTO_PROJECTION_SCAN_BINDING_CHANGED")
            if asset["kind"] not in {"stl", "obj", "ply"}:
                return {
                    "status": "TRIANGLE_MESH_REQUIRED",
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "asset_id": current_asset_id,
                    "geometry_changed": False,
                    "candidate_created": False,
                }
            raw = store.read_checked(
                project_id, asset["relative_path"], asset["sha256"]
            )
            try:
                mesh = trimesh.load(
                    io.BytesIO(raw),
                    file_type=asset["kind"],
                    force="mesh",
                    process=False,
                )
            except Exception as exc:
                return {
                    "status": "MESH_READ_FAILED",
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "asset_id": current_asset_id,
                    "reason": type(exc).__name__,
                    "geometry_changed": False,
                    "candidate_created": False,
                }
            if (
                not isinstance(mesh, trimesh.Trimesh)
                or len(mesh.faces) == 0
                or len(mesh.faces) > _MAX_FACES
            ):
                return {
                    "status": "TRIANGLE_MESH_REQUIRED",
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "asset_id": current_asset_id,
                    "geometry_changed": False,
                    "candidate_created": False,
                }
            scale = float(asset["scale"])
            source_vertices = np.asarray(mesh.vertices, dtype=np.float64) * scale
            transform = source.get("transform_to_world_4x4")
            if transform is not None:
                matrix = _validated_rigid_transform(transform)
                if matrix is None:
                    raise Conflict("PHOTO_PROJECTION_TRANSFORM_INVALID")
                homogeneous = np.column_stack(
                    (source_vertices, np.ones(len(source_vertices)))
                )
                source_vertices = (matrix @ homogeneous.T).T[:, :3]
            source_faces = np.asarray(mesh.faces, dtype=np.int64)
            total_faces += len(source_faces)
            if total_faces > _MAX_FACES:
                return {
                    "status": "TOO_COMPLEX",
                    "project_id": project_id,
                    "photo_id": photo_id,
                    "source_face_count": total_faces,
                    "geometry_changed": False,
                    "candidate_created": False,
                }
            vertices_by_asset.append(source_vertices)
            faces_by_asset.append(source_faces + vertex_offset)
            source_face_ranges.append(
                {
                    "asset_id": current_asset_id,
                    "sha256": asset["sha256"],
                    "order": len(source_face_ranges),
                    "face_start": global_face_offset,
                    "face_end_exclusive": global_face_offset + len(source_faces),
                    "face_count": len(source_faces),
                    "vertex_start": vertex_offset,
                    "vertex_end_exclusive": vertex_offset + len(source_vertices),
                    "vertex_count": len(source_vertices),
                }
            )
            global_face_offset += len(source_faces)
            vertex_offset += len(source_vertices)
            verified_sources.append(
                {
                    "asset_id": current_asset_id,
                    "sha256": asset["sha256"],
                    "scale_mm_per_source_unit": scale,
                    "transform_to_world_4x4": transform,
                }
            )
            asset_bindings[current_asset_id] = asset

    selected_annotations = [
        item
        for item in annotations
        if item.get("geometry_link", {}).get("asset_id") in asset_bindings
    ]
    result = propose_photo_region_projection(
        np.concatenate(vertices_by_asset, axis=0),
        np.concatenate(faces_by_asset, axis=0),
        selected_annotations,
        pose,
        image_width=int(photo["width"]),
        image_height=int(photo["height"]),
    )
    with store.connect() as connection:
        store.check(connection, project_id, expected_revision)
        current_photo = connection.execute(
            "SELECT sha256 FROM reference_photos WHERE id=? AND project_id=?",
            (photo_id, project_id),
        ).fetchone()
        if current_photo is None or current_photo["sha256"] != photo["sha256"]:
            raise Conflict("PHOTO_PROJECTION_BINDING_CHANGED")
        for source in verified_sources:
            current_asset = connection.execute(
                "SELECT sha256 FROM assets WHERE id=? AND project_id=?",
                (source["asset_id"], project_id),
            ).fetchone()
            if current_asset is None or current_asset["sha256"] != source["sha256"]:
                raise Conflict("PHOTO_PROJECTION_SCAN_BINDING_CHANGED")
    store.verify_checked(project_id, photo["relative_path"], photo["sha256"])
    for source in verified_sources:
        asset = asset_bindings[source["asset_id"]]
        store.verify_checked(project_id, asset["relative_path"], source["sha256"])
    # Integrity checks can run after the previous revision read. Never return
    # a trusted projection if a concurrent writer updates the project while
    # the checked photo/mesh files are being verified.
    with store.connect() as connection:
        store.check(connection, project_id, expected_revision)
    return {
        **result,
        "project_id": project_id,
        "project_revision": expected_revision,
        "photo_id": photo_id,
        "photo_sha256": photo["sha256"],
        "coordinate_frame": pose.get("coordinate_frame"),
        "registration_workflow_id": registration_workflow_id,
        "registration_confidence_estimate": pose.get(
            "registration_confidence_estimate"
        ),
        "source_assets": verified_sources,
        "source_face_ranges": source_face_ranges,
        "pose_confidence": float(pose["confidence"]),
        "geometry_changed": False,
        "candidate_created": False,
        "requires_user_confirmation": True,
    }
