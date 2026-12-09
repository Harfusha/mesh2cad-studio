"""CPU-only screen of the proposed world-grid algorithm in the multiscan loop."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from importlib import import_module
import json
import statistics
import time
from typing import Any, TypeAlias, cast

import numpy as np

from scan2cad_recovery import multiscan_workflow
from scan2cad_recovery.rust_geometry import voxel_downsample_rust

_grid_module = import_module(
    "scripts.screen_voxel_world_grid_boundaries"
    if __package__
    else "screen_voxel_world_grid_boundaries"
)
torch_world_grid = cast(
    Callable[[np.ndarray, float], np.ndarray], _grid_module.torch_world_grid
)

VoxelDownsample: TypeAlias = Callable[[np.ndarray, float], np.ndarray | None]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--multiscan", action="store_true")
    options = parser.parse_args()
    native: VoxelDownsample = voxel_downsample_rust
    rows: list[dict[str, Any]] = []
    for offset in ((1e8,) if options.multiscan else (0.0, 1e8, -1e8)):
        rng = np.random.default_rng(20261203)
        sizes = (100_000, 130_000, 3_000) if options.multiscan else (100_000,)
        clouds = [
            rng.normal(size=(size, 3)) * [20.0, 8.0, 3.0] + [offset, -offset, offset / 2]
            for size in sizes
        ]
        transforms: list[np.ndarray] = [np.eye(4) for _ in clouds]
        if options.multiscan:
            transforms[1][:3, 3] = [3.25, -5.5, 1.75]
        scan_rows = [{"points": points} for points in clouds]
        times: dict[str, list[float]] = {"rust_cpu": [], "torch_cpu": []}
        calls: dict[str, int] = {"rust_cpu": 0, "torch_cpu": 0}

        def rust(points: np.ndarray, size: float) -> np.ndarray:
            calls["rust_cpu"] += 1
            result = native(points, size)
            if result is None:
                raise RuntimeError("Rust voxel reference unavailable")
            return result

        def candidate(points: np.ndarray, size: float) -> np.ndarray:
            calls["torch_cpu"] += 1
            return torch_world_grid(points, size)

        try:
            for iteration in range(3):
                results = {}
                variants: tuple[tuple[str, VoxelDownsample], ...] = (
                    ("rust_cpu", rust),
                    ("torch_cpu", candidate),
                )
                for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
                    setattr(multiscan_workflow, "voxel_downsample_rust", function)
                    previous_calls = calls[name]
                    start = time.perf_counter()
                    value, meta = multiscan_workflow._balanced_multiscan_points(
                        scan_rows, transforms, max_points=5_000
                    )
                    assert len(value) <= 5_000 and calls[name] > previous_calls
                    times[name].append((time.perf_counter() - start) * 1000)
                    results[name] = (value, meta)
                assert np.array_equal(results["rust_cpu"][0], results["torch_cpu"][0])
                assert results["rust_cpu"][1]["voxel_sizes"] == results["torch_cpu"][1]["voxel_sizes"]
                assert results["rust_cpu"][1]["sampled_point_counts"] == results["torch_cpu"][1]["sampled_point_counts"]
        finally:
            setattr(multiscan_workflow, "voxel_downsample_rust", native)

        rows.append({
            "offset": offset,
            "input_points": sizes,
            "output_points": len(results["rust_cpu"][0]),
            "exact_parity": True,
            "calls": calls,
            "samples_ms": times,
            "median_ms": {name: statistics.median(values) for name, values in times.items()},
        })
    print(json.dumps({"device": "cpu", "cases": rows}, indent=2))


if __name__ == "__main__":
    main()
