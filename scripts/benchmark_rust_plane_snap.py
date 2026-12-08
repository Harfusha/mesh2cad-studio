"""Compare complete primitive snapping with Rust and NumPy plane scoring."""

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
from scan2cad_recovery.auto_cleaning import snap_points_to_cad_primitives
from scan2cad_recovery.importers import load_scan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_plane_scores_guarded"):
        raise RuntimeError("Guarded plane-score export unavailable")
    original_score = rust_geometry.plane_scores_guarded_rust
    calls: list[bool] = []

    def observe(
        points: np.ndarray, planes: np.ndarray, threshold: float
    ) -> np.ndarray | None:
        result = original_score(points, planes, threshold)
        if result is None:
            raise RuntimeError("Native score unavailable")
        calls.append(True)
        return result

    rust_geometry.plane_scores_guarded_rust = observe
    rng = np.random.default_rng(42)
    synthetic = rng.uniform(-20, 20, (10_000, 3))
    synthetic[:, 2] = 5.0 + rng.normal(0, 0.05, len(synthetic))
    root = Path(__file__).resolve().parents[1] / "fixtures/real_scans"
    cases: dict[str, dict[str, object]] = {}
    for name in ("synthetic-plane", "featuretype.stl", "bunny.ply"):
        if name == "synthetic-plane":
            points = synthetic
            source_hash = None
        else:
            path = root / name
            cloud = load_scan(path, path.suffix[1:])
            points = cloud[np.linspace(0, len(cloud) - 1, 10_000, dtype=int)]
            source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        original = points.copy()
        timings: list[list[float]] = [[], []]
        expected: tuple[np.ndarray, dict[str, Any]] | None = None
        before_calls = len(calls)
        for iteration in range(args.repeats):
            for mode in (0, 1) if iteration % 2 == 0 else (1, 0):
                rust_geometry._get_rust_lib = (
                    (lambda: None) if mode == 0 else (lambda: lib)
                )
                start = time.perf_counter()
                result = snap_points_to_cad_primitives(
                    points, distance_threshold_mm=0.2
                )
                timings[mode].append((time.perf_counter() - start) * 1000)
                if expected is None:
                    expected = result
                if (
                    not np.array_equal(result[0], expected[0])
                    or result[1] != expected[1]
                    or not np.array_equal(points, original)
                ):
                    raise AssertionError(f"Primitive snapping parity failed: {name}")
        if len(calls) == before_calls:
            raise AssertionError(f"Native plane scoring was not called: {name}")
        if expected is None:
            raise AssertionError(f"No primitive snapping runs were measured: {name}")
        baseline, native = map(statistics.median, timings)
        cases[name] = {
            "source_sha256": source_hash,
            "point_count": len(points),
            "baseline_ms": timings[0],
            "rust_ms": timings[1],
            "median_speedup": baseline / native,
            "native_calls": len(calls) - before_calls,
            "metrics": expected[1],
            "exact_parity": True,
        }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "repeats": args.repeats,
        "limitations": "warm candidate DLL; synthetic plane and evenly sampled bundled fixtures",
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
