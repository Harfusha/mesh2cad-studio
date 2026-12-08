"""Benchmark complete ICP registration with SciPy versus Rust correspondences."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

import numpy as np

import scan2cad_recovery.multiscan_registration as registration
import scan2cad_recovery.rust_geometry as rust_geometry

ROOT = Path(__file__).resolve().parents[1]


def _pose() -> tuple[np.ndarray, np.ndarray]:
    ax, ay, az = np.deg2rad([19.0, -31.0, 67.0])
    rx = np.array(
        [[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]]
    )
    ry = np.array(
        [[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]]
    )
    rz = np.array(
        [[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]]
    )
    return rz @ ry @ rx, np.array([12.0, -7.0, 3.0])


def _run(
    reference: np.ndarray, moving: np.ndarray, backend: str
) -> dict[str, object]:
    replacement: Callable[
        [np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray] | None
    ] = (
        (lambda _queries, _references: None)
        if backend == "scipy"
        else rust_geometry.batch_nearest_indices_rust
    )
    with patch.object(
        cast(Any, registration), "batch_nearest_indices_rust", replacement
    ):
        return cast(
            dict[str, object],
            registration.propose_pairwise_alignment(reference, moving),
        )


def _measure(
    reference: np.ndarray, moving: np.ndarray, runs: int
) -> dict[str, int | float | str | bool]:
    results = {
        backend: _run(reference, moving, backend) for backend in ("scipy", "rust")
    }
    left, right = results["scipy"], results["rust"]
    if left.keys() != right.keys():
        raise AssertionError("Registration result fields differ")
    for key in left:
        a, b = left[key], right[key]
        if key == "matrix":
            if a is None or b is None:
                if a is not b:
                    raise AssertionError("Registration matrix nullability differs")
            elif not np.array_equal(np.asarray(a), np.asarray(b)):
                raise AssertionError("SciPy/Rust matrices differ")
        elif a != b:
            raise AssertionError(f"SciPy/Rust result differs: {key}")
    status = left["status"]
    if not isinstance(status, str):
        raise AssertionError("Registration status must be a string")

    samples: dict[str, list[float]] = {"scipy": [], "rust": []}
    for run in range(runs):
        order = ("scipy", "rust") if run % 2 == 0 else ("rust", "scipy")
        for backend in order:
            started = time.perf_counter()
            _run(reference, moving, backend)
            samples[backend].append(time.perf_counter() - started)
    medians = {key: statistics.median(values) for key, values in samples.items()}
    return {
        "input_reference_points": len(reference),
        "input_moving_points": len(moving),
        "sampled_reference_points": len(registration._points(reference)),
        "sampled_moving_points": len(registration._points(moving)),
        "status": status,
        "exact_parity": True,
        "scipy_median_seconds": medians["scipy"],
        "scipy_p95_seconds": float(np.percentile(samples["scipy"], 95)),
        "rust_median_seconds": medians["rust"],
        "rust_p95_seconds": float(np.percentile(samples["rust"], 95)),
        "speedup": medians["scipy"] / medians["rust"],
    }


def _emit_report(encoded: str, output: Path | None) -> None:
    print(encoded)
    if output is not None:
        output.write_text(encoded + "\n", encoding="utf-8")
        print(f"Evidence: {output}")


def main() -> None:
    if not hasattr(registration, "batch_nearest_indices_rust"):
        raise SystemExit("Rust ICP dispatch disabled: nearest-index ties can differ from SciPy")
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=21)
    parser.add_argument("--sizes", type=int, nargs="+", default=[800, 1200, 1800, 3000])
    parser.add_argument("--rust-dll", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs < 5 or any(size < 100 or size > 3000 for size in args.sizes):
        parser.error("Requires at least 5 runs and scan sizes from 100 through 3,000")
    dll = (
        args.rust_dll
        or ROOT
        / "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
    )
    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: dll
    if (
        rust_geometry._get_rust_lib() is None
        or rust_geometry.batch_nearest_indices_rust(np.zeros((1, 3)), np.zeros((1, 3)))
        is None
    ):
        parser.error(f"Rust nearest-index ABI is unavailable in {dll}")

    rng = np.random.default_rng(734)
    base = rng.normal(size=(max(args.sizes), 3)) * [22.0, 9.0, 4.0]
    base[: len(base) // 5] += [13.0, -4.0, 2.0]
    base[len(base) // 5 : len(base) // 3] += [-7.0, 3.0, -1.0]
    rotation, translation = _pose()
    workloads = []
    for size in args.sizes:
        reference = np.ascontiguousarray(base[: int(size * 0.81)])
        moving = np.ascontiguousarray(
            (base[int(size * 0.12) : int(size * 0.84)] - translation) @ rotation
        )
        workloads.append(_measure(reference, moving, args.runs))
    report = {
        "schema_version": 1,
        "scenario": "complete pairwise partial-scan ICP, exact output parity",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "rust_dll": str(dll.resolve()),
        "runs_per_backend": args.runs,
        "workloads": workloads,
        "limitations": [
            "Synthetic partial scans; real-scanner distributions and packaged release acceptance remain unverified."
        ],
    }
    _emit_report(json.dumps(report, indent=2), args.output)


if __name__ == "__main__":
    main()
