"""Tests for S2C-310, S2C-311, S2C-316: worker CPU/memory guarantees and kNN complexity."""
import os
import sys
import time
import pytest
import torch

from scan2cad_recovery.worker_protocol import (
    WorkerCapabilityProfile,
    worker_capability_profile,
    ActiveJob,
    JobManifest,
    JobLimits,
    JobClass,
    JobExecutionError,
)
from scan2cad_recovery.gpu_pointcloud import gpu_knn
pytestmark = pytest.mark.gpu


def test_t3_10_worker_cpu_threads_is_soft_hint_not_hard_os_quota():
    """T3-10: cpu_thread_limit_enforced is False; env hints are set without claiming hard OS enforcement."""
    for platform in ("win32", "linux", "darwin"):
        profile = worker_capability_profile(platform)
        assert profile.cpu_thread_limit_enforced is False, f"Hard CPU quota cannot be claimed on {platform}"
        assert profile.os_cpu_quota_enforced is False
        assert profile.library_thread_hint is True
        assert profile.cpu_thread_limit_mode == "SOFT_HINT_ONLY"

    limits = JobLimits(
        timeout_seconds=5,
        memory_budget_mb=512,
        cpu_threads=2,
        requires_gpu=False,
    )
    manifest = JobManifest(
        job_id="test-job-cpu-hint",
        project_id="project-test",
        project_revision=0,
        tool="test",
        job_class=JobClass.CPU,
        limits=limits,
    )
    job = ActiveJob(manifest, [sys.executable, "-c", "import os; print(os.environ.get('OMP_NUM_THREADS'))"])
    job.start()
    job.wait(timeout=5)
    assert job.exit_code == 0
    logs = [e.get("message", "") for e in job.events]
    assert any("2" in line for line in logs)


def test_t3_11_posix_memory_guard_returns_unsupported_platform_guard(monkeypatch):
    """T3-11: Linux/macOS CPU task with memory budget fails-closed with UNSUPPORTED_PLATFORM_GUARD."""
    monkeypatch.setattr("scan2cad_recovery.worker_protocol.sys.platform", "linux")
    limits = JobLimits(
        timeout_seconds=5,
        memory_budget_mb=512,
        cpu_threads=1,
        requires_gpu=False,
    )
    manifest = JobManifest(
        job_id="test-job-posix-mem",
        project_id="project-test",
        project_revision=0,
        tool="test",
        job_class=JobClass.CPU,
        limits=limits,
    )
    job = ActiveJob(manifest, [sys.executable, "-c", "pass"])
    with pytest.raises(JobExecutionError) as exc_info:
        job.start()
    assert "UNSUPPORTED_PLATFORM_GUARD" in str(exc_info.value)
    assert "JOB_MEMORY_GUARD_UNAVAILABLE" in str(exc_info.value)


def test_t3_16_gpu_knn_scales_with_kdtree_for_large_clouds():
    """T3-16: kNN on large clouds uses cKDTree to prevent O(N^2) stalls."""
    torch.manual_seed(42)
    # 1. Parity test on small cloud (1,000 points) between exact_tiled and kdtree
    points_small = torch.randn(1000, 3, dtype=torch.float32)
    dists_tiled, idxs_tiled = gpu_knn(points_small, 4, algorithm="exact_tiled")
    dists_kd, idxs_kd = gpu_knn(points_small, 4, algorithm="kdtree")

    assert torch.allclose(dists_tiled, dists_kd, atol=1e-4)
    # Nearest neighbor distance is 0 (point itself)
    assert torch.allclose(dists_kd[:, 0], torch.zeros(1000), atol=1e-6)

    # 2. Performance & scale test on 20,000 points
    points_large = torch.randn(20000, 3, dtype=torch.float32)
    t0 = time.perf_counter()
    dists_auto, idxs_auto = gpu_knn(points_large, 4, algorithm="auto", max_tiled_comparisons=10_000_000)
    elapsed = time.perf_counter() - t0

    assert dists_auto.shape == (20000, 4)
    assert idxs_auto.shape == (20000, 4)
    # 20k points kNN via cKDTree should complete well under 2 seconds
    assert elapsed < 3.0, f"20k points kNN took {elapsed:.2f}s, exceeding 3.0s budget"
