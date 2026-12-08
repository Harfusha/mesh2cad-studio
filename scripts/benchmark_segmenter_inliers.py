"""Compare RANSAC inlier selection with the previous eager index allocation."""

from __future__ import annotations

import argparse
import inspect
import json
import platform
import statistics
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias, cast

import numpy as np

import scan2cad_recovery.geometric_segmenter as module
from scan2cad_recovery import rust_geometry


FitResult: TypeAlias = tuple[np.ndarray, np.ndarray | dict[str, Any]]
FitFunction: TypeAlias = Callable[
    [module.GeometricPointSegmenter, np.ndarray, np.random.Generator], FitResult
]


def fit_variants(kind: str) -> tuple[FitFunction, FitFunction]:
    method = getattr(module.GeometricPointSegmenter, f"_fit_{kind}_ransac")
    source = textwrap.dedent(inspect.getsource(method))
    indent = "        " if kind == "plane" else "            "
    distances = "dists" if kind == "plane" else "dists_2d"
    current = (
        f"mask = {distances} <= self.distance_threshold\n"
        f"{indent}if np.count_nonzero(mask) > len(best_inliers):\n"
        f"{indent}    best_inliers = np.flatnonzero(mask)"
    )
    previous = (
        f"inliers = np.where({distances} <= self.distance_threshold)[0]\n"
        f"{indent}if len(inliers) > len(best_inliers):\n"
        f"{indent}    best_inliers = inliers"
    )
    marker, replacement = (
        (current, previous) if kind == "plane" else (previous, current)
    )
    if source.count(marker) != 1:
        raise RuntimeError("RANSAC implementation changed; update benchmark")
    namespace = dict(vars(module))
    exec(
        compile(source.replace(marker, replacement), module.__file__, "exec"), namespace
    )
    variant = cast(FitFunction, namespace[f"_fit_{kind}_ransac"])
    return (variant, method) if kind == "plane" else (method, variant)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=31)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rust_geometry._get_rust_lib = lambda: None
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    rng = np.random.default_rng(42)
    segmenter = module.GeometricPointSegmenter(distance_threshold_mm=0.05)
    cases: dict[str, object] = {}
    for kind in ("plane", "cylinder"):
        before, after = fit_variants(kind)
        for count in (250, 1_000, 10_000):
            if kind == "plane":
                points = rng.normal(size=(count, 3))
                points[:, 2] *= 0.05
            else:
                angles = rng.uniform(0, 2 * np.pi, count)
                points = np.column_stack(
                    (
                        10 * np.cos(angles),
                        10 * np.sin(angles),
                        rng.uniform(-20, 20, count),
                    )
                )
            samples: list[list[float]] = [[], []]
            for iteration in range(args.repeats):
                results: list[FitResult | None] = [None, None]
                for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                    state = np.random.default_rng(1000 + iteration)
                    start = time.perf_counter()
                    results[index] = (before, after)[index](segmenter, points, state)
                    samples[index].append((time.perf_counter() - start) * 1000)
                left, right = results
                if left is None or right is None:
                    raise RuntimeError("Both RANSAC variants must produce results")
                if not np.array_equal(left[0], right[0]):
                    raise AssertionError("Inlier selection changed")
                if isinstance(left[1], dict) and isinstance(right[1], dict):
                    equal = left[1] == right[1]
                elif isinstance(left[1], np.ndarray) and isinstance(
                    right[1], np.ndarray
                ):
                    equal = np.array_equal(left[1], right[1])
                else:
                    raise TypeError("RANSAC parameter result types do not match")
                if not equal:
                    raise AssertionError("Primitive parameters changed")
            baseline, candidate = map(statistics.median, samples)
            cases[f"{kind}-{count}"] = {
                "baseline_ms": samples[0],
                "current_ms": samples[1],
                "median_speedup": baseline / candidate,
                "exact_parity": True,
            }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
