"""Compare the registration sampler with the production Rust dispatch."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from scan2cad_recovery.multiscan_registration import _farthest_point_sample
from scan2cad_recovery.rust_geometry import (
    farthest_point_sample_indices_rust,
    rust_version,
)

ROOT = Path(__file__).resolve().parents[1]


def python_sample(points: np.ndarray, count: int) -> np.ndarray:
    center = np.mean(points, axis=0)
    nearest_sq = np.einsum("ij,ij->i", points - center, points - center)
    selected = np.empty(count, dtype=np.int64)
    current = int(np.argmax(nearest_sq))
    for index in range(count):
        selected[index] = current
        delta = points - points[current]
        nearest_sq = np.minimum(nearest_sq, np.einsum("ij,ij->i", delta, delta))
        current = int(np.argmax(nearest_sq))
    return points[selected]


def measure_pair(
    reference: Callable[[], np.ndarray],
    candidate: Callable[[], np.ndarray],
    runs: int,
) -> tuple[list[float], list[float]]:
    reference()
    candidate()
    reference_times: list[float] = []
    candidate_times: list[float] = []
    for run in range(runs):
        order = (reference, candidate) if run % 2 == 0 else (candidate, reference)
        for solve in order:
            started = time.perf_counter()
            solve()
            elapsed = time.perf_counter() - started
            (reference_times if solve is reference else candidate_times).append(elapsed)
    return reference_times, candidate_times


def workloads() -> dict[str, np.ndarray]:
    dense_x, dense_y = np.meshgrid(
        np.linspace(0.0, 10.0, 30), np.linspace(0.0, 10.0, 30)
    )
    dense_patch = np.column_stack(
        (dense_x.ravel(), dense_y.ravel(), np.zeros(dense_x.size))
    )
    broad_x, broad_y = np.meshgrid(
        np.linspace(0.0, 100.0, 30), np.linspace(20.0, 120.0, 30)
    )
    broad_patch = np.column_stack(
        (broad_x.ravel(), broad_y.ravel(), np.zeros(broad_x.size))
    )
    rng = np.random.default_rng(20261129)
    return {
        "existing_registration_coverage_test_1800_points": np.unique(
            np.vstack((dense_patch, broad_patch)), axis=0
        ),
        "jittered_scan_points_2400": np.unique(
            rng.normal(size=(2400, 3)) * np.array([22.0, 9.0, 4.0]), axis=0
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("--runs must be at least 3")

    result = {
        "schema_version": 1,
        "scenario": "multiscan registration farthest-point cap, exact production dispatch vs NumPy fallback",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "rust_engine": rust_version(),
        "runs_per_implementation": args.runs,
        "warmups_per_implementation": 1,
        "count": 1200,
        "workloads": {},
    }

    for name, points in workloads().items():
        rust_indices = farthest_point_sample_indices_rust(points, 1200)
        if rust_indices is None:
            raise RuntimeError("The compiled Rust farthest-point ABI is unavailable")
        expected = python_sample(points, 1200)
        actual = _farthest_point_sample(points, 1200)
        if not np.array_equal(actual, expected):
            raise AssertionError(
                f"Production/Rust sampler differs from NumPy for {name}"
            )

        reference = lambda points=points: python_sample(points, 1200)
        candidate = lambda points=points: _farthest_point_sample(points, 1200)
        reference_times, candidate_times = measure_pair(reference, candidate, args.runs)
        result["workloads"][name] = {
            "point_count": len(points),
            "input_sha256": hashlib.sha256(points.tobytes()).hexdigest(),
            "parity_verified": True,
            "selected_point_count": len(actual),
            "numpy_fallback": {
                "median_seconds": statistics.median(reference_times),
                "p95_seconds": float(np.percentile(reference_times, 95)),
            },
            "rust_production_dispatch": {
                "median_seconds": statistics.median(candidate_times),
                "p95_seconds": float(np.percentile(candidate_times, 95)),
            },
            "speedup": statistics.median(reference_times)
            / statistics.median(candidate_times),
        }

    result["limitations"] = [
        "This is a sampler microbenchmark on a current registration unit-test workload and a deterministic point cloud.",
        "It does not measure full scan registration or imply end-to-end pipeline speedup.",
    ]
    output = (
        ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "farthest-point-rust-2026-11-29.json"
    )
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"Evidence: {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
