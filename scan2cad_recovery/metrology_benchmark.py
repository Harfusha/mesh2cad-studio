"""Metrology Benchmark Engine for 3D Scans, Cleaning, and CAD Reconstruction.

Provides rigorous, high-precision dimensional deviation analysis (Hausdorff distance,
RMS residual, 95th percentile, Chamfer distance) comparing raw noisy scans,
cleaned scans, and CAD reconstructions against nominal ground-truth models.
"""

from __future__ import annotations

from typing import Any, Callable, cast
import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

_FloatArray = NDArray[np.float64]


class MetrologyError(ValueError):
    """Raised when metrology inspection inputs are invalid."""

    pass


def compute_pointcloud_deviation_metrics(
    evaluated_points: np.ndarray,
    reference_points: np.ndarray,
) -> dict[str, float]:
    """Computes directional Euclidean deviations from evaluated points to reference points."""
    eval_pts = np.asarray(evaluated_points, dtype=np.float64)
    ref_pts = np.asarray(reference_points, dtype=np.float64)

    if len(eval_pts) == 0 or len(ref_pts) == 0:
        raise MetrologyError("Point clouds cannot be empty for deviation analysis")

    tree = cKDTree(ref_pts)
    distances, _ = tree.query(eval_pts, k=1)

    mean_dist = float(np.mean(distances))
    rms_dist = float(np.sqrt(np.mean(distances**2)))
    max_dist = float(np.max(distances))
    p95_dist = float(np.percentile(distances, 95))
    median_dist = float(np.median(distances))
    std_dist = float(np.std(distances))

    return {
        "mean_distance_mm": mean_dist,
        "rms_distance_mm": rms_dist,
        "max_distance_mm": max_dist,  # One-sided Hausdorff distance
        "percentile_95_mm": p95_dist,
        "median_distance_mm": median_dist,
        "std_distance_mm": std_dist,
        "evaluated_point_count": len(eval_pts),
        "reference_point_count": len(ref_pts),
    }


def compute_symmetric_chamfer_distance(
    points_a: np.ndarray,
    points_b: np.ndarray,
) -> float:
    """Computes symmetric Chamfer distance between two point clouds."""
    pts_a = np.asarray(points_a, dtype=np.float64)
    pts_b = np.asarray(points_b, dtype=np.float64)

    if len(pts_a) == 0 or len(pts_b) == 0:
        raise MetrologyError("Point clouds cannot be empty for Chamfer distance")

    tree_b = cKDTree(pts_b)
    dists_a_to_b, _ = tree_b.query(pts_a, k=1)

    tree_a = cKDTree(pts_a)
    dists_b_to_a, _ = tree_a.query(pts_b, k=1)

    return float(0.5 * (np.mean(dists_a_to_b) + np.mean(dists_b_to_a)))


