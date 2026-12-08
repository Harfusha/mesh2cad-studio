"""Paired exact-output benchmark for cached pocket face-normal averages."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import statistics
import subprocess
import time
from collections.abc import Callable
from typing import Any, cast

import numpy as np

from scan2cad_recovery.reconstruction.geometric_evidence import (
    _detect_pockets_evidence,
)

SOURCE = "scan2cad_recovery/reconstruction/geometric_evidence.py"
Feature = dict[str, Any]
PocketDetector = Callable[[list[Feature], np.ndarray | None], list[Feature]]


def _head_implementation() -> PocketDetector:
    source = subprocess.check_output(
        ["git", "show", f"HEAD:{SOURCE}"], text=True, encoding="utf-8"
    )
    module = ast.parse(source)
    function = next(
        node
        for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_detect_pockets_evidence"
    )
    namespace = {"np": np, "Any": Any}
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), SOURCE, "exec"), namespace
    )
    return cast(PocketDetector, namespace[function.name])


def _case(
    feature_count: int, *, include_normals: bool
) -> tuple[list[Feature], np.ndarray | None]:
    normals = (
        np.tile([0.0, 0.0, 1.0], (feature_count * 4, 1)) if include_normals else None
    )
    features = [
        {
            "feature_id": f"plane_{index}",
            "normal": [0.0, 0.0, 1.0],
            "support_face_indices": list(range(index * 4, index * 4 + 4)),
            "distance_mm": 0.0,
        }
        for index in range(feature_count)
    ]
    return features, normals


def benchmark(repeats: int = 7) -> dict[str, Any]:
    baseline = _head_implementation()
    results: list[dict[str, Any]] = []
    for feature_count in (64, 320):
        for include_normals in (False, True):
            features, normals = _case(feature_count, include_normals=include_normals)
            old_times: list[float] = []
            new_times: list[float] = []
            for repeat in range(repeats):
                variants = (
                    ((baseline, old_times), (_detect_pockets_evidence, new_times))
                    if repeat % 2 == 0
                    else ((_detect_pockets_evidence, new_times), (baseline, old_times))
                )
                outputs: dict[PocketDetector, list[Feature]] = {}
                for function, samples in variants:
                    start = time.perf_counter()
                    outputs[function] = function(features, normals)
                    samples.append(time.perf_counter() - start)
                expected = outputs[baseline]
                actual = outputs[_detect_pockets_evidence]
                assert actual == expected
            old_median = statistics.median(old_times)
            new_median = statistics.median(new_times)
            results.append(
                {
                    "feature_count": feature_count,
                    "facet_normals_available": include_normals,
                    "output_count": len(actual),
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
            "docs/superpowers/evidence/pocket-facet-cache-benchmark-2026-11-30.json"
        ),
    )
    args = parser.parse_args()
    result = benchmark()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
