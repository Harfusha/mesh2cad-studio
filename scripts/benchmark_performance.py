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
from typing import Any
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
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.argtypes = []
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            get_memory_info = psapi.GetProcessMemoryInfo
            get_memory_info.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                wintypes.DWORD,
            ]
            get_memory_info.restype = wintypes.BOOL
            handle = kernel32.GetCurrentProcess()
            if get_memory_info(handle, ctypes.byref(pmc), pmc.cb):
                return int(pmc.PeakWorkingSetSize)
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


def run_benchmark_suite(sizes: list[int] | None = None, runs: int = 3) -> dict[str, Any]:
    if sizes is None:
        sizes = [1_000, 10_000, 50_000, 100_000, 500_000, 2_000_000]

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
        stats_cached: dict[str, Any] = {}
        for _ in range(runs):
            t0 = time.perf_counter()
            dists_cached, idxs_cached = gpu_knn(pts_torch, k, algorithm="kdtree_cached", stats=stats_cached)
            cached_knn_times.append(time.perf_counter() - t0)

        # Exactness verification
        if not torch.allclose(dists_cpu, dists_cached, atol=1e-5) or not torch.equal(
            idxs_cpu, idxs_cached
        ):
            raise AssertionError("Cached kNN distance or neighbor index mismatch!")

        gpu_knn_record = None
        cpu_sampled_knn_record = None
        cuda_input_cpu_knn_record = None
        if cuda_avail:
            query_count = size if size * size <= 40_000_000 else min(size, 512)
            query_indices_cpu = torch.linspace(0, size - 1, query_count, dtype=torch.long)
            query_indices_gpu = query_indices_cpu.cuda()
            reference_gpu = pts_torch.cuda()
            query_gpu = reference_gpu.index_select(0, query_indices_gpu)
            query_cpu = pts_torch.index_select(0, query_indices_cpu)
            oracle_distances, oracle_indices = gpu_knn(
                query_cpu, k, reference_points=pts_torch,
                query_indices=query_indices_cpu, algorithm="kdtree",
            )
            cpu_sampled_times = []
            for _ in range(runs):
                t0 = time.perf_counter()
                sampled_cpu_distances, sampled_cpu_indices = gpu_knn(
                    query_cpu, k, reference_points=pts_torch,
                    query_indices=query_indices_cpu, algorithm="kdtree",
                )
                cpu_sampled_times.append(time.perf_counter() - t0)
            cpu_sampled_exact = (
                torch.allclose(sampled_cpu_distances, oracle_distances, rtol=0, atol=0)
                and torch.equal(sampled_cpu_indices, oracle_indices)
            )
            if not cpu_sampled_exact:
                raise AssertionError("Sampled CPU kNN differs from its cKDTree oracle")
            cpu_sampled_knn_record = {
                "runs": runs,
                "query_count": query_count,
                "reference_point_count": size,
                "execution_device": "cpu",
                "median_seconds": round(float(np.median(cpu_sampled_times)), 5),
                "p95_seconds": round(float(np.percentile(cpu_sampled_times, 95)), 5),
                "exactness_verified": True,
            }
            cuda_input_cpu_times = []
            for _ in range(runs):
                t0 = time.perf_counter()
                cuda_input_cpu_distances, cuda_input_cpu_indices = gpu_knn(
                    query_gpu, k, reference_points=reference_gpu,
                    query_indices=query_indices_gpu, algorithm="kdtree",
                )
                cuda_input_cpu_times.append(time.perf_counter() - t0)
            cuda_input_cpu_exact = (
                torch.allclose(
                    cuda_input_cpu_distances.cpu(), oracle_distances, rtol=0, atol=0
                )
                and torch.equal(cuda_input_cpu_indices.cpu(), oracle_indices)
            )
            if not cuda_input_cpu_exact:
                raise AssertionError("CPU kNN on CUDA inputs differs from its cKDTree oracle")
            cuda_input_cpu_knn_record = {
                "runs": runs,
                "query_count": query_count,
                "reference_point_count": size,
                "execution_device": "cpu",
                "median_seconds": round(float(np.median(cuda_input_cpu_times)), 5),
                "p95_seconds": round(float(np.percentile(cuda_input_cpu_times, 95)), 5),
                "exactness_verified": True,
            }
            torch.cuda.reset_peak_memory_stats()
            max_comparisons = max(40_000_000, query_count * size)
            gpu_knn(
                query_gpu, k, reference_points=reference_gpu,
                query_indices=query_indices_gpu, algorithm="tiled",
                max_tiled_comparisons=max_comparisons,
            )  # Warmup
            tiled_knn_times = []
            stats_tiled: dict[str, Any] = {}
            for _ in range(runs):
                torch.cuda.synchronize()
                t0 = time.perf_counter()
                tiled_distances, tiled_indices = gpu_knn(
                    query_gpu, k, reference_points=reference_gpu,
                    query_indices=query_indices_gpu, algorithm="tiled", stats=stats_tiled,
                    max_tiled_comparisons=max_comparisons,
                )
                torch.cuda.synchronize()
                tiled_knn_times.append(time.perf_counter() - t0)
            exactness_verified = (
                torch.allclose(tiled_distances.cpu(), oracle_distances, rtol=1e-4, atol=1e-5)
                and torch.equal(tiled_indices.cpu(), oracle_indices)
            )
            if not exactness_verified:
                raise AssertionError("Tiled GPU kNN differs from cKDTree oracle")
            gpu_knn_record = {
                "runs": runs,
                "query_count": query_count,
                "reference_point_count": size,
                "median_seconds": round(float(np.median(tiled_knn_times)), 5),
                "p95_seconds": round(float(np.percentile(tiled_knn_times, 95)), 5),
                "peak_allocated_mb": round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2),
                "exactness_verified": True,
                "algorithm_used": stats_tiled.get("algorithm_used"),
                "execution_device": stats_tiled.get("execution_device"),
            }

        rss_peak_bytes = get_rss_bytes()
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
            "knn_c_kdtree_sampled_queries": cpu_sampled_knn_record,
            "knn_c_kdtree_cuda_inputs": cuda_input_cpu_knn_record,
            "knn_cached": {
                "runs": runs,
                "median_seconds": round(float(np.median(cached_knn_times)), 5),
                "p95_seconds": round(float(np.percentile(cached_knn_times, 95)), 5),
                "cache_hit": stats_cached.get("cache_hit", False),
            },
            "knn_gpu_tiled": gpu_knn_record,
            "rss_delta_mb": round((rss_after - rss_before) / (1024 * 1024), 2),
            "rss_peak_mb": round(rss_peak_bytes / (1024 * 1024), 2),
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan2CAD Performance Benchmark")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "benchmark_performance_report.json")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--sizes", type=int, nargs="+", default=[1_000, 10_000, 50_000, 100_000, 500_000, 2_000_000])
    args = parser.parse_args(argv)

    print(f"Running performance benchmark suite ({args.runs} timed runs + P95 + memory)...")
    report = run_benchmark_suite(sizes=args.sizes, runs=args.runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Benchmark report written to: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
