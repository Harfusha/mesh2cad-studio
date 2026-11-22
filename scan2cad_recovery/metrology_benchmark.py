"""Metrology Benchmark Engine for 3D Scans, Cleaning, and CAD Reconstruction.

Provides rigorous, high-precision dimensional deviation analysis (Hausdorff distance,
RMS residual, 95th percentile, Chamfer distance) comparing raw noisy scans,
cleaned scans, and CAD reconstructions against nominal ground-truth models.
"""

from __future__ import annotations

from typing import Any
import numpy as np
from scipy.spatial import cKDTree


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
        raise MetrologyError("At least 10 ground truth points required to simulate scan")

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

    raw_bidi = compute_bidirectional_metrology_analysis(raw, gt, tolerance_mm=tolerance_mm)
    clean_bidi = compute_bidirectional_metrology_analysis(clean, gt, tolerance_mm=tolerance_mm)

    raw_rms = raw_metrics["rms_distance_mm"]
    clean_rms = clean_metrics["rms_distance_mm"]
    rms_reduction_pct = float(max(0.0, (raw_rms - clean_rms) / (raw_rms + 1e-9) * 100.0))

    raw_max = raw_metrics["max_distance_mm"]
    clean_max = clean_metrics["max_distance_mm"]
    hausdorff_reduction_pct = float(max(0.0, (raw_max - clean_max) / (raw_max + 1e-9) * 100.0))

    raw_mean = raw_metrics["mean_distance_mm"]
    clean_mean = clean_metrics["mean_distance_mm"]
    mean_reduction_pct = float(max(0.0, (raw_mean - clean_mean) / (raw_mean + 1e-9) * 100.0))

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
