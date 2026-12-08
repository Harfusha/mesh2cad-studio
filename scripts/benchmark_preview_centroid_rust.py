"""Compare complete preview sampling with and without Rust centroid offsets."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.viewer_preview import sample_point_cloud_feature_aware


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_neighbor_centroid_deltas"):
        raise RuntimeError("Native centroid export unavailable")
    native = rust_geometry.neighbor_centroid_deltas_rust
    calls: list[bool] = []

    def observe(points: np.ndarray, neighbors: np.ndarray) -> np.ndarray | None:
        result = native(points, neighbors)
        calls.append(result is not None)
        return result

    generator = np.random.default_rng(42)
    cases: dict[str, dict[str, Any]] = {}
    for count, extent in (
        (10_000, 0.8),
        (100_000, 0.8),
        (300_000, 0.8),
        (100_000, 10.0),
    ):
        points = generator.normal(size=(count, 3))
        roi = {"min": [-extent] * 3, "max": [extent] * 3}
        timings: list[list[float]] = [[], []]
        reference = None
        initial_calls = len(calls)
        for iteration in range(args.repeats):
            for mode in (0, 1) if iteration % 2 == 0 else (1, 0):
                rust_geometry.neighbor_centroid_deltas_rust = (
                    (lambda *a: None) if mode == 0 else observe
                )
                start = time.perf_counter()
                result = sample_point_cloud_feature_aware(
                    points, max_points=5_000, roi_box=roi
                )
                timings[mode].append((time.perf_counter() - start) * 1000)
                if reference is None:
                    reference = result
                if result != reference:
                    raise AssertionError("Preview parity failed")
        if len(calls) - initial_calls != args.repeats or not all(calls[initial_calls:]):
            raise AssertionError("Native centroid dispatch failed")
        peaks = []
        for mode in (0, 1):
            rust_geometry.neighbor_centroid_deltas_rust = (
                (lambda *a: None) if mode == 0 else observe
            )
            tracemalloc.start()
            result = sample_point_cloud_feature_aware(
                points, max_points=5_000, roi_box=roi
            )
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            if result != reference:
                raise AssertionError("Traced preview parity failed")
            peaks.append(peak)
        before, after = map(statistics.median, timings)
        cases[f"{count}-{extent}"] = {
            "baseline_ms": timings[0],
            "rust_ms": timings[1],
            "median_speedup": before / after,
            "traced_peak_bytes": {"baseline": peaks[0], "rust": peaks[1]},
            "exact_parity": True,
        }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "repeats": args.repeats,
        "limitations": "synthetic clouds, warm DLL; tracemalloc excludes untracked native allocations",
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
