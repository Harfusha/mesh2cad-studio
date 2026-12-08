"""Compare complete segmenter runs with scalar and NumPy plane cross products."""

from __future__ import annotations

import argparse
import inspect
import json
import platform
import statistics
import textwrap
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

import scan2cad_recovery.geometric_segmenter as module
from scan2cad_recovery import rust_geometry


PlaneFit = Callable[
    [module.GeometricPointSegmenter, np.ndarray, np.random.Generator],
    tuple[np.ndarray, np.ndarray],
]


def previous_plane_fit() -> PlaneFit:
    source = textwrap.dedent(
        inspect.getsource(module.GeometricPointSegmenter._fit_plane_ransac)
    )
    start = source.index("norm = np.array(\n")
    end = source.index("\n        norm_len =", start)
    namespace: dict[str, Any] = dict(vars(module))
    exec(
        compile(
            source[:start] + "norm = np.cross(v1, v2)" + source[end:],
            module.__file__,
            "exec",
        ),
        namespace,
    )
    return cast(PlaneFit, namespace["_fit_plane_ransac"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rust_geometry._get_rust_lib = lambda: None
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    baseline = previous_plane_fit()
    rng = np.random.default_rng(42)
    cases: dict[str, dict[str, object]] = {}
    for count in (250, 1_000, 5_000):
        points = rng.uniform(-50, 50, (count, 3))
        points[:, 2] *= 0.001
        segmenter = module.GeometricPointSegmenter(
            distance_threshold_mm=0.1, min_inliers=20
        )
        current = segmenter._fit_plane_ransac
        samples: list[list[float]] = [[], []]
        reference: dict[str, Any] | None = None
        for iteration in range(args.repeats):
            for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                setattr(
                    segmenter,
                    "_fit_plane_ransac",
                    types.MethodType(baseline, segmenter) if index == 0 else current,
                )
                start = time.perf_counter()
                result = segmenter.segment(points)
                samples[index].append((time.perf_counter() - start) * 1000)
                if reference is None:
                    reference = result
                if result != reference:
                    raise AssertionError("Segmentation output differs")
        before, after = map(statistics.median, samples)
        cases[str(count)] = {
            "baseline_ms": samples[0],
            "current_ms": samples[1],
            "median_speedup": before / after,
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
