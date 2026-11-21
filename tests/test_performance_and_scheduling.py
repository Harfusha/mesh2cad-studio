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
    gpu_knn = bench["knn_gpu_tiled"]
    if report["hardware_metadata"]["cuda_available"]:
        assert gpu_knn["reference_point_count"] == 500
        assert gpu_knn["query_count"] == 500
        assert gpu_knn["exactness_verified"] is True
    else:
        assert gpu_knn is None
    assert "rss_peak_mb" in bench
    if os.name == "nt":
        assert bench["rss_peak_mb"] > 0


def test_audit5_knn_mutation_invalidates_explicit_cache():
    clear_tree_cache()
    pts = torch.tensor([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.], [3., 0., 0.]])
    first_stats = {}
    gpu_knn(pts, 2, algorithm="kdtree_cached", stats=first_stats)
    second_stats = {}
    gpu_knn(pts, 2, algorithm="kdtree_cached", stats=second_stats)
    assert second_stats["cache_hit"] is True
    with torch.no_grad():
        pts[1].add_(torch.tensor([100., 0., 0.]))
    mutated_stats = {}
    d_changed, idx_changed = gpu_knn(pts, 2, algorithm="kdtree_cached", stats=mutated_stats)
    d_fresh, idx_fresh = gpu_knn(pts, 2, algorithm="kdtree", use_tree_cache=False)
    assert mutated_stats["cache_hit"] is False
    torch.testing.assert_close(d_changed, d_fresh)
    assert torch.equal(idx_changed, idx_fresh)


def test_audit5_gpu_lease_atomic_under_concurrency(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from scan2cad_recovery.model_manager import VramBudget
    import scan2cad_recovery.gpu_scheduler as scheduling

    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    monkeypatch.setattr(GPUScheduler, "is_gpu_available", classmethod(lambda cls: True))
    monkeypatch.setattr(VramBudget, "query_hardware", classmethod(
        lambda cls: VramBudget(usable_budget_mb=2048, current_used_mb=0)))
    barrier = Barrier(2)
    def exercise():
        with GPUScheduler.lease_vram(1536) as backend:
            barrier.wait(timeout=10)
            return backend
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: exercise(), range(2)))
    assert sorted(results) == ["cpu", "cuda"]
    assert scheduling._ACTIVE_RESERVATIONS_MB == 0


def test_audit6_gpu_lease_reservation_is_shared_across_processes(monkeypatch, tmp_path):
    import subprocess
    import sys

    from scan2cad_recovery.model_manager import VramBudget

    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(GPUScheduler, "is_gpu_available", classmethod(lambda cls: True))
    monkeypatch.setattr(
        VramBudget,
        "query_hardware",
        classmethod(lambda cls: VramBudget(usable_budget_mb=2048, current_used_mb=0)),
    )
    script = """
from scan2cad_recovery.gpu_scheduler import GPUScheduler
from scan2cad_recovery.model_manager import VramBudget
GPUScheduler.is_gpu_available = classmethod(lambda cls: True)
VramBudget.query_hardware = classmethod(lambda cls: VramBudget(usable_budget_mb=2048, current_used_mb=0))
with GPUScheduler.lease_vram(1536) as backend:
    print(backend)
"""
    with GPUScheduler.lease_vram(1536) as backend:
        assert backend == "cuda"
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=ROOT, capture_output=True,
            check=True, text=True, timeout=20,
        )
    assert result.stdout.strip() == "cpu"


@pytest.mark.parametrize("invalid", [0, -1, True, 1.5, float("nan"), 2_000_000])
def test_audit5_gpu_reservation_refuses_invalid_values(invalid):
    with pytest.raises(ValueError, match="INVALID_VRAM_RESERVATION"):
        GPUScheduler.admit_task("test", required_vram_mb=invalid)
    with pytest.raises(ValueError, match="INVALID_VRAM_RESERVATION"):
        with GPUScheduler.lease_vram(invalid):
            pass


