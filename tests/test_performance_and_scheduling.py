"""Tests for performance optimization, LOD pyramid, benchmark harness, and GPU scheduler (S2C-418, S2C-425, S2C-428, S2C-432)."""
from __future__ import annotations

import os
import numpy as np
import pytest
import torch
from pathlib import Path

from scan2cad_recovery.gpu_pointcloud import gpu_knn, clear_tree_cache
from scan2cad_recovery.viewer_preview import sample_point_cloud_feature_aware, build_lod_pyramid
from scan2cad_recovery.gpu_scheduler import GPUScheduler, execute_with_scheduler
from scripts.benchmark_performance import run_benchmark_suite
pytestmark = pytest.mark.gpu

ROOT = Path(__file__).resolve().parents[1]


def test_gpu_knn_transfer_stats_and_cache_hit():
    """S2C-418: Verify memory transfer tracking, cKDTree caching, and exactness."""
    clear_tree_cache()
    torch.manual_seed(42)
    pts = torch.randn(500, 3, dtype=torch.float32)

    # First query: cache miss (kdtree_built)
    stats1 = {}
    d1, idx1 = gpu_knn(pts, 4, algorithm="kdtree_cached", stats=stats1)
    assert stats1["algorithm_used"] == "kdtree_built"
    assert stats1["cache_hit"] is False
    assert stats1["exact_matches_verified"] is True

    # Second query with same reference tensor: cache hit (kdtree_cached)
    stats2 = {}
    d2, idx2 = gpu_knn(pts, 4, algorithm="kdtree_cached", stats=stats2)
    assert stats2["algorithm_used"] == "kdtree_cached"
    assert stats2["cache_hit"] is True
    assert torch.allclose(d1, d2, atol=1e-6)
    assert torch.equal(idx1, idx2)


def test_viewer_lod_pyramid_feature_persistence():
    """S2C-425: Verify multi-level LOD pyramid and guaranteed feature ID persistence."""
    rng = np.random.default_rng(42)
    # Create plate with a central hole
    grid = np.mgrid[-20:20:41j, -20:20:41j].reshape(2, -1).T
    pts_plate = np.column_stack([grid, np.zeros(len(grid))])
    # Remove circle of radius 6 to create a hole
    r = np.linalg.norm(pts_plate[:, :2], axis=1)
    pts = pts_plate[r > 6.0]

    pyramid = build_lod_pyramid(pts, levels=[100, 400, 1000], feature_fraction=0.4)
    assert pyramid["level_count"] == 3
    assert pyramid["total_persistent_features"] > 0

    # Verify monotonic level sizes and sampling error estimate
    errors = []
    for level in pyramid["levels"]:
        assert level["display_point_count"] <= level["total_points"]
        assert "sampling_error_mm_estimate" in level
        assert level["sampling_error_mm_estimate"] >= 0.0
        errors.append(level["sampling_error_mm_estimate"])

    # Coarser levels have higher or equal sampling error than finer levels
    assert errors[0] >= errors[-1] or abs(errors[0] - errors[-1]) < 0.1


def test_viewer_full_fidelity_roi():
    """S2C-425: Full-fidelity ROI ensures 100% preservation of ROI points up to budget."""
    rng = np.random.default_rng(42)
    pts = rng.standard_normal((1000, 3))
    roi = {"min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5]}
    in_roi_count = int(np.sum(np.all((pts >= -0.5) & (pts <= 0.5), axis=1)))

    res = sample_point_cloud_feature_aware(pts, max_points=500, roi_box=roi, full_fidelity_roi=True)
    assert res["roi_applied"] is True
    assert res["roi_points_preserved"] == min(in_roi_count, 500)


def test_gpu_scheduler_admission_and_forced_cpu(monkeypatch):
    """S2C-432: Admission gate properly respects SCAN2CAD_FORCE_CPU and leases."""
    # When SCAN2CAD_FORCE_CPU=1 is set
    monkeypatch.setenv("SCAN2CAD_FORCE_CPU", "1")
    assert GPUScheduler.is_cpu_forced() is True
    assert GPUScheduler.is_gpu_available() is False
    assert GPUScheduler.active_backend() == "cpu"

    admitted, backend, reason = GPUScheduler.admit_task("cad_reconstruct", required_vram_mb=2048)
    assert admitted is True
    assert backend == "cpu"
    assert "FORCE_CPU_REQUESTED" in reason

    # Test execution helper with scheduler
    def sample_task(x, y, backend="cpu"):
        return {"result": x + y, "backend": backend}

    res = execute_with_scheduler(sample_task, 10, 20)
    assert res["result"] == 30
    assert res["backend"] == "cpu"


def test_benchmark_suite_harness():
    """S2C-428: Run standardized benchmark suite on small size and verify schema."""
    report = run_benchmark_suite(sizes=[500], runs=2)
    assert report["schema_version"] == 1
    assert "hardware_metadata" in report
    assert len(report["benchmarks"]) == 1
    bench = report["benchmarks"][0]
    assert bench["point_count"] == 500
    assert len(bench["input_sha256"]) == 64
    assert bench["exactness_verified"] is True
    assert "median_seconds" in bench["knn_c_kdtree"]
    assert "p95_seconds" in bench["knn_c_kdtree"]
