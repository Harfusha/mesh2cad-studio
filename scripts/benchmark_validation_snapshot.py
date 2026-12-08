"""Measure snapshot JSON serialization on arrays captured from adaptive T01."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import runpy
import statistics
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def legacy_default(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return str(value)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("--runs must be at least 3")

    from scan2cad_recovery.adaptive import validation

    optimized_default = validation._snapshot_json_default
    arrays: list[np.ndarray] = []

    def capture(value: Any) -> Any:
        if isinstance(value, np.ndarray):
            arrays.append(value)
        return optimized_default(value)

    validation._snapshot_json_default = capture
    try:
        scenario = runpy.run_path(str(ROOT / "tests" / "test_adaptive_reconstruction_e2e.py"))
        scenario["test_t01_scan_plus_four_photos_auto_registration"]()
    finally:
        validation._snapshot_json_default = optimized_default
    if not arrays:
        raise RuntimeError("T01 did not expose any NumPy arrays to validation snapshot serialization")

    for array in arrays:
        encoded = json.loads(json.dumps(array, default=optimized_default))
        expected = {
            "__numpy_array_sha256__": hashlib.sha256(
                np.ascontiguousarray(array).view(np.uint8).tobytes()
            ).hexdigest(),
            "dtype": array.dtype.str,
            "shape": list(array.shape),
        }
        if encoded != expected:
            raise AssertionError("Snapshot digest does not bind the source array's bytes and shape")

    def serialize(default: Callable[[Any], Any]) -> int:
        return len(json.dumps({"arrays": arrays}, default=default, sort_keys=True, separators=(",", ":")))

    reference_times: list[float] = []
    optimized_times: list[float] = []
    reference_bytes = optimized_bytes = 0
    serialize(legacy_default)
    serialize(optimized_default)
    for run in range(args.runs):
        order = (legacy_default, optimized_default) if run % 2 == 0 else (optimized_default, legacy_default)
        for default in order:
            started = time.perf_counter()
            size = serialize(default)
            elapsed = time.perf_counter() - started
            if default is legacy_default:
                reference_times.append(elapsed)
                reference_bytes = size
            else:
                optimized_times.append(elapsed)
                optimized_bytes = size

    report = {
        "schema_version": 1,
        "scenario": "T01 scan plus four calibrated photos; arrays captured from actual validation snapshots",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "runs_per_implementation": args.runs,
        "warmups_per_implementation": 1,
        "array_count": len(arrays),
        "array_bytes": sum(array.nbytes for array in arrays),
        "array_shapes": {
            f"{list(shape)}:{dtype}": count
            for (shape, dtype), count in Counter((array.shape, array.dtype.str) for array in arrays).items()
        },
        "legacy_list_json": {
            "median_seconds": statistics.median(reference_times),
            "p95_seconds": float(np.percentile(reference_times, 95)),
            "serialized_bytes": reference_bytes,
        },
        "content_digest_json": {
            "median_seconds": statistics.median(optimized_times),
            "p95_seconds": float(np.percentile(optimized_times, 95)),
            "serialized_bytes": optimized_bytes,
        },
        "speedup": statistics.median(reference_times) / statistics.median(optimized_times),
        "serialized_size_reduction": reference_bytes / optimized_bytes,
        "limitations": [
            "Benchmarks snapshot serialization only on real T01 arrays; it is not a whole-pipeline speedup claim.",
            "Array content remains bound by dtype, shape, and SHA-256; the snapshot hash representation changed.",
        ],
    }
    out = ROOT / "docs" / "superpowers" / "evidence" / "validation-snapshot-benchmark-2026-11-29.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Evidence: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