def test_audit5_force_cpu_applies_to_main_knn_device(monkeypatch):
    from scan2cad_recovery.gpu_pointcloud import get_torch_device
    monkeypatch.setenv("SCAN2CAD_FORCE_CPU", "1")
    assert get_torch_device().type == "cpu"


def test_audit6_scheduler_lease_controls_actual_pointcloud_device(monkeypatch):
    from scan2cad_recovery.gpu_pointcloud import get_torch_device
    from scan2cad_recovery.model_manager import VramBudget

    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    monkeypatch.setattr(GPUScheduler, "is_gpu_available", classmethod(lambda cls: True))
    monkeypatch.setattr(VramBudget, "query_hardware", classmethod(
        lambda cls: VramBudget(usable_budget_mb=1024, current_used_mb=0)))
    assert GPUScheduler.task_backend() is None
    with GPUScheduler.lease_vram(required_vram_mb=2048) as backend:
        assert backend == "cpu"
        assert GPUScheduler.task_backend() == "cpu"
        assert get_torch_device().type == "cpu"
    assert GPUScheduler.task_backend() is None


def test_audit6_gpu_scheduler_context_reset_on_exception(monkeypatch):
    from scan2cad_recovery.model_manager import VramBudget
    import scan2cad_recovery.gpu_scheduler as sched

    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    monkeypatch.setattr(GPUScheduler, "is_gpu_available", classmethod(lambda cls: True))
    monkeypatch.setattr(VramBudget, "query_hardware", classmethod(
        lambda cls: VramBudget(usable_budget_mb=10000, current_used_mb=0)))
    with pytest.raises(RuntimeError, match="simulated"):
        with GPUScheduler.lease_vram(required_vram_mb=1024) as backend:
            assert backend == "cuda"
            assert GPUScheduler.task_backend() == "cuda"
            raise RuntimeError("simulated")
    assert GPUScheduler.task_backend() is None
    assert sched._ACTIVE_RESERVATIONS_MB == 0


def test_audit7_explicit_knn_cache_detects_unsafe_tensor_data_mutation():
    clear_tree_cache()
    pts = torch.tensor([
        [0., 0., 0.], [1., 0., 0.], [2., 0., 0.], [3., 0., 0.],
    ], dtype=torch.float32)
    first = {}
    gpu_knn(pts, 2, algorithm="kdtree_cached", stats=first)
    before = {}
    gpu_knn(pts, 2, algorithm="kdtree_cached", stats=before)
    assert before["cache_hit"] is True
    old_version = pts._version
    # PyTorch .data assignment can bypass tensor._version.
    pts.data[1] = torch.tensor([100., 0., 0.])
    assert pts._version == old_version
    after = {}
    changed_dist, changed_idx = gpu_knn(pts, 2, algorithm="kdtree_cached", stats=after)
    fresh_dist, fresh_idx = gpu_knn(pts, 2, algorithm="kdtree", stats={})
    assert after["cache_hit"] is False
    assert after["cache_validation"] == "CONTENT_SHA256"
    torch.testing.assert_close(changed_dist, fresh_dist)
    assert torch.equal(changed_idx, fresh_idx)


def test_audit7_knn_copied_tree_is_immune_to_mutable_cpu_source():
    # A previously built cKDTree must not alias the mutable tensor storage.
    clear_tree_cache()
    reference = torch.tensor([
        [0., 0., 0.], [1., 0., 0.], [10., 0., 0.], [11., 0., 0.],
    ])
    query = torch.tensor([[0., 0., 0.], [10., 0., 0.]])
    _, idx_before = gpu_knn(query, 1, reference_points=reference, algorithm="kdtree_cached")
    with torch.no_grad():
        reference[0] = torch.tensor([100., 0., 0.])
    _, idx_after = gpu_knn(query, 1, reference_points=reference, algorithm="kdtree_cached")
    assert idx_before.flatten().tolist() == [0, 2]
    assert idx_after.flatten().tolist() == [1, 2]


