"""Compare a guarded Rust plane-score candidate on bundled scan fixtures."""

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
from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter
from scan2cad_recovery.importers import load_scan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=9)
    parser.add_argument("--max-points", type=int, default=10_000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1 or args.max_points < 1:
        parser.error("--repeats and --max-points must be positive")
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_plane_scores_guarded"):
        raise RuntimeError("Checked Rust plane-score export unavailable")
    calls: list[int] = []

    original_score = rust_geometry.plane_scores_guarded_rust

    def observe_score(
        points: np.ndarray, planes: np.ndarray, threshold: float
    ) -> np.ndarray | None:
        result = original_score(points, planes, threshold)
        if result is None:
            raise RuntimeError("Native bridge rejected input")
        calls.append(len(planes))
        return result

    rust_geometry.plane_scores_guarded_rust = observe_score

    root = Path(__file__).resolve().parents[1] / "fixtures/real_scans"
    cases: dict[str, dict[str, Any]] = {}
    for name in ("featuretype.stl", "bunny.ply", "fandisk.ply"):
        path = root / name
        cloud = load_scan(path, path.suffix[1:])
        points = cloud[
            np.linspace(0, len(cloud) - 1, min(len(cloud), args.max_points), dtype=int)
        ]
        segmenter = GeometricPointSegmenter(distance_threshold_mm=0.05)
        timings: list[list[float]] = [[], []]
        expected = None
        initial_calls = len(calls)
        for i in range(args.repeats):
            for index in (0, 1) if i % 2 == 0 else (1, 0):
                rust_geometry._get_rust_lib = (
                    (lambda: None) if index == 0 else (lambda: lib)
                )
                start = time.perf_counter()
                result = segmenter.segment(points)
                timings[index].append((time.perf_counter() - start) * 1000)
                if expected is None:
                    expected = result
                if result != expected:
                    raise AssertionError(f"Segmentation parity failed: {name}")
        if len(points) >= 10_000 and len(calls) == initial_calls:
            raise AssertionError(f"Rust scorer was not called: {name}")
        before, after = map(statistics.median, timings)
        cases[name] = {
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "point_count": len(points),
            "baseline_ms": timings[0],
            "rust_ms": timings[1],
            "median_speedup": before / after,
            "native_calls": len(calls) - initial_calls,
            "exact_parity": True,
        }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "repeats": args.repeats,
        "limitations": "evenly sampled bundled fixtures, warm DLL, single host; not physical scan acceptance",
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
