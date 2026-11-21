from __future__ import annotations
import threading
import pytest
from scan2cad_recovery.gpu_scheduler import (
    GPUScheduler,
    MAX_SHARED_VRAM_POOL_MB,
    get_shared_vram_status,
)
from scan2cad_recovery.model_manager import VramBudget

pytestmark = pytest.mark.integration


def test_shared_vram_reservation_limits_total_allocations_to_16gb(tmp_path, monkeypatch):
    """Test that concurrent Scan2CAD and Ollama reservations cannot exceed 16 GB pool (S2C-126/410-412)."""
    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(GPUScheduler, "is_gpu_available", classmethod(lambda cls: True))
    
    # Simulate a 24 GB GPU where 20 GB is available
    monkeypatch.setattr(
        VramBudget,
        "query_hardware",
        classmethod(lambda cls: VramBudget(total_vram_mb=24576, usable_budget_mb=20480, current_used_mb=0)),
    )

    # 1. Scan2CAD leases 10 GB (10240 MB)
    with GPUScheduler.lease_vram(required_vram_mb=10240, client="scan2cad:cad_task") as cad_backend:
        assert cad_backend == "cuda"
        status = get_shared_vram_status()
        assert status["allocated_mb"] == 10240
        assert status["available_pool_mb"] == MAX_SHARED_VRAM_POOL_MB - 10240  # 6144 MB remaining in 16GB pool

        # 2. Ollama requests 8 GB (8192 MB) -> 10240 + 8192 = 18432 MB > 16384 MB (16 GB ceiling)
        # Must be rejected / fall back to CPU (admitted=False)
        with GPUScheduler.lease_vram_for_ollama("qwen2.5-coder:7b", required_vram_mb=8192) as ollama_gpu:
            assert ollama_gpu is False, "Ollama GPU reservation must be denied when sum exceeds 16 GB"
            status_after_denial = get_shared_vram_status()
            assert status_after_denial["allocated_mb"] == 10240  # Still only 10 GB reserved

        # 3. Ollama requests 4 GB (4096 MB) -> 10240 + 4096 = 14336 MB <= 16384 MB
        # Must be granted on GPU (admitted=True)
        with GPUScheduler.lease_vram_for_ollama("qwen2.5-coder:7b", required_vram_mb=4096) as ollama_gpu2:
            assert ollama_gpu2 is True, "Ollama GPU reservation must be granted when sum is within 16 GB"
            status_concurrent = get_shared_vram_status()
            assert status_concurrent["allocated_mb"] == 14336
            assert status_concurrent["client_usage_mb"]["scan2cad:cad_task"] == 10240
            assert status_concurrent["client_usage_mb"]["ollama:qwen2.5-coder:7b"] == 4096
            assert status_concurrent["allocated_mb"] <= MAX_SHARED_VRAM_POOL_MB

    # 4. After all leases are released, pool is completely clear
    final_status = get_shared_vram_status()
    assert final_status["allocated_mb"] == 0
    assert final_status["available_pool_mb"] == MAX_SHARED_VRAM_POOL_MB


def test_concurrent_multithreaded_ollama_and_scan2cad_vram_competition(tmp_path, monkeypatch):
    """Stress test atomic mutual exclusion between Ollama and Scan2CAD threads."""
    monkeypatch.delenv("SCAN2CAD_FORCE_CPU", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(GPUScheduler, "is_gpu_available", classmethod(lambda cls: True))
    monkeypatch.setattr(
        VramBudget,
        "query_hardware",
        classmethod(lambda cls: VramBudget(total_vram_mb=24576, usable_budget_mb=20480, current_used_mb=0)),
    )

    max_observed_vram = [0]
    lock = threading.Lock()
    barrier = threading.Barrier(4)
    admitted_barrier = threading.Barrier(4, timeout=30)

    def worker(worker_type: str, required_mb: int, results: list[bool]):
        barrier.wait()
        if worker_type == "cad":
            with GPUScheduler.lease_vram(required_vram_mb=required_mb, client="cad") as b:
                admitted_barrier.wait()
                status = get_shared_vram_status()
                with lock:
                    max_observed_vram[0] = max(max_observed_vram[0], status["allocated_mb"])
                results.append(b == "cuda")
        else:
            with GPUScheduler.lease_vram_for_ollama("llm", required_vram_mb=required_mb) as admitted:
                admitted_barrier.wait()
                status = get_shared_vram_status()
                with lock:
                    max_observed_vram[0] = max(max_observed_vram[0], status["allocated_mb"])
                results.append(admitted)

    threads = []
    results: list[bool] = []
    # 4 workers each requesting 5000 MB (4 * 5000 = 20,000 MB > 16,384 MB limit)
    # At most 3 can succeed concurrently (3 * 5000 = 15,000 MB <= 16,384 MB)
    for i in range(4):
        wtype = "cad" if i % 2 == 0 else "ollama"
        t = threading.Thread(target=worker, args=(wtype, 5000, results))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    # The maximum simultaneously allocated VRAM must never have exceeded 16,384 MB
    assert max_observed_vram[0] <= MAX_SHARED_VRAM_POOL_MB
    assert max_observed_vram[0] == 15000
    # Exactly 3 succeeded, 1 fell back to CPU / denied
    assert results.count(True) == 3
    assert results.count(False) == 1
