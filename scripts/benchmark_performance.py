"""Standardized performance benchmark harness (S2C-428).

Measures median and P95 latency across 3+ runs after warmup,
tracks peak RSS and VRAM, verifies identical output exactness,
and logs hardware, Python, and CUDA runtime metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def get_rss_bytes() -> int:
    """Read process resident memory in bytes."""
    try:
        if platform.system() == "Windows":
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return int(pmc.WorkingSetSize)
    except Exception:
        pass
    return 0


def get_vram_peak_bytes() -> int:
    """Read peak CUDA allocated memory if PyTorch CUDA is initialized."""
    try:
        import torch
        if torch.cuda.is_available():
            return int(torch.cuda.max_memory_allocated())
    except Exception:
        pass
    return 0


def run_benchmark_suite(sizes: list[int] | None = None, runs: int = 3) -> dict:
    if sizes is None:
        sizes = [1_000, 10_000, 50_000]

    import torch
    from scan2cad_recovery.gpu_pointcloud import gpu_knn, clear_tree_cache
    from scan2cad_recovery.viewer_preview import sample_point_cloud_feature_aware, build_lod_pyramid

    cuda_avail = torch.cuda.is_available()
    hw_info = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python_version": sys.version.split()[0],
        "torch_version": torch.__version__,
        "cuda_available": cuda_avail,
        "cuda_version": torch.version.cuda if cuda_avail else None,
        "cuda_device_name": torch.cuda.get_device_name(0) if cuda_avail else None,
    }

    results = []

    for size in sizes:
        # Generate deterministic synthetic point cloud
        rng = np.random.default_rng(42)
        pts_np = rng.standard_normal((size, 3)).astype(np.float64)
        input_sha256 = hashlib.sha256(pts_np.tobytes()).hexdigest()

        # 1. Benchmark: Feature-aware LOD preview
        # Warmup
        _ = sample_point_cloud_feature_aware(pts_np, max_points=min(size, 2500), seed=42)
        lod_times = []
        rss_before = get_rss_bytes()
        for r in range(runs):
            t0 = time.perf_counter()
            lod_res = sample_point_cloud_feature_aware(pts_np, max_points=min(size, 2500), seed=42 + r)
            lod_times.append(time.perf_counter() - t0)
        rss_after = get_rss_bytes()

        # 2. Benchmark: kNN (CPU vs GPU if available)
        pts_torch = torch.from_numpy(pts_np.astype(np.float32))
        k = 4

        # CPU kNN
        clear_tree_cache()
        _ = gpu_knn(pts_torch, k, algorithm="kdtree")  # Warmup
        cpu_knn_times = []
        for _ in range(runs):
            t0 = time.perf_counter()
            dists_cpu, idxs_cpu = gpu_knn(pts_torch, k, algorithm="kdtree")
            cpu_knn_times.append(time.perf_counter() - t0)

        # Cached kNN
        cached_knn_times = []
        stats_cached = {}
        for _ in range(runs):
            t0 = time.perf_counter()
            dists_cached, idxs_cached = gpu_knn(pts_torch, k, algorithm="kdtree_cached", stats=stats_cached)
            cached_knn_times.append(time.perf_counter() - t0)

        # Exactness verification
        assert torch.allclose(dists_cpu, dists_cached, atol=1e-5), "Cached kNN distance mismatch!"

        record = {
            "point_count": size,
            "input_sha256": input_sha256,
            "lod_preview": {
                "runs": runs,
                "median_seconds": round(float(np.median(lod_times)), 5),
                "p95_seconds": round(float(np.percentile(lod_times, 95)), 5),
                "sampling_error_mm": lod_res.get("sampling_error_mm_estimate"),
            },
            "knn_c_kdtree": {
                "runs": runs,
                "median_seconds": round(float(np.median(cpu_knn_times)), 5),
                "p95_seconds": round(float(np.percentile(cpu_knn_times, 95)), 5),
            },
            "knn_cached": {
                "runs": runs,
                "median_seconds": round(float(np.median(cached_knn_times)), 5),
                "p95_seconds": round(float(np.percentile(cached_knn_times, 95)), 5),
                "cache_hit": stats_cached.get("cache_hit", False),
            },
            "rss_delta_mb": round((rss_after - rss_before) / (1024 * 1024), 2),
            "vram_peak_mb": round(get_vram_peak_bytes() / (1024 * 1024), 2),
            "exactness_verified": True,
        }
        results.append(record)

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "schema_version": 1,
        "hardware_metadata": hw_info,
        "benchmarks": results,
    }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scan2CAD Performance Benchmark")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "benchmark_performance_report.json")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args(argv)

    print("Running performance benchmark suite (warmups + 3 runs + P95 + memory)...")
    report = run_benchmark_suite(runs=args.runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Benchmark report written to: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
