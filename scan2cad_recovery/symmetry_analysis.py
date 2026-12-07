"""Bilateral Symmetry Analysis & Mirror Defect Healing for 3D Scans.

Enables automated detection of mirror symmetry planes, quantification of symmetry errors,
and reconstruction of missing/damaged geometry by reflecting intact contralateral features.
"""

from __future__ import annotations

from typing import Any
import numpy as np
from scipy.spatial import cKDTree  # type: ignore[import-untyped]


class SymmetryError(ValueError):
    """Raised when symmetry analysis inputs are invalid."""

    pass


def reflect_points_across_plane(
    points: np.ndarray,
    plane_point: np.ndarray,
    plane_normal: np.ndarray,
) -> np.ndarray:
    """Reflects a 3D point cloud across an arbitrary plane defined by (point, normal)."""
    pts = np.asarray(points, dtype=np.float64)
    p0 = np.asarray(plane_point, dtype=np.float64)
    n = np.asarray(plane_normal, dtype=np.float64)

    norm_n = np.linalg.norm(n)
    if norm_n < 1e-8:
        raise SymmetryError("Plane normal cannot have zero length")
    n = n / norm_n

    # Distance of points to plane along normal: d = (p - p0) . n
    dists = (pts - p0) @ n
    # Reflection: p_ref = p - 2 * d * n
    reflected = pts - 2.0 * dists[:, np.newaxis] * n[np.newaxis, :]
    return reflected


def detect_bilateral_symmetry(
    points: np.ndarray,
    max_eval_points: int = 1500,
) -> dict[str, Any]:
    """Detects the primary bilateral mirror symmetry plane of a 3D point cloud or mesh."""
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) < 8:
        raise SymmetryError("At least 8 points required for symmetry plane detection")

    centroid = pts.mean(axis=0)
    centered = pts - centroid
    extents = pts.max(axis=0) - pts.min(axis=0)
    max_extent = float(np.max(extents)) + 1e-8

    # Subsample for fast candidate evaluation if point cloud is large
    if len(pts) > max_eval_points:
        rng = np.random.default_rng(42)
        eval_idx = rng.choice(len(pts), size=max_eval_points, replace=False)
        eval_pts = pts[eval_idx]
    else:
        eval_pts = pts

    tree = cKDTree(eval_pts)

    # 1. Candidate plane normals from principal inertia axes (PCA eigenvectors)
    cov = (centered.T @ centered) / len(pts)
    _, eig_vecs = np.linalg.eigh(cov)

    candidates = [
        eig_vecs[:, 0],
        eig_vecs[:, 1],
        eig_vecs[:, 2],
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ]

    best_normal: np.ndarray | None = None
    best_mean_err = float("inf")
    best_rms_err = float("inf")
    best_max_err = float("inf")

    for cand_norm in candidates:
        norm_len = np.linalg.norm(cand_norm)
        if norm_len < 1e-6:
            continue
        n = cand_norm / norm_len

        # Reflect evaluation points across plane (centroid, n)
        refl = reflect_points_across_plane(eval_pts, centroid, n)
        distances, _ = tree.query(refl, k=1)

        mean_err = float(np.mean(distances))
        if mean_err < best_mean_err:
            best_mean_err = mean_err
            best_rms_err = float(np.sqrt(np.mean(distances**2)))
            best_max_err = float(np.max(distances))
            best_normal = n

    assert best_normal is not None

    # Normalize normal direction so its largest component is positive
    max_comp_idx = int(np.argmax(np.abs(best_normal)))
    if best_normal[max_comp_idx] < 0:
        best_normal = -best_normal

    # Quality score: normalized metric between 0.0 and 1.0 based on relative error
    relative_err = best_mean_err / max_extent
    quality_score = float(np.clip(1.0 / (1.0 + 8.0 * relative_err), 0.0, 1.0))
    is_symmetric = quality_score >= 0.70

    return {
        "is_symmetric": is_symmetric,
        "plane_point": centroid.tolist(),
        "plane_normal": best_normal.tolist(),
        "quality_score": quality_score,
        "symmetry_quality_score": quality_score,
        "mean_symmetry_error_mm": best_mean_err,
        "rms_symmetry_error_mm": best_rms_err,
        "max_symmetry_error_mm": best_max_err,
    }


def mirror_and_heal_defects(
    points: np.ndarray,
    plane_point: np.ndarray,
    plane_normal: np.ndarray,
    merge_tolerance_mm: float | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Heals one-sided defects or missing regions by mirroring contralateral intact points."""
    pts = np.asarray(points, dtype=np.float64)
    p0 = np.asarray(plane_point, dtype=np.float64)
    n = np.asarray(plane_normal, dtype=np.float64)

    extents = pts.max(axis=0) - pts.min(axis=0)
    max_extent = float(np.max(extents)) if len(extents) > 0 else 1.0
    if merge_tolerance_mm is None:
        effective_merge_tol = min(0.3, max(1e-4, 0.01 * max_extent))
    else:
        effective_merge_tol = merge_tolerance_mm

    reflected = reflect_points_across_plane(pts, p0, n)

    # Find points in reflected set that are genuinely missing in the original set
    orig_tree = cKDTree(pts)
    dists, _ = orig_tree.query(reflected, k=1)

    missing_mask = dists > effective_merge_tol
    recovered_points = reflected[missing_mask]

    if len(recovered_points) > 0:
        healed_pts = np.vstack([pts, recovered_points])
    else:
        healed_pts = pts

    return healed_pts, {
        "original_point_count": len(pts),
        "healed_point_count": len(healed_pts),
        "recovered_points_count": len(recovered_points),
        "mirrored_points_added": len(recovered_points),
        "defect_healed": len(recovered_points) > 0,
    }
