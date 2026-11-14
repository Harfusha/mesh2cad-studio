"""Bounded deterministic tessellated mesh samples for read-only viewer previews."""
from __future__ import annotations

import numpy as np


def sample_mesh_for_viewer(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    seed: int,
    max_display_faces: int = 10_000,
    max_display_points: int = 5_000,
) -> dict:
    """Return actual source triangles and points; no surface is interpolated or filled."""
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    if (vertices.ndim != 2 or vertices.shape[1] != 3 or not len(vertices)
            or faces.ndim != 2 or faces.shape[1] != 3 or not len(faces)
            or not np.isfinite(vertices).all() or np.any(faces < 0)
            or np.any(faces >= len(vertices))):
        raise ValueError("VIEWER_MESH_INVALID")
    if not 1 <= max_display_faces <= 10_000 or not 1 <= max_display_points <= 5_000:
        raise ValueError("VIEWER_SAMPLE_LIMIT_INVALID")
    triangles = vertices[faces]
    cross = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    areas = np.linalg.norm(cross, axis=1) * 0.5
    if not np.isfinite(areas).all() or float(areas.sum()) <= 0:
        raise ValueError("VIEWER_MESH_DEGENERATE")
    valid_faces = np.flatnonzero(areas > 0)
    if not len(valid_faces):
        raise ValueError("VIEWER_MESH_DEGENERATE")

    rng = np.random.default_rng(seed)
    valid_areas = areas[valid_faces]
    display_count = min(len(valid_faces), max_display_faces)
    display_indices = rng.choice(
        valid_faces, size=display_count, replace=False, p=valid_areas / valid_areas.sum()
    )
    point_count = max_display_points
    point_indices = rng.choice(
        valid_faces, size=point_count, replace=True, p=valid_areas / valid_areas.sum()
    )
    uv = rng.random((point_count, 2))
    root_u = np.sqrt(uv[:, 0])
    sampled_uv = np.column_stack((root_u, uv[:, 1]))
    sampled_triangles = triangles[point_indices]
    display_points = (
        (1.0 - sampled_uv[:, 0, None]) * sampled_triangles[:, 0]
        + (sampled_uv[:, 0] * (1.0 - sampled_uv[:, 1]))[:, None] * sampled_triangles[:, 1]
        + (sampled_uv[:, 0] * sampled_uv[:, 1])[:, None] * sampled_triangles[:, 2]
    )

    render_triangles = triangles[display_indices]
    render_vertices = render_triangles.reshape(-1, 3)
    render_faces = np.arange(len(render_vertices), dtype=np.uint32).reshape(-1, 3)
    return {
        "display_points": display_points.tolist(),
        "display_vertices": render_vertices.tolist(),
        "display_faces": render_faces.tolist(),
        "display_face_count": int(len(faces)),
        "display_sampling": "DETERMINISTIC_AREA_WEIGHTED_TRIANGLE_SAMPLE",
        "sampling_resolution_mm_estimate": float(np.sqrt(np.median(areas[display_indices]))),
    }
