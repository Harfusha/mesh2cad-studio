from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.metrology_benchmark import (
    MetrologyError,
    benchmark_cad_reconstruction_accuracy,
    benchmark_cleaning_accuracy,
    compute_bidirectional_metrology_analysis,
    compute_pointcloud_deviation_metrics,
    compute_symmetric_chamfer_distance,
    inject_aggressive_scanning_defects,
    inject_synthetic_scanning_defects,
)

pytestmark = pytest.mark.unit


def test_point_to_mesh_distance_indexed_matches_naive_in_batches(monkeypatch):
    import trimesh

    from scan2cad_recovery.metrology_benchmark import compute_point_to_mesh_distance

    mesh = trimesh.creation.box(extents=[10.0, 8.0, 6.0])
    points = np.array(
        [
            [0.0, 0.0, 0.0],
            [5.2, 0.0, 0.0],
            [-5.1, 4.2, 3.1],
            [1.0, -2.0, 3.05],
            [3.0, 2.0, -3.2],
        ]
    )
    expected = trimesh.proximity.closest_point_naive(mesh, points)[1]

    def fail_if_naive(*_args, **_kwargs):
        raise AssertionError("production mesh scoring must use the indexed query")

    monkeypatch.setattr(trimesh.proximity, "closest_point_naive", fail_if_naive)
    actual = compute_point_to_mesh_distance(points, mesh, batch_size=2)

    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)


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


def test_compute_bidirectional_metrology_analysis():
    # 10 points along X axis from 0 to 9 mm
    ref_pts = np.column_stack([np.arange(10, dtype=float), np.zeros(10), np.zeros(10)])
    # Eval points only cover first 5 points (0 to 4 mm) -> 5 points missing!
    eval_pts = ref_pts[:5]

    res = compute_bidirectional_metrology_analysis(eval_pts, ref_pts, tolerance_mm=0.1)

    # Forward: all 5 eval points match ref exactly -> 100%
    assert np.isclose(res["excess_material"]["compliance_pct"], 100.0)
    assert np.isclose(res["excess_material"]["max_excess_mm"], 0.0)

    # Reverse: only 5 of 10 ref points are covered -> 50%
    assert np.isclose(res["missing_material"]["coverage_pct"], 50.0)
    # The farthest missing point is at x=9, closest eval point is at x=4 -> gap = 5.0 mm
    assert np.isclose(res["missing_material"]["max_missing_mm"], 5.0)

    # Strict compliance is penalized down to 50%
    assert np.isclose(res["strict_compliance_pct"], 50.0)


def test_inject_aggressive_defects_occlusion_and_noise():
    gt_pts = np.random.uniform(0, 50, (200, 3))
    raw_scan, meta = inject_aggressive_scanning_defects(
        gt_pts, noise_sigma_mm=0.15, outlier_ratio=0.10, occlusion_ratio=0.20, seed=42
    )

    assert meta["occluded_points_removed"] > 0
    assert meta["remaining_surface_points"] < len(gt_pts)
    assert meta["outlier_points"] >= 15
    assert len(raw_scan) == meta["total_raw_points"]


def test_benchmark_cad_reconstruction_accuracy_iso_fine():
    pts_gt = np.random.uniform(0, 20, (100, 3))  # 20mm cube extent
    # Exact match
    res_exact = benchmark_cad_reconstruction_accuracy(pts_gt, pts_gt, tolerance_class="f")
    assert res_exact["strict_tolerance_mm"] == 0.10  # ISO 2768-f for 20mm is 0.10mm
    assert np.isclose(res_exact["strict_compliance_pct"], 100.0)

    # Shifted match (0.15mm shift -> exceeds 0.10mm tolerance)
    pts_shifted = pts_gt + np.array([0.0, 0.0, 0.15])
    res_shifted = benchmark_cad_reconstruction_accuracy(pts_shifted, pts_gt, tolerance_class="f")
    assert res_shifted["strict_compliance_pct"] == 0.0


def test_benchmark_cad_mesh_surface_accuracy_subdivided():
    import trimesh

    box1 = trimesh.creation.box([25, 25, 25])
    box2 = trimesh.creation.box([25, 25, 25]).subdivide()

    res = benchmark_cad_reconstruction_accuracy(box2, box1, tolerance_class="f", sample_count=1000)
    assert res["strict_compliance_pct"] >= 99.0
    assert res["symmetric_rms_mm"] < 0.01



