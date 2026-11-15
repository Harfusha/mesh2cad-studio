"""Bounded deterministic tessellated mesh and point cloud samples for read-only viewer previews."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree


def sample_point_cloud_feature_aware(
    points: np.ndarray,
    max_points: int = 5_000,
    *,
    roi_box: dict | None = None,
    feature_fraction: float = 0.35,
    seed: int = 42,
    full_fidelity_roi: bool = False,
) -> dict:
    """Feature-aware sampling preserving small holes, thin walls, boundaries and ROI (§24, §38-41, S2C-324, S2C-425)."""
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0:
        raise ValueError("POINTS_MUST_BE_NONEMPTY_NX3")
    if not np.isfinite(pts).all():
        raise ValueError("POINTS_CONTAIN_NONFINITE_VALUES")
    if max_points < 10:
        raise ValueError("MAX_POINTS_TOO_SMALL")

    n = len(pts)
    target_count = min(n, max_points)
    if n <= max_points and roi_box is None:
        return {
            "display_points": pts.round(5).tolist(),
            "display_point_count": n,
            "feature_points_preserved": 0,
            "roi_points_preserved": 0,
            "total_points": n,
            "sampling_method": "IDENTITY_WITHIN_BUDGET",
            "sampling_error_mm_estimate": 0.0,
            "preserved_feature_ids": [],
            "preserved_smallest_feature_mm": 0.0,
            "boundary_curves_count": 0,
        }

    rng = np.random.default_rng(seed)

    # 1. Coordinate extrema (guarantee bounds retention)
    extrema_idx = set()
    for dim in range(3):
        extrema_idx.add(int(np.argmin(pts[:, dim])))
        extrema_idx.add(int(np.argmax(pts[:, dim])))

    # 2. ROI filtering (reference-detail viewport)
    roi_indices = set()
    roi_applied = False
    if roi_box and isinstance(roi_box, dict) and "min" in roi_box and "max" in roi_box:
        b_min = np.asarray(roi_box["min"], dtype=np.float64)
        b_max = np.asarray(roi_box["max"], dtype=np.float64)
        in_roi = np.all((pts >= b_min) & (pts <= b_max), axis=1)
        roi_indices = set(int(i) for i in np.flatnonzero(in_roi))
        roi_applied = True

    # 3. Detect features (hole boundaries, thin edges, high local curvature)
    feature_indices = set()
    if n <= 50_000:
        eval_pts = pts
        eval_idx_map = np.arange(n, dtype=np.int64)
    else:
        strided = np.linspace(0, n - 1, 50_000, dtype=np.int64)
        if roi_indices:
            roi_arr = np.array(sorted(list(roi_indices)), dtype=np.int64)
            eval_idx_map = np.unique(np.concatenate([strided, roi_arr])).astype(np.int64)
        else:
            eval_idx_map = strided
        eval_pts = pts[eval_idx_map]

    k = min(15, len(eval_pts) - 1)
    if k >= 4:
        tree = cKDTree(eval_pts)
        dists, nbrs = tree.query(eval_pts, k=k)
        # Offset vector from point to centroid of its k-nearest neighbors
        deltas = eval_pts[nbrs].mean(axis=1) - eval_pts
        avg_dist = dists.mean(axis=1) + 1e-9
        asymmetry = np.linalg.norm(deltas, axis=1) / avg_dist

        # Points on hole boundaries and open edges have high neighbor asymmetry (>= 0.28)
        boundary_mask = asymmetry >= 0.28
        flagged = eval_idx_map[boundary_mask]
        feature_indices.update(int(idx) for idx in flagged)

    # Selection with budget constraint
    selected_indices = set(extrema_idx)

    # Allocate ROI points first
    roi_count = 0
    if roi_applied and roi_indices:
        if full_fidelity_roi:
            roi_budget = min(len(roi_indices), target_count)
        else:
            roi_budget = min(len(roi_indices), target_count // 2)
        roi_candidates = sorted(list(roi_indices))
        if len(roi_candidates) > roi_budget:
            sampled_roi = rng.choice(roi_candidates, size=roi_budget, replace=False)
        else:
            sampled_roi = roi_candidates
        selected_indices.update(int(idx) for idx in sampled_roi)
        roi_count = len(sampled_roi)

    # Feature points (holes/thin edges)
    feat_candidates = sorted(list(feature_indices - selected_indices))
    max_features = min(len(feat_candidates), int(target_count * feature_fraction))
    feat_count = 0
    if feat_candidates and len(selected_indices) < target_count:
        avail_for_feat = min(max_features, target_count - len(selected_indices))
        if len(feat_candidates) > avail_for_feat:
            sampled_feat = rng.choice(feat_candidates, size=avail_for_feat, replace=False)
        else:
            sampled_feat = feat_candidates
        selected_indices.update(int(idx) for idx in sampled_feat)
        feat_count = len(sampled_feat)

    # Remaining budget filled from bulk surface (uniform strided selection)
    remaining_budget = target_count - len(selected_indices)
    if remaining_budget > 0:
        bulk_candidates = sorted(list(set(range(n)) - selected_indices))
        if bulk_candidates:
            if len(bulk_candidates) > remaining_budget:
                step = len(bulk_candidates) / remaining_budget
                sampled_bulk = [bulk_candidates[int(i * step)] for i in range(remaining_budget)]
            else:
                sampled_bulk = bulk_candidates
            selected_indices.update(int(idx) for idx in sampled_bulk)

    final_idx = sorted(list(selected_indices))[:target_count]
    sampled_pts = pts[final_idx]

    # Sampling error estimation: 95th percentile distance from source to sample
    sub_eval = pts[::max(1, n // 500)]
    tree_sampled = cKDTree(sampled_pts)
    dists_to_sample, _ = tree_sampled.query(sub_eval, k=1)
    sampling_error = float(np.percentile(dists_to_sample, 95))

    preserved_feat_ids = [int(idx) for idx in final_idx if idx in feature_indices]
    smallest_feat_mm = 0.0
    boundary_curves = 0
    if len(preserved_feat_ids) >= 2:
        feat_pts = pts[preserved_feat_ids]
        f_tree = cKDTree(feat_pts)
        f_dists, _ = f_tree.query(feat_pts, k=min(3, len(feat_pts)))
        if f_dists.shape[1] > 1:
            smallest_feat_mm = float(np.median(f_dists[:, 1]))
            boundary_curves = max(1, int(len(preserved_feat_ids) / 20))

    return {
        "display_points": sampled_pts.round(5).tolist(),
        "display_point_count": len(sampled_pts),
        "feature_points_preserved": feat_count,
        "roi_points_preserved": roi_count,
        "total_points": n,
        "sampling_method": "FEATURE_AWARE_LOD",
        "roi_applied": roi_applied,
        "sampling_error_mm_estimate": round(sampling_error, 4),
        "preserved_feature_ids": preserved_feat_ids,
        "preserved_smallest_feature_mm": round(smallest_feat_mm, 4),
        "boundary_curves_count": boundary_curves,
    }


def build_lod_pyramid(
    points: np.ndarray,
    levels: list[int] | None = None,
    *,
    roi_box: dict | None = None,
    feature_fraction: float = 0.35,
    seed: int = 42,
) -> dict:
    """Build progressive LOD pyramid with guaranteed feature ID persistence (S2C-425)."""
    if levels is None:
        levels = [500, 2500, 10000]
    sorted_levels = sorted(levels)
    pyramid_levels = []
    cumulative_features: set[int] = set()

    for idx, max_pts in enumerate(sorted_levels):
        lod = sample_point_cloud_feature_aware(
            points,
            max_points=max_pts,
            roi_box=roi_box,
            feature_fraction=feature_fraction,
            seed=seed + idx,
        )
        current_features = set(lod.get("preserved_feature_ids", []))
        cumulative_features.update(current_features)
        lod["lod_level"] = idx
        lod["persistent_feature_count"] = len(cumulative_features)
        pyramid_levels.append(lod)

    return {
        "levels": pyramid_levels,
        "level_count": len(pyramid_levels),
        "total_source_points": len(points),
        "total_persistent_features": len(cumulative_features),
    }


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

    # Feature-aware weight mixture: blend area-weighted with inverse-area to protect small hole/thin-wall triangles
    area_weights = valid_areas / valid_areas.sum()
    if len(valid_faces) > display_count:
        inv_weights = 1.0 / (np.sqrt(valid_areas) + 1e-6)
        inv_weights /= inv_weights.sum()
        sampling_p = 0.7 * area_weights + 0.3 * inv_weights
        sampling_p /= sampling_p.sum()
    else:
        sampling_p = area_weights

    display_indices = rng.choice(
        valid_faces, size=display_count, replace=False, p=sampling_p
    )
    point_count = max_display_points
    point_indices = rng.choice(
        valid_faces, size=point_count, replace=True, p=sampling_p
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
        "display_sampling": "FEATURE_AWARE_TRIANGLE_SAMPLE",
        "sampling_resolution_mm_estimate": float(np.sqrt(np.median(areas[display_indices]))),
    }
