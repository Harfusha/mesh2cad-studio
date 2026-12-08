"""Compare complete LOD pyramids with and without shared feature analysis."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import time
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery import rust_geometry
import scan2cad_recovery.viewer_preview as preview


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    dll_hash = None
    if args.dll:
        dll = args.dll.resolve(strict=True)
        rust_geometry._find_rust_library = lambda: dll
        rust_geometry._RUST_LIB = None
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_neighbor_centroid_deltas"):
            raise RuntimeError("Native centroid export unavailable")
        dll_hash = hashlib.sha256(dll.read_bytes()).hexdigest()
    else:
        rust_geometry._get_rust_lib = lambda: None
    original = preview.sample_point_cloud_feature_aware

    def uncached(points: np.ndarray, *items: Any, **kwargs: Any) -> dict[str, Any]:
        kwargs.pop("_analysis_cache", None)
        return original(points, *items, **kwargs)

    generator = np.random.default_rng(42)
    cases = {}
    try:
        for count, roi in (
            (10_000, None),
            (100_000, None),
            (100_000, {"min": [-0.8] * 3, "max": [0.8] * 3}),
        ):
            points = generator.normal(size=(count, 3))
            timings: list[list[float]] = [[], []]
            expected = None
            for iteration in range(args.repeats):
                for mode in (0, 1) if iteration % 2 == 0 else (1, 0):
                    preview.sample_point_cloud_feature_aware = (
                        uncached if mode == 0 else original
                    )
                    start = time.perf_counter()
                    result = preview.build_lod_pyramid(points, roi_box=roi)
                    timings[mode].append((time.perf_counter() - start) * 1000)
                    if expected is None:
                        expected = result
                    if result != expected:
                        raise AssertionError("LOD pyramid parity failed")
            before, after = map(statistics.median, timings)
            cases[f"{count}-{'roi' if roi else 'full'}"] = {
                "baseline_ms": timings[0],
                "current_ms": timings[1],
                "median_speedup": before / after,
                "exact_parity": True,
            }
    finally:
        preview.sample_point_cloud_feature_aware = original
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "dll_sha256": dll_hash,
        "limitations": "synthetic clouds and one host; no device or installed UI",
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
