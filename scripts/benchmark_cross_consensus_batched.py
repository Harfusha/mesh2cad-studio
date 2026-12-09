"""Paired exact-output benchmark for batched strict cross-correspondence queries."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import statistics
import subprocess
import time
from typing import Any, Callable, cast

import numpy as np

from scan2cad_recovery import scan_cleaning

SOURCE = "scan2cad_recovery/scan_cleaning.py"


def _head_implementation() -> Callable[..., dict[str, Any]]:
    source = subprocess.check_output(
        ["git", "show", f"HEAD:{SOURCE}"], text=True, encoding="utf-8"
    )
    module = ast.parse(source)
    function = next(
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "propose_cross_consensus"
    )
    namespace: dict[str, Any] = {
        name: getattr(scan_cleaning, name)
        for name in (
            "np",
            "cKDTree",
            "_points",
            "_unit",
            "_validated_protected_regions",
        )
    }
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), SOURCE, "exec"), namespace
    )
    return cast(Callable[..., dict[str, Any]], namespace[function.name])


def _cloud(count: int) -> np.ndarray:
    index = np.arange(count)
    side = int(np.ceil(np.sqrt(count)))
    base = np.column_stack(
        (
            1.0 + (index % side) * 0.2,
            1.0 + (index // side) * 0.2,
            (index % 13) * 0.01,
        )
    )
    return np.vstack(
        (
            base * [-1, -1, 1],
            base * [1, -1, 1],
            base * [-1, 1, 1],
            base,
        )
    )


def _run(
    function: Callable[..., dict[str, Any]], points: np.ndarray
) -> dict[str, Any]:
    return function(
        points,
        cross_origin=[0, 0, 0],
        normal_u=[1, 0, 0],
        normal_v=[0, 1, 0],
        tolerance=0.05,
    )


def _assert_equal(expected: dict[str, Any], actual: dict[str, Any]) -> None:
    assert expected.keys() == actual.keys()
    for key in expected:
        left, right = expected[key], actual[key]
        if isinstance(left, np.ndarray):
            assert np.array_equal(left, right), key
        else:
            assert left == right, key


def benchmark(repeats: int = 5) -> dict[str, Any]:
    baseline = _head_implementation()
    results: list[dict[str, Any]] = []
    for count in (128, 1024, 4096):
        points = _cloud(count)
        old_times: list[float] = []
        new_times: list[float] = []
        actual_result: dict[str, Any] | None = None
        for repeat in range(repeats):
            variants = (
                (
                    (baseline, old_times),
                    (scan_cleaning.propose_cross_consensus, new_times),
                )
                if repeat % 2 == 0
                else (
                    (scan_cleaning.propose_cross_consensus, new_times),
                    (baseline, old_times),
                )
            )
            outputs: dict[Callable[..., dict[str, Any]], dict[str, Any]] = {}
            for function, samples in variants:
                start = time.perf_counter()
                outputs[function] = _run(function, points)
                samples.append(time.perf_counter() - start)
            expected, actual = (
                outputs[baseline],
                outputs[scan_cleaning.propose_cross_consensus],
            )
            _assert_equal(expected, actual)
            actual_result = actual
        assert actual_result is not None
        old_median = statistics.median(old_times)
        new_median = statistics.median(new_times)
        results.append(
            {
                "base_points_per_quadrant": count,
                "total_points": len(points),
                "strict_group_count": actual_result["group_count"],
                "exact_output_parity": True,
                "baseline_median_seconds": old_median,
                "candidate_median_seconds": new_median,
                "speedup": old_median / new_median,
                "baseline_samples_seconds": old_times,
                "candidate_samples_seconds": new_times,
            }
        )
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
    ).strip()
    return {"baseline_revision": revision, "repeats": repeats, "cases": results}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "docs/superpowers/evidence/cross-consensus-batched-benchmark-2026-11-30.json"
        ),
    )
    args = parser.parse_args()
    result = benchmark()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
