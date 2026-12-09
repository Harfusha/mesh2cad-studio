"""Compare complete pairwise registration with CPU and warmed CUDA sampling."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np
import torch

import scan2cad_recovery.multiscan_registration as registration
from scan2cad_recovery.gpu_runtime import cuda_is_usable

ROOT = Path(__file__).resolve().parents[1]


def align(reference: np.ndarray, moving: np.ndarray, use_cuda: bool) -> dict[str, Any]:
    original = registration._voxel_grid_representatives

    def sample(
        points: np.ndarray,
        minimum: np.ndarray,
        diagonal: float,
        cells_per_axis: int,
        **_kwargs: Any,
    ) -> tuple[np.ndarray, str]:
        return original(
            points,
            minimum,
            diagonal,
            cells_per_axis,
            prefer_gpu=use_cuda,
            min_gpu_points=0 if use_cuda else 1_000_000_000,
        )

    registration._voxel_grid_representatives = sample
    try:
        return registration.propose_pairwise_alignment(reference, moving)
    finally:
        registration._voxel_grid_representatives = original


def measure(
    reference: np.ndarray, moving: np.ndarray, runs: int
) -> dict[str, Any]:
    cpu: Callable[[], dict[str, Any]] = lambda: align(reference, moving, False)
    cuda: Callable[[], dict[str, Any]] = lambda: align(reference, moving, True)
    cpu()
    cuda()
    cpu_times: list[float] = []
    cuda_times: list[float] = []
    for run in range(runs):
        for solve in (cpu, cuda) if run % 2 == 0 else (cuda, cpu):
            started = time.perf_counter()
            solve()
            elapsed = time.perf_counter() - started
            (cpu_times if solve is cpu else cuda_times).append(elapsed)
    cpu_result = cpu()
    cuda_result = cuda()
    if cpu_result.keys() != cuda_result.keys():
        raise AssertionError("Registration results have different fields")
    for key in cpu_result:
        left, right = cpu_result[key], cuda_result[key]
        if key == "matrix":
            if left is None or right is None:
                if left is not right:
                    raise AssertionError("CPU/CUDA matrix nullability differs")
            elif not np.array_equal(np.asarray(left), np.asarray(right)):
                raise AssertionError("CPU/CUDA transform matrices differ")
        elif left != right:
            raise AssertionError(f"CPU/CUDA registration field differs: {key}")
    cpu_median = statistics.median(cpu_times)
    cuda_median = statistics.median(cuda_times)
    return {
        "point_count_per_scan": len(reference),
        "status": cpu_result["status"],
        "parity_verified": True,
        "cpu_median_seconds": cpu_median,
        "cpu_p95_seconds": float(np.percentile(cpu_times, 95)),
        "cuda_median_seconds": cuda_median,
        "cuda_p95_seconds": float(np.percentile(cuda_times, 95)),
        "speedup": cpu_median / cuda_median,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--sizes", type=int, nargs="+", default=[30_000, 250_000])
    args = parser.parse_args()
    if args.runs < 3 or not cuda_is_usable(torch):
        parser.error("Requires at least 3 runs and a usable CUDA device")
    cast(Callable[[], None], torch.cuda.init)()
    rng = np.random.default_rng(20261129)
    base = rng.normal(size=(max(args.sizes), 3)) * np.array([22.0, 9.0, 4.0])
    base[: len(base) // 5] += [13.0, -4.0, 2.0]
    base[len(base) // 5 : len(base) // 3] += [-7.0, 3.0, -1.0]
    ax, ay, az = np.deg2rad([19.0, -31.0, 67.0])
    rx = np.array(
        [[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]]
    )
    ry = np.array(
        [[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]]
    )
    rz = np.array(
        [[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]]
    )
    rotation = rz @ ry @ rx
    translation = np.array([34.0, -17.0, 8.5])
    results = []
    for size in args.sizes:
        reference = np.ascontiguousarray(base[:size])
        moving = np.ascontiguousarray((reference - translation) @ rotation)
        results.append(measure(reference, moving, args.runs))
    report = {
        "schema_version": 1,
        "scenario": "complete pairwise registration on rigidly transformed asymmetric scans",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "cuda_device": torch.cuda.get_device_name(torch.cuda.current_device()),
        "runs_per_backend": args.runs,
        "warmups_per_backend": 1,
        "workloads": results,
        "limitations": [
            "Synthetic asymmetric transformed scans; this is complete registration, not real-scan acceptance.",
            "CUDA context is initialized before timing to measure warm dispatch; cold initialization is in multiscan-voxel-cuda evidence.",
        ],
    }
    output = (
        ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "multiscan-registration-cuda-2026-11-29.json"
    )
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Evidence: {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
