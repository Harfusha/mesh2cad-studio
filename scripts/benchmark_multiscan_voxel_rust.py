"""Compare Rust and NumPy paths in complete balanced multiscan sampling."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np
import scan2cad_recovery.multiscan_workflow as workflow
import scan2cad_recovery.rust_geometry as geometry

ROOT = Path(__file__).resolve().parents[1]
VoxelDownsample = Callable[[np.ndarray, float], np.ndarray | None]


def disable_voxel_downsample(_points: np.ndarray, _voxel_size: float) -> None:
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[10000, 50000, 100000])
    parser.add_argument("--runs", type=int, default=11)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/superpowers/evidence/multiscan-voxel-rust-2026-11-30.json",
    )
    args = parser.parse_args()
    if args.runs < 5 or any(size < 2 for size in args.sizes):
        parser.error(
            "Require at least five measured pairs and at least two points per view"
        )
    native = cast(VoxelDownsample, getattr(workflow, "voxel_downsample_rust"))
    dll = geometry._find_rust_library()
    assert dll is not None and native(np.zeros((1, 3)), 1.0) is not None
    records = []
    try:
        for count in args.sizes:
            rng = np.random.default_rng(42 + count)
            cloud = rng.normal(size=(count, 3)) * [20.0, 8.0, 2.0]
            rows = [{"points": cloud}, {"points": cloud + [50.0, 0.0, 0.0]}]
            transforms = [np.eye(4)] * 2
            timings: dict[str, list[float]] = {"numpy": [], "rust": []}
            for index in range(args.runs + 1):
                outputs: dict[str, tuple[np.ndarray, dict[str, Any]]] = {}
                for mode in ("numpy", "rust") if index % 2 == 0 else ("rust", "numpy"):
                    setattr(
                        workflow,
                        "voxel_downsample_rust",
                        disable_voxel_downsample if mode == "numpy" else native,
                    )
                    start = time.perf_counter()
                    points, metadata = workflow._balanced_multiscan_points(
                        rows, transforms, max_points=count
                    )
                    elapsed = time.perf_counter() - start
                    outputs[mode] = (points, metadata)
                    if index:
                        timings[mode].append(elapsed)
                np.testing.assert_array_equal(outputs["numpy"][0], outputs["rust"][0])
                assert outputs["numpy"][1] == outputs["rust"][1]
            numpy_time, rust_time = (
                statistics.median(timings[mode]) for mode in ("numpy", "rust")
            )
            records.append(
                {
                    "points_per_view": count,
                    "views": 2,
                    "numpy_median_s": numpy_time,
                    "rust_median_s": rust_time,
                    "numpy_p95_s": float(np.percentile(timings["numpy"], 95)),
                    "rust_p95_s": float(np.percentile(timings["rust"], 95)),
                    "speedup": numpy_time / rust_time,
                    "exact_points_and_metadata": True,
                }
            )
    finally:
        setattr(workflow, "voxel_downsample_rust", native)
    report = {
        "scenario": "full balanced multiscan CPU sampling",
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "runs_per_backend": args.runs,
        "warmups_per_backend": 1,
        "cases": records,
        "limitations": [
            "Synthetic point clouds on one host; real scan distributions and CUDA dispatch unmeasured."
        ],
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
