"""Compare complete CPU multiscan sampling with two voxel accumulation methods."""

from __future__ import annotations

import argparse
import inspect
import json
import os
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np
import scan2cad_recovery.multiscan_workflow as workflow

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    original_native = cast(
        Callable[[np.ndarray, float], np.ndarray | None],
        getattr(workflow, "voxel_downsample_rust"),
    )
    setattr(workflow, "voxel_downsample_rust", lambda *_: None)
    code = inspect.getsource(workflow._balanced_multiscan_points)
    start = code.index("            reduced_points = np.column_stack(")
    end = code.index("            reduced_points /= counts[:, None]", start)
    old = "            reduced_points = np.zeros((len(counts), 3), dtype=np.float64)\n            np.add.at(reduced_points, inverse, cloud)\n"
    namespace = dict(vars(workflow))
    exec(compile(code[:start] + old + code[end:], workflow.__file__, "exec"), namespace)
    baseline = namespace["_balanced_multiscan_points"]
    fast = workflow._balanced_multiscan_points
    cases = []
    for count in (10000, 50000, 100000):
        rng = np.random.default_rng(42 + count)
        cloud = rng.normal(size=(count, 3)) * [20.0, 8.0, 2.0]
        rows = [{"points": cloud}, {"points": cloud + [50.0, 0.0, 0.0]}]
        transforms = [np.eye(4)] * 2
        kwargs = {"max_points": count}
        a, am = baseline(rows, transforms, **kwargs)
        b, bm = fast(rows, transforms, **kwargs)
        np.testing.assert_array_equal(a, b)
        assert am == bm
        timings: dict[str, list[float]] = {"baseline": [], "fast": []}
        for index in range(11):
            order = (("baseline", baseline), ("fast", fast))
            for name, function in order if index % 2 == 0 else reversed(order):
                started = time.perf_counter()
                function(rows, transforms, **kwargs)
                timings[name].append(time.perf_counter() - started)
        old_time, new_time = (
            statistics.median(timings[key]) for key in ("baseline", "fast")
        )
        cases.append(
            {
                "points_per_view": count,
                "views": 2,
                "baseline_median_s": old_time,
                "fast_median_s": new_time,
                "baseline_p95_s": float(np.percentile(timings["baseline"], 95)),
                "fast_p95_s": float(np.percentile(timings["fast"], 95)),
                "speedup": old_time / new_time,
                "exact_points_and_metadata": True,
            }
        )
    report = {
        "scenario": "full balanced multiscan sampling on CPU",
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "runs_per_backend": 11,
        "cases": cases,
        "limitations": [
            "Synthetic point clouds on one host, CPU path only; real inputs and CUDA behavior unmeasured."
        ],
    }
    setattr(workflow, "voxel_downsample_rust", original_native)
    _emit_report(json.dumps(report, indent=2), args.output)


def _emit_report(encoded: str, output: Path | None) -> None:
    print(encoded)
    if output is not None:
        output.write_text(encoded + "\n", encoding="utf-8")
        print(f"Evidence: {output}")


if __name__ == "__main__":
    main()
