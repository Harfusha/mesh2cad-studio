"""Compare RANSAC inlier selection with the previous eager index allocation."""

from __future__ import annotations

import argparse
import inspect
import json
import platform
import statistics
import textwrap
import time
from pathlib import Path

import numpy as np

import scan2cad_recovery.geometric_segmenter as module
from scan2cad_recovery import rust_geometry


def fit_variants(kind):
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
    variant = namespace[f"_fit_{kind}_ransac"]
    return (variant, method) if kind == "plane" else (method, variant)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=31)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rust_geometry._get_rust_lib = lambda: None
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    rng = np.random.default_rng(42)
    segmenter = module.GeometricPointSegmenter(distance_threshold_mm=0.05)
    cases = {}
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
            samples = [[], []]
            for iteration in range(args.repeats):
                results = [None, None]
                for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                    state = np.random.default_rng(1000 + iteration)
                    start = time.perf_counter()
                    results[index] = (before, after)[index](segmenter, points, state)
                    samples[index].append((time.perf_counter() - start) * 1000)
                if not np.array_equal(results[0][0], results[1][0]):
                    raise AssertionError("Inlier selection changed")
                if kind == "plane":
                    equal = np.array_equal(results[0][1], results[1][1])
                else:
                    equal = results[0][1] == results[1][1]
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
