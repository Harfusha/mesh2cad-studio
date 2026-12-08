from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery import mesh_sections, rust_geometry


def _measure(points: np.ndarray, segments: np.ndarray, repeats: int) -> dict[str, Any]:
    native = rust_geometry.point_segment_distances_2d_rust
    rust = native(points, segments)
    if rust is None:
        raise RuntimeError("Rust 2D point-to-segment kernel is unavailable")

    rust_geometry.point_segment_distances_2d_rust = lambda *_: None
    try:
        aabb = mesh_sections._sampled_distances(points, segments, 20_000_000)
    finally:
        rust_geometry.point_segment_distances_2d_rust = native
    np.testing.assert_array_equal(aabb, rust)

    timings: dict[str, list[float]] = {"aabb": [], "rust": []}
    for _ in range(2):
        mesh_sections._sampled_distances(points, segments, 20_000_000)
        native(points, segments)
    for repeat in range(repeats):
        order = ("aabb", "rust") if repeat % 2 == 0 else ("rust", "aabb")
        for backend in order:
            if backend == "aabb":
                rust_geometry.point_segment_distances_2d_rust = lambda *_: None
            else:
                rust_geometry.point_segment_distances_2d_rust = native
            start = time.perf_counter()
            result = mesh_sections._sampled_distances(points, segments, 20_000_000)
            timings[backend].append(time.perf_counter() - start)
            np.testing.assert_array_equal(result, rust)
    rust_geometry.point_segment_distances_2d_rust = native
    aabb_median = statistics.median(timings["aabb"])
    rust_median = statistics.median(timings["rust"])
    return {
        "points": len(points),
        "segments": len(segments),
        "pair_evaluations": len(points) * len(segments),
        "seconds": timings,
        "median_seconds": {"aabb": aabb_median, "rust": rust_median},
        "aabb_to_rust_speedup": aabb_median / rust_median,
        "exact_result_parity": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dll",
        type=Path,
        default=Path(
            "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
        ),
    )
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--include-large-pairs", action="store_true")
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: dll
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_point_segment_distances_2d"):
        raise RuntimeError(f"DLL does not expose 2D point-to-segment minima: {dll}")

    rng = np.random.default_rng(20261130)
    results = []
    workloads = [(128, 32), (256, 64), (512, 128), (1024, 64)]
    if args.include_large_pairs:
        workloads.extend(((2048, 128), (5000, 500), (10000, 500)))
    for point_count, segment_count in workloads:
        points = rng.random((point_count, 2))
        segments = rng.random((segment_count, 2, 2))
        results.append(_measure(points, segments, args.repeats))
    print(
        json.dumps(
            {"dll": str(dll), "repeats": args.repeats, "results": results}, indent=2
        )
    )


if __name__ == "__main__":
    main()