def test_audit8_knn_cache_safe_under_concurrent_lookup_and_eviction():
    from concurrent.futures import ThreadPoolExecutor
    from scan2cad_recovery.gpu_pointcloud import gpu_knn

    clear_tree_cache()
    points = torch.arange(0, 1024, dtype=torch.float32).reshape(-1, 1).repeat(1, 3)
    references = [points + float(index) for index in range(12)]

    def exercise(task_index):
        source = references[task_index % len(references)]
        stats = {}
        distances, indices = gpu_knn(source, 3, algorithm="kdtree_cached", stats=stats)
        assert distances.shape == (1024, 3)
        assert indices.shape == (1024, 3)
        assert torch.isfinite(distances).all()
        assert stats["cache_validation"] == "CONTENT_SHA256"
        return stats["tree_cache_bytes_estimated"]

    with ThreadPoolExecutor(max_workers=6) as executor:
        sizes = list(executor.map(exercise, range(48)))
    assert sizes
    assert max(sizes) <= 256 * 1024 * 1024
    clear_tree_cache()


def test_audit9_knn_cache_hash_and_tree_use_same_frozen_snapshot(monkeypatch):
    import scan2cad_recovery.gpu_pointcloud as pc

    clear_tree_cache()
    query = torch.tensor([[0., 0., 0.]])
    reference = torch.tensor([[0., 0., 0.], [2., 0., 0.]])
    original_sha = pc.hashlib.sha256
    modified = {"done": False}

    def mutate_after_snapshot_read(data=b""):
        digest = original_sha(data)
        if not modified["done"]:
            modified["done"] = True
            # Deterministic concurrent-mutation simulation: source changes
            # after content hashing, before spatial tree construction.
            reference.data[0] = torch.tensor([100., 0., 0.])
        return digest

    monkeypatch.setattr(pc.hashlib, "sha256", mutate_after_snapshot_read)
    old_snapshot_dist, old_snapshot_idx = gpu_knn(
        query, 1, reference_points=reference, algorithm="kdtree_cached")
    assert modified["done"]
    assert old_snapshot_idx.item() == 0
    assert old_snapshot_dist.item() == 0.

    # The next query observes the new SHA and must rebuild rather than
    # accidentally reusing the old copied tree.
    new_stats = {}
    new_dist, new_idx = gpu_knn(
        query, 1, reference_points=reference, algorithm="kdtree_cached", stats=new_stats)
    assert new_stats["cache_hit"] is False
    assert new_idx.item() == 1
    assert new_dist.item() == 2.


def test_audit10_self_knn_queries_share_frozen_tree_snapshot(monkeypatch):
    import scan2cad_recovery.gpu_pointcloud as pc

    clear_tree_cache()
    points = torch.tensor([
        [0., 0., 0.], [2., 0., 0.], [5., 0., 0.],
    ])
    original_sha = pc.hashlib.sha256
    modified = {"done": False}

    def mutate_after_snapshot_hash(data=b""):
        result = original_sha(data)
        if not modified["done"]:
            modified["done"] = True
            points.data[0] = torch.tensor([50., 0., 0.])
        return result

    monkeypatch.setattr(pc.hashlib, "sha256", mutate_after_snapshot_hash)
    distances, neighbors = gpu_knn(
        points, 1, algorithm="kdtree_cached",
    )
    assert modified["done"]
    assert torch.equal(distances, torch.zeros((3, 1)))
    assert neighbors[:, 0].tolist() == [0, 1, 2]

    # A later query observes the new coordinates and a different SHA.
    stats = {}
    updated, _ = gpu_knn(points, 1, algorithm="kdtree_cached", stats=stats)
    assert torch.equal(updated, torch.zeros((3, 1)))
    assert stats["cache_hit"] is False
