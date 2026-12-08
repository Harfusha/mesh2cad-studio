"""Compare CPU and CUDA representatives in multiscan registration."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np
import torch

from scan2cad_recovery.gpu_runtime import cuda_is_usable
from scan2cad_recovery.multiscan_registration import _voxel_grid_representatives

ROOT = Path(__file__).resolve().parents[1]


def measure_pair(
    points: np.ndarray,
    minimum: np.ndarray,
    diagonal: float,
    cells_per_axis: int,
    runs: int,
) -> tuple[
    Callable[[], tuple[np.ndarray, str]],
    Callable[[], tuple[np.ndarray, str]],
    list[float],
    list[float],
]:
    cpu: Callable[[], tuple[np.ndarray, str]] = lambda: _voxel_grid_representatives(
        points, minimum, diagonal, cells_per_axis, prefer_gpu=False
    )
    cuda: Callable[[], tuple[np.ndarray, str]] = lambda: _voxel_grid_representatives(
        points, minimum, diagonal, cells_per_axis, prefer_gpu=True, min_gpu_points=0
    )
    cpu()
    cuda()
    cpu_times: list[float] = []
    cuda_times: list[float] = []
    for run in range(runs):
        for sample in (cpu, cuda) if run % 2 == 0 else (cuda, cpu):
            started = time.perf_counter()
            sample()
            elapsed = time.perf_counter() - started
            (cpu_times if sample is cpu else cuda_times).append(elapsed)
    return cpu, cuda, cpu_times, cuda_times


def cold_first_call(point_count: int) -> dict[str, object]:
    rng = np.random.default_rng(20261129 + point_count)
    points = np.ascontiguousarray(
        rng.normal(size=(point_count, 3)) * np.array([70.0, 25.0, 3.0]),
        dtype=np.float64,
    )
    minimum = points.min(axis=0)
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    started = time.perf_counter()
    cpu_points, cpu_backend = _voxel_grid_representatives(
        points, minimum, diagonal, 54, prefer_gpu=False
    )
    cpu_seconds = time.perf_counter() - started
    is_initialized = cast(Callable[[], bool], getattr(torch.cuda, "is_initialized"))
    cuda_was_uninitialized = not is_initialized()
    started = time.perf_counter()
    production_points, production_backend = _voxel_grid_representatives(
        points, minimum, diagonal, 54, prefer_gpu=True
    )
    production_seconds = time.perf_counter() - started
    if production_backend == "cuda":
        cuda_points = production_points
        cuda_backend = production_backend
        cuda_seconds = production_seconds
    else:
        started = time.perf_counter()
        cuda_points, cuda_backend = _voxel_grid_representatives(
            points, minimum, diagonal, 54, prefer_gpu=True, min_gpu_points=0
        )
        cuda_seconds = time.perf_counter() - started
    return {
        "point_count": point_count,
        "input_sha256": hashlib.sha256(points.tobytes()).hexdigest(),
        "cuda_was_uninitialized": cuda_was_uninitialized,
        "cpu_backend": cpu_backend,
        "production_cold_backend": production_backend,
        "production_cold_call_seconds": production_seconds,
        "cuda_backend": cuda_backend,
        "exact_parity": bool(np.array_equal(cpu_points, cuda_points)),
        "cpu_first_call_seconds": cpu_seconds,
        "cuda_first_call_seconds": cuda_seconds,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--sizes", type=int, nargs="+", default=[250_000, 1_000_000])
    parser.add_argument("--cold-point-count", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--include-cold-start", action="store_true")
    args = parser.parse_args()
    if args.runs < 3 or not cuda_is_usable(torch):
        parser.error("Requires at least 3 runs and a usable CUDA device")
    if args.cold_point_count is not None:
        print(json.dumps(cold_first_call(args.cold_point_count)))
        return

    device = torch.cuda.current_device()
    report = {
        "schema_version": 1,
        "scenario": "multiscan registration voxel representatives, CPU vs forced CUDA kernel on a warmed context",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "cuda_device": torch.cuda.get_device_name(device),
        "runs_per_backend": args.runs,
        "warmups_per_backend": 1,
        "workloads": [],
    }
    for point_count in args.sizes:
        rng = np.random.default_rng(20261129 + point_count)
        points = np.ascontiguousarray(
            rng.normal(size=(point_count, 3)) * np.array([70.0, 25.0, 3.0]),
            dtype=np.float64,
        )
        minimum = points.min(axis=0)
        diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
        cells_per_axis = 54
        cpu, cuda, cpu_times, cuda_times = measure_pair(
            points, minimum, diagonal, cells_per_axis, args.runs
        )
        cpu_points, cpu_backend = cpu()
        cuda_points, cuda_backend = cuda()
        _, warmed_production_backend = _voxel_grid_representatives(
            points, minimum, diagonal, cells_per_axis, prefer_gpu=True
        )
        torch.cuda.reset_peak_memory_stats(device)
        cuda_points, cuda_backend = cuda()
        torch.cuda.synchronize(device)
        parity = np.array_equal(cpu_points, cuda_points)
        cpu_median = statistics.median(cpu_times)
        cuda_median = statistics.median(cuda_times)
        report["workloads"].append(
            {
                "point_count": point_count,
                "input_sha256": hashlib.sha256(points.tobytes()).hexdigest(),
                "cells_per_axis": cells_per_axis,
                "representative_count": len(cpu_points),
                "cpu_backend": cpu_backend,
                "cuda_backend": cuda_backend,
                "warmed_production_backend": warmed_production_backend,
                "parity_verified": parity,
                "differing_output_rows": int(
                    np.count_nonzero(np.any(cpu_points != cuda_points, axis=1))
                )
                if cpu_points.shape == cuda_points.shape
                else None,
                "cpu_median_seconds": cpu_median,
                "cpu_p95_seconds": float(np.percentile(cpu_times, 95)),
                "cuda_median_seconds": cuda_median,
                "cuda_p95_seconds": float(np.percentile(cuda_times, 95)),
                "speedup": cpu_median / cuda_median,
                "cuda_peak_allocated_mib": torch.cuda.max_memory_allocated(device)
                / (1024 * 1024),
            }
        )
    report["limitations"] = [
        "Synthetic anisotropic clouds; timings are warm after one CPU and CUDA call.",
        "Measures voxel representative selection only, not the full registration workflow.",
        "Cold CUDA initialization is measured separately because it can dominate a small first call.",
    ]
    if args.include_cold_start:
        cold_runs = []
        for point_count in (30_000, 1_000_000):
            completed = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--cold-point-count",
                    str(point_count),
                ],
                check=True,
                capture_output=True,
                text=True,
                cwd=ROOT,
            )
            cold_runs.append(json.loads(completed.stdout))
        report["cold_first_call_fresh_process"] = cold_runs
    output = (
        ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "multiscan-voxel-cuda-2026-11-29.json"
    )
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Evidence: {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