def compute_bidirectional_metrology_analysis(
    evaluated_points: np.ndarray,
    reference_points: np.ndarray,
    tolerance_mm: float = 0.10,
) -> dict[str, Any]:
    """Computes rigorous bidirectional metrology metrics distinguishing excess and missing material.

    Forward (eval -> ref): Evaluates excess material, surface outliers, and sensor noise.
    Reverse (ref -> eval): Evaluates missing geometry, hole defects, voids, and undercuts.
    """
    eval_pts = np.asarray(evaluated_points, dtype=np.float64)
    ref_pts = np.asarray(reference_points, dtype=np.float64)

    if len(eval_pts) == 0 or len(ref_pts) == 0:
        raise MetrologyError("Point clouds cannot be empty for bidirectional metrology")

    tol = float(max(1e-6, tolerance_mm))

    # 1. Forward query: eval -> ref (Excess material / Outliers)
    tree_ref = cKDTree(ref_pts)
    dists_fwd, _ = tree_ref.query(eval_pts, k=1)

    # 2. Reverse query: ref -> eval (Missing material / Holes / Coverage)
    tree_eval = cKDTree(eval_pts)
    dists_rev, _ = tree_eval.query(ref_pts, k=1)

    # Forward metrics (Excess)
    excess_rms = float(np.sqrt(np.mean(dists_fwd**2)))
    excess_max = float(np.max(dists_fwd))
    excess_p95 = float(np.percentile(dists_fwd, 95))
    excess_compliance_pct = float(np.mean(dists_fwd <= tol) * 100.0)

    # Reverse metrics (Missing)
    missing_rms = float(np.sqrt(np.mean(dists_rev**2)))
    missing_max = float(np.max(dists_rev))
    missing_p95 = float(np.percentile(dists_rev, 95))
    missing_coverage_pct = float(np.mean(dists_rev <= tol) * 100.0)

    # Strict bidirectional joint compliance: min of forward compliance and reverse coverage
    strict_compliance_pct = float(min(excess_compliance_pct, missing_coverage_pct))
    symmetric_rms = float(np.sqrt(0.5 * (excess_rms**2 + missing_rms**2)))
    symmetric_hausdorff = float(max(excess_max, missing_max))
    symmetric_chamfer = float(0.5 * (np.mean(dists_fwd) + np.mean(dists_rev)))

    return {
        "tolerance_mm": tol,
        "strict_compliance_pct": strict_compliance_pct,
        "symmetric_rms_mm": symmetric_rms,
        "symmetric_hausdorff_mm": symmetric_hausdorff,
        "symmetric_chamfer_mm": symmetric_chamfer,
        "excess_material": {
            "rms_mm": excess_rms,
            "max_excess_mm": excess_max,
            "percentile_95_mm": excess_p95,
            "compliance_pct": excess_compliance_pct,
        },
        "missing_material": {
            "rms_mm": missing_rms,
            "max_missing_mm": missing_max,
            "percentile_95_mm": missing_p95,
            "coverage_pct": missing_coverage_pct,
        },
    }


