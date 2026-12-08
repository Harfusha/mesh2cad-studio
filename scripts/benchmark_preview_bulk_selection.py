"""Compare complete feature-aware previews before and after bulk-mask selection."""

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
    current = (
        "if n < 200_000:\n"
        "            bulk_candidates = sorted(list(set(range(n)) - selected_indices))\n"
        "        else:\n"
        "            available = np.ones(n, dtype=bool)\n"
        "            available[np.fromiter(selected_indices, dtype=np.intp)] = False\n"
        "            bulk_candidates = np.flatnonzero(available)\n"
        "        if len(bulk_candidates):"
    )
    previous = (
        "bulk_candidates = sorted(list(set(range(n)) - selected_indices))\n"
        "        if bulk_candidates:"
    )
    if source.count(current) != 1:
        raise RuntimeError("Preview sampler changed; update benchmark baseline")
    namespace = dict(vars(preview))
    exec(
        compile(source.replace(current, previous), preview.__file__, "exec"), namespace
    )
    return cast(Callable[..., dict[str, Any]], namespace["sample_point_cloud_feature_aware"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=9)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    baseline = previous_sampler()
    current = preview.sample_point_cloud_feature_aware
    generator = np.random.default_rng(20261202)
    cases = {}
    for n in (10_000, 100_000, 500_000, 1_000_000):
        points = generator.normal(size=(n, 3))
        samples: list[list[float]] = [[], []]
        expected = None
        for iteration in range(args.repeats):
            for mode in (0, 1) if iteration % 2 == 0 else (1, 0):
                start = time.perf_counter()
                result = (baseline, current)[mode](points, max_points=5_000)
                samples[mode].append((time.perf_counter() - start) * 1000)
                if expected is None:
                    expected = result
                if result != expected:
                    raise AssertionError(f"Preview result changed for {n} points")
        peaks = []
        for method in (baseline, current):
            tracemalloc.start()
            result = method(points, max_points=5_000)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            if result != expected:
                raise AssertionError(f"Traced preview result changed for {n} points")
            peaks.append(peak)
        before, after = map(statistics.median, samples)
        cases[str(n)] = {
            "baseline_ms": samples[0],
            "current_ms": samples[1],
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
