from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.metrology_benchmark import (
    MetrologyError,
    benchmark_cleaning_accuracy,
    compute_pointcloud_deviation_metrics,
    compute_symmetric_chamfer_distance,
    inject_synthetic_scanning_defects,
)

pytestmark = pytest.mark.unit


def test_deviation_metrics_identical_points():
    pts = np.array([
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0],
        [0.0, 10.0, 0.0],
    ])
    res = compute_pointcloud_deviation_metrics(pts, pts)
    assert np.isclose(res["mean_distance_mm"], 0.0)
    assert np.isclose(res["rms_distance_mm"], 0.0)
    assert np.isclose(res["max_distance_mm"], 0.0)
    assert res["evaluated_point_count"] == 3
    assert res["reference_point_count"] == 3


def test_deviation_metrics_offset():
    # Points shifted by exactly 2.0 mm along Z
    pts_ref = np.array([[0.0, 0.0, 0.0], [5.0, 5.0, 0.0]])
    pts_eval = np.array([[0.0, 0.0, 2.0], [5.0, 5.0, 2.0]])

    res = compute_pointcloud_deviation_metrics(pts_eval, pts_ref)
    assert np.isclose(res["mean_distance_mm"], 2.0)
    assert np.isclose(res["rms_distance_mm"], 2.0)
    assert np.isclose(res["max_distance_mm"], 2.0)


def test_symmetric_chamfer_distance():
    pts_a = np.array([[0.0, 0.0, 0.0]])
    pts_b = np.array([[3.0, 4.0, 0.0]])  # dist = 5.0
    dist = compute_symmetric_chamfer_distance(pts_a, pts_b)
    assert np.isclose(dist, 5.0)


def test_inject_synthetic_defects_and_benchmark():
    gt_pts = np.random.uniform(0, 50, (100, 3))
    raw_scan, meta = inject_synthetic_scanning_defects(
        gt_pts, noise_sigma_mm=0.1, outlier_ratio=0.10, seed=123
    )

    assert meta["total_raw_points"] == len(raw_scan)
    assert meta["outlier_points"] >= 10

    # Simulate cleaning: keeping inliers (first 100 points)
    cleaned_pts = raw_scan[:100]

    bench = benchmark_cleaning_accuracy(raw_scan, cleaned_pts, gt_pts)
    assert bench["improvements"]["closer_to_ground_truth"] is True
    assert bench["improvements"]["rms_reduction_pct"] > 50.0
    assert bench["improvements"]["hausdorff_reduction_pct"] > 50.0
    assert bench["cleaned_metrics"]["rms_distance_mm"] < bench["raw_metrics"]["rms_distance_mm"]


def test_metrology_error_guards():
    with pytest.raises(MetrologyError, match="cannot be empty"):
        compute_pointcloud_deviation_metrics(np.empty((0, 3)), np.zeros((5, 3)))

    with pytest.raises(MetrologyError, match="cannot be empty"):
        compute_symmetric_chamfer_distance(np.zeros((5, 3)), np.empty((0, 3)))

    with pytest.raises(MetrologyError, match="At least 10"):
        inject_synthetic_scanning_defects(np.zeros((5, 3)))