def inject_synthetic_scanning_defects(
    ground_truth_points: np.ndarray,
    noise_sigma_mm: float = 0.2,
    outlier_ratio: float = 0.05,
    outlier_distance_mm: float = 25.0,
    seed: int = 42,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Simulates realistic consumer 3D scanner noise and floating sensor dust/outliers."""
    pts = np.asarray(ground_truth_points, dtype=np.float64)
    if len(pts) < 10:
        raise MetrologyError(
            "At least 10 ground truth points required to simulate scan"
        )

    rng = np.random.default_rng(seed)
    n = len(pts)

    # 1. Surface Gaussian noise (scanner sensor imprecision)
    noise = rng.normal(0.0, noise_sigma_mm, pts.shape)
    noisy_surface = pts + noise

    # 2. Optical floating dust / sensor reflections (severe outliers)
    n_outliers = max(1, int(round(n * outlier_ratio)))
    center = pts.mean(axis=0)
    extents = pts.max(axis=0) - pts.min(axis=0)
    outlier_box_min = center - extents * 0.5 - outlier_distance_mm
    outlier_box_max = center + extents * 0.5 + outlier_distance_mm

    outliers = rng.uniform(outlier_box_min, outlier_box_max, (n_outliers, 3))
    raw_scan = np.vstack([noisy_surface, outliers])

    return raw_scan, {
        "original_points": n,
        "outlier_points": n_outliers,
        "noise_sigma_mm": noise_sigma_mm,
        "total_raw_points": len(raw_scan),
    }


def benchmark_cleaning_accuracy(
    raw_points: np.ndarray,
    cleaned_points: np.ndarray,
    ground_truth_points: np.ndarray,
    tolerance_mm: float = 0.10,
) -> dict[str, Any]:
    """Quantifies how much the cleaning stage improved dimensional accuracy toward ground truth."""
    raw = np.asarray(raw_points, dtype=np.float64)
    clean = np.asarray(cleaned_points, dtype=np.float64)
    gt = np.asarray(ground_truth_points, dtype=np.float64)

    raw_metrics = compute_pointcloud_deviation_metrics(raw, gt)
    clean_metrics = compute_pointcloud_deviation_metrics(clean, gt)

    raw_chamfer = compute_symmetric_chamfer_distance(raw, gt)
    clean_chamfer = compute_symmetric_chamfer_distance(clean, gt)

    raw_bidi = compute_bidirectional_metrology_analysis(
        raw, gt, tolerance_mm=tolerance_mm
    )
    clean_bidi = compute_bidirectional_metrology_analysis(
        clean, gt, tolerance_mm=tolerance_mm
    )

    raw_rms = raw_metrics["rms_distance_mm"]
    clean_rms = clean_metrics["rms_distance_mm"]
    rms_reduction_pct = float(
        max(0.0, (raw_rms - clean_rms) / (raw_rms + 1e-9) * 100.0)
    )

    raw_max = raw_metrics["max_distance_mm"]
    clean_max = clean_metrics["max_distance_mm"]
    hausdorff_reduction_pct = float(
        max(0.0, (raw_max - clean_max) / (raw_max + 1e-9) * 100.0)
    )

    raw_mean = raw_metrics["mean_distance_mm"]
    clean_mean = clean_metrics["mean_distance_mm"]
    mean_reduction_pct = float(
        max(0.0, (raw_mean - clean_mean) / (raw_mean + 1e-9) * 100.0)
    )

    return {
        "raw_metrics": raw_metrics,
        "cleaned_metrics": clean_metrics,
        "raw_chamfer_mm": raw_chamfer,
        "cleaned_chamfer_mm": clean_chamfer,
        "raw_bidirectional": raw_bidi,
        "cleaned_bidirectional": clean_bidi,
        "strict_tolerance_mm": float(tolerance_mm),
        "raw_strict_compliance_pct": raw_bidi["strict_compliance_pct"],
        "cleaned_strict_compliance_pct": clean_bidi["strict_compliance_pct"],
        "improvements": {
            "mean_reduction_mm": float(raw_mean - clean_mean),
            "mean_reduction_pct": mean_reduction_pct,
            "rms_reduction_mm": float(raw_rms - clean_rms),
            "rms_reduction_pct": rms_reduction_pct,
            "hausdorff_reduction_mm": float(raw_max - clean_max),
            "hausdorff_reduction_pct": hausdorff_reduction_pct,
            "chamfer_reduction_mm": float(raw_chamfer - clean_chamfer),
            "strict_compliance_gain_pct": float(
                clean_bidi["strict_compliance_pct"] - raw_bidi["strict_compliance_pct"]
            ),
            "closer_to_ground_truth": clean_rms < raw_rms and clean_max < raw_max,
        },
    }


def inject_aggressive_scanning_defects(
    ground_truth_points: np.ndarray,
    noise_sigma_mm: float = 0.15,
    outlier_ratio: float = 0.10,
    occlusion_ratio: float = 0.15,
    outlier_distance_mm: float = 35.0,
    seed: int = 42,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Simulates severe realistic handheld 3D scanning defects:
    - High sensor noise jitter (sigma=0.15 mm)
    - Occlusion blind spots (missing 10-25% surface in line-of-sight shadow)
    - Flying optical outliers / tripod dust (10-15%)
    """
    pts = np.asarray(ground_truth_points, dtype=np.float64)
    if len(pts) < 10:
        raise MetrologyError(
            "At least 10 ground truth points required to simulate scan"
        )

    rng = np.random.default_rng(seed)
    n = len(pts)

    # 1. Occlusion blind spot (directional line-of-sight cut)
    if 0.0 < occlusion_ratio < 0.8:
        direction = rng.normal(size=3)
        direction /= np.linalg.norm(direction) + 1e-9
        projections = pts @ direction
        cutoff = float(np.percentile(projections, (1.0 - occlusion_ratio) * 100.0))
        surviving_mask = projections <= cutoff
        if np.sum(surviving_mask) >= 10:
            pts_occluded = pts[surviving_mask]
            occluded_count = int(np.sum(~surviving_mask))
        else:
            pts_occluded = pts
            occluded_count = 0
    else:
        pts_occluded = pts
        occluded_count = 0

    # 2. Heavy surface Gaussian noise
    noise = rng.normal(0.0, noise_sigma_mm, pts_occluded.shape)
    noisy_surface = pts_occluded + noise

    # 3. Floating sensor dust / optical reflection outliers
    n_outliers = max(1, int(round(len(noisy_surface) * outlier_ratio)))
    center = pts.mean(axis=0)
    extents = pts.max(axis=0) - pts.min(axis=0)
    outlier_box_min = center - extents * 0.5 - outlier_distance_mm
    outlier_box_max = center + extents * 0.5 + outlier_distance_mm

    outliers = rng.uniform(outlier_box_min, outlier_box_max, (n_outliers, 3))
    raw_scan = np.vstack([noisy_surface, outliers])

    return raw_scan, {
        "original_points": n,
        "occluded_points_removed": occluded_count,
        "remaining_surface_points": len(pts_occluded),
        "outlier_points": n_outliers,
        "noise_sigma_mm": noise_sigma_mm,
        "occlusion_ratio": occlusion_ratio,
        "total_raw_points": len(raw_scan),
    }


def compute_point_to_mesh_distance(
    points: np.ndarray,
    target: Any,
    batch_size: int = 500,
) -> _FloatArray:
    """Computes orthogonal Euclidean distance from points to target mesh surface or point cloud.

    When target is a triangle mesh with faces, evaluates orthogonal distance to the closest
    surface triangle rather than discrete point-to-point lateral spacing.
    """
    pts = np.asarray(points, dtype=np.float64)
    if hasattr(target, "faces") and len(target.faces) > 0:
        import trimesh

        closest_point = cast(
            Callable[..., tuple[_FloatArray, _FloatArray, NDArray[np.int64]]],
            trimesh.proximity.closest_point,
        )
        n_pts = len(pts)
        if n_pts <= batch_size:
            return closest_point(target, pts)[1]

        dists = []
        for i in range(0, n_pts, batch_size):
            batch = pts[i : i + batch_size]
            _, batch_d, _ = closest_point(target, batch)
            dists.append(batch_d)
        return np.concatenate(dists)

    if hasattr(target, "vertices") and len(target.vertices) > 0:
        return cast(
            _FloatArray,
            cKDTree(np.asarray(target.vertices, dtype=np.float64)).query(pts, k=1)[0],
        )
    return cast(
        _FloatArray,
        cKDTree(np.asarray(target, dtype=np.float64)).query(pts, k=1)[0],
    )


def benchmark_cad_reconstruction_accuracy(
    reconstructed_mesh_or_points: Any,
    ground_truth_mesh_or_points: Any,
    tolerance_class: str = "f",
    custom_tolerance_mm: float | None = None,
    sample_count: int = 3000,
    seed: int = 42,
) -> dict[str, Any]:
    """Evaluates reconstructed CAD B-Rep solid/mesh against ground-truth CAD geometry under ISO 2768.

    Performs strict bidirectional metrological inspection separating excess and missing material.
    Default tolerance is ISO 2768-f (Fine / Precision).
    """
    import trimesh
    from .metrology import get_iso_tolerance

    def _to_points(target: Any) -> np.ndarray:
        if isinstance(target, np.ndarray):
            pts = np.asarray(target, dtype=np.float64)
            if len(pts) > sample_count:
                idx = np.random.default_rng(seed).choice(
                    len(pts), size=sample_count, replace=False
                )
                return pts[idx]
            return pts
        if hasattr(target, "faces") and len(target.faces) > 0:
            sampled, _ = trimesh.sample.sample_surface(target, sample_count, seed=seed)
            return np.asarray(sampled, dtype=np.float64)
        if hasattr(target, "vertices") and len(target.vertices) > 0:
            pts = np.asarray(target.vertices, dtype=np.float64)
            if len(pts) > sample_count:
                idx = np.random.default_rng(seed).choice(
                    len(pts), size=sample_count, replace=False
                )
                return pts[idx]
            return pts
        raise MetrologyError(
            f"Unsupported geometry type for CAD benchmark: {type(target)}"
        )

    rec_pts = _to_points(reconstructed_mesh_or_points)
    gt_pts = _to_points(ground_truth_mesh_or_points)

    max_extent = float(np.max(gt_pts.max(axis=0) - gt_pts.min(axis=0)))
    if custom_tolerance_mm is not None:
        strict_tol = float(custom_tolerance_mm)
    else:
        strict_tol = float(
            get_iso_tolerance(max_extent, tolerance_class=tolerance_class)
        )

    has_gt_mesh = (
        hasattr(ground_truth_mesh_or_points, "faces")
        and len(ground_truth_mesh_or_points.faces) > 0
    )
    has_rec_mesh = (
        hasattr(reconstructed_mesh_or_points, "faces")
        and len(reconstructed_mesh_or_points.faces) > 0
    )

    if has_gt_mesh or has_rec_mesh:
        dists_fwd = compute_point_to_mesh_distance(rec_pts, ground_truth_mesh_or_points)
        dists_rev = compute_point_to_mesh_distance(gt_pts, reconstructed_mesh_or_points)
        tol = strict_tol

        excess_rms = float(np.sqrt(np.mean(dists_fwd**2)))
        excess_max = float(np.max(dists_fwd))
        excess_p95 = float(np.percentile(dists_fwd, 95))
        excess_compliance_pct = float(np.mean(dists_fwd <= tol) * 100.0)

        missing_rms = float(np.sqrt(np.mean(dists_rev**2)))
        missing_max = float(np.max(dists_rev))
        missing_p95 = float(np.percentile(dists_rev, 95))
        missing_coverage_pct = float(np.mean(dists_rev <= tol) * 100.0)

        strict_compliance_pct = float(min(excess_compliance_pct, missing_coverage_pct))
        symmetric_rms = float(np.sqrt(0.5 * (excess_rms**2 + missing_rms**2)))
        symmetric_hausdorff = float(max(excess_max, missing_max))
        symmetric_chamfer = float(0.5 * (np.mean(dists_fwd) + np.mean(dists_rev)))

        return {
            "max_extent_mm": max_extent,
            "tolerance_class": tolerance_class,
            "strict_tolerance_mm": strict_tol,
            "strict_compliance_pct": strict_compliance_pct,
            "excess_material": {
                "rms_mm": excess_rms,
                "max_excess_mm": excess_max,
                "percentile_95_mm": excess_p95,
                "compliance_pct": excess_compliance_pct,
            },
            "missing_material": {
                "rms_mm": missing_rms,
                "max_missing_mm": missing_max,
                "percentile_95_mm": missing_p95,
                "coverage_pct": missing_coverage_pct,
            },
            "symmetric_rms_mm": symmetric_rms,
            "symmetric_hausdorff_mm": symmetric_hausdorff,
            "symmetric_chamfer_mm": symmetric_chamfer,
            "reconstructed_sample_points": len(rec_pts),
            "ground_truth_sample_points": len(gt_pts),
            "eval_metrics_forward": {
                "mean_distance_mm": float(np.mean(dists_fwd)),
                "rms_distance_mm": excess_rms,
                "max_distance_mm": excess_max,
                "percentile_95_mm": excess_p95,
                "median_distance_mm": float(np.median(dists_fwd)),
                "std_distance_mm": float(np.std(dists_fwd)),
                "evaluated_point_count": len(rec_pts),
                "reference_point_count": len(gt_pts),
            },
            "eval_metrics_reverse": {
                "mean_distance_mm": float(np.mean(dists_rev)),
                "rms_distance_mm": missing_rms,
                "max_distance_mm": missing_max,
                "percentile_95_mm": missing_p95,
                "median_distance_mm": float(np.median(dists_rev)),
                "std_distance_mm": float(np.std(dists_rev)),
                "evaluated_point_count": len(gt_pts),
                "reference_point_count": len(rec_pts),
            },
        }

    bidi = compute_bidirectional_metrology_analysis(
        rec_pts, gt_pts, tolerance_mm=strict_tol
    )
    metrics_fwd = compute_pointcloud_deviation_metrics(rec_pts, gt_pts)
    metrics_rev = compute_pointcloud_deviation_metrics(gt_pts, rec_pts)

    return {
        "max_extent_mm": max_extent,
        "tolerance_class": tolerance_class,
        "strict_tolerance_mm": strict_tol,
        "strict_compliance_pct": bidi["strict_compliance_pct"],
        "excess_material": bidi["excess_material"],
        "missing_material": bidi["missing_material"],
        "symmetric_rms_mm": bidi["symmetric_rms_mm"],
        "symmetric_hausdorff_mm": bidi["symmetric_hausdorff_mm"],
        "symmetric_chamfer_mm": bidi["symmetric_chamfer_mm"],
        "reconstructed_sample_points": len(rec_pts),
        "ground_truth_sample_points": len(gt_pts),
        "eval_metrics_forward": metrics_fwd,
        "eval_metrics_reverse": metrics_rev,
    }
