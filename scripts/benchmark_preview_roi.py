"""Compare complete ROI previews with sorted array versus set-based ROI indices."""

from __future__ import annotations

import argparse
import inspect
import json
import platform
import statistics
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

import scan2cad_recovery.viewer_preview as preview


def previous_sampler() -> Callable[..., dict[str, Any]]:
    source = inspect.getsource(preview.sample_point_cloud_feature_aware)
    replacements = {
        "roi_indices = np.empty(0, dtype=np.int64)": "roi_indices = set()",
        "roi_indices = np.flatnonzero(in_roi)": "roi_indices = set(int(i) for i in np.flatnonzero(in_roi))",
        "if roi_indices.size:": "if roi_indices:",
        "roi_arr = roi_indices": "roi_arr = np.array(sorted(list(roi_indices)), dtype=np.int64)",
        "if roi_applied and roi_indices.size:": "if roi_applied and roi_indices:",
        "roi_candidates = roi_indices": "roi_candidates = sorted(list(roi_indices))",
    }
    for current, previous in replacements.items():
        if source.count(current) != 1:
            raise RuntimeError("ROI implementation changed; update benchmark baseline")
        source = source.replace(current, previous)
    namespace = dict(vars(preview))
    exec(compile(source, preview.__file__, "exec"), namespace)
    return cast(Callable[..., dict[str, Any]], namespace["sample_point_cloud_feature_aware"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    baseline = previous_sampler()
    current = preview.sample_point_cloud_feature_aware
    generator = np.random.default_rng(42)
    cases = {}
    for count, extent in ((1000, 0.8), (100_000, 0.8), (300_000, 0.8), (100_000, 10.0)):
        points = generator.normal(size=(count, 3))
        roi = {"min": [-extent] * 3, "max": [extent] * 3}
        timings: list[list[float]] = [[], []]
        reference = None
        for iteration in range(args.repeats):
            for mode in (0, 1) if iteration % 2 == 0 else (1, 0):
                start = time.perf_counter()
                result = (baseline, current)[mode](
                    points, max_points=5_000, roi_box=roi
                )
                timings[mode].append((time.perf_counter() - start) * 1000)
                if reference is None:
                    reference = result
                if result != reference:
                    raise AssertionError("ROI preview parity failed")
        peaks = []
        for method in (baseline, current):
            tracemalloc.start()
            result = method(points, max_points=5_000, roi_box=roi)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            if result != reference:
                raise AssertionError("ROI preview parity failed under tracing")
            peaks.append(peak)
        before, after = map(statistics.median, timings)
        cases[f"{count}-{extent}"] = {
            "baseline_ms": timings[0],
            "current_ms": timings[1],
            "median_speedup": before / after,
            "traced_peak_bytes": {"baseline": peaks[0], "current": peaks[1]},
            "exact_parity": True,
        }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "limitations": "synthetic clouds, warm process; tracemalloc excludes untracked native allocations",
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
