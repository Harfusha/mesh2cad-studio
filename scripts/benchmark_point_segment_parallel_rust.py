from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import platform
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np


def _load(path: Path) -> tuple[ctypes.CDLL, Any]:
    library = ctypes.CDLL(str(path))
    function = library.s2c_rust_point_segment_distances_2d
    function.argtypes = [
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_double),
    ]
    function.restype = ctypes.c_int
    return library, function


def _run(function: Any, points: np.ndarray, segments: np.ndarray) -> np.ndarray:
    distances = np.empty(len(points), dtype=np.float64)
    result = function(
        points.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ctypes.c_int(points.size),
        segments.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ctypes.c_int(segments.size),
        distances.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
    )
    if result != 0:
        raise RuntimeError(f"Rust geometry FFI returned {result}")
    return distances


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-dll", type=Path, required=True)
    parser.add_argument("--candidate-dll", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 3:
        parser.error("repeats must be at least 3")

    baseline_path = args.baseline_dll.resolve(strict=True)
    candidate_path = args.candidate_dll.resolve(strict=True)
    libraries = [_load(baseline_path), _load(candidate_path)]
    rng = np.random.default_rng(20261130)
    results: list[dict[str, Any]] = []
    for query_count, segment_count in (
        (512, 128),
        (1024, 64),
        (2048, 128),
        (5000, 500),
        (10000, 500),
    ):
        points = np.ascontiguousarray(rng.random((query_count, 2)))
        segments = np.ascontiguousarray(rng.random((segment_count, 2, 2)))
        expected = _run(libraries[0][1], points, segments)
        actual = _run(libraries[1][1], points, segments)
        np.testing.assert_array_equal(actual, expected)

        timings: list[list[float]] = [[], []]
        for repeat in range(args.repeats):
            order = (0, 1) if repeat % 2 == 0 else (1, 0)
            for implementation in order:
                started = time.perf_counter()
                measured = _run(libraries[implementation][1], points, segments)
                timings[implementation].append((time.perf_counter() - started) * 1000)
                np.testing.assert_array_equal(measured, expected)

        baseline_median = statistics.median(timings[0])
        candidate_median = statistics.median(timings[1])
        results.append(
            {
                "queries": query_count,
                "segments": segment_count,
                "pairs": query_count * segment_count,
                "baseline_median_ms": baseline_median,
                "candidate_median_ms": candidate_median,
                "speedup": baseline_median / candidate_median,
                "baseline_times_ms": timings[0],
                "candidate_times_ms": timings[1],
                "exact_parity": True,
            }
        )

    report = {
        "schema_version": 1,
        "benchmark": "Rust exact point-to-segment FFI; serial baseline vs capped parallel candidate",
        "runtime": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "repeats": args.repeats,
        "baseline_dll": str(baseline_path),
        "baseline_sha256": hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
        "candidate_dll": str(candidate_path),
        "candidate_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "results": [
                    {
                        "pairs": item["pairs"],
                        "speedup": round(item["speedup"], 3),
                        "exact_parity": item["exact_parity"],
                    }
                    for item in results
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
