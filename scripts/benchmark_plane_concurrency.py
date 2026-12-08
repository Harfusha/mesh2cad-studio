"""Compare concurrent complete segmentations with guarded Rust and NumPy."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter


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
    if lib is None or not hasattr(lib, "s2c_rust_plane_scores_guarded"):
        raise RuntimeError("Guarded plane-score export unavailable")
    generator = np.random.default_rng(914)
    clouds: list[np.ndarray] = []
    for scale in (0.01, 0.05, 0.2, 1.0):
        points = generator.normal(size=(10_000, 3))
        points[:, 2] *= scale
        clouds.append(points)
    indices = [i % len(clouds) for i in range(16)]
    lock = threading.Lock()
    native_calls: list[bool] = []
    original = rust_geometry.plane_scores_guarded_rust

    def observe(
        points: np.ndarray, planes: np.ndarray, threshold: float
    ) -> np.ndarray | None:
        result = original(points, planes, threshold)
        with lock:
            native_calls.append(result is not None)
        return result

    rust_geometry.plane_scores_guarded_rust = observe

    def run(index: int) -> dict[str, Any]:
        return GeometricPointSegmenter(distance_threshold_mm=0.05).segment(
            clouds[index]
        )

    rust_geometry._get_rust_lib = lambda: None
    expected = [run(i) for i in indices]
    timings: list[list[float]] = [[], []]
    for iteration in range(args.repeats):
        for mode in (0, 1) if iteration % 2 == 0 else (1, 0):
            rust_geometry._get_rust_lib = (lambda: None) if mode == 0 else (lambda: lib)
            calls_before = len(native_calls)
            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as executor:
                result = list(executor.map(run, indices))
            timings[mode].append((time.perf_counter() - start) * 1000)
            if result != expected or (
                mode == 1
                and (
                    len(native_calls) - calls_before < len(indices)
                    or not all(native_calls[calls_before:])
                )
            ):
                raise AssertionError(
                    "Concurrent segmentation parity or dispatch failed"
                )
    before, after = map(statistics.median, timings)
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "repeats": args.repeats,
        "workers": 4,
        "tasks": len(indices),
        "baseline_ms": timings[0],
        "rust_ms": timings[1],
        "median_speedup": before / after,
        "native_calls": len(native_calls),
        "exact_parity": True,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
