"""CPU-only screen of the proposed world-grid algorithm in the multiscan loop."""

from __future__ import annotations

import argparse
import json
import statistics
import time

import numpy as np

from scan2cad_recovery import multiscan_workflow
from screen_voxel_world_grid_boundaries import torch_world_grid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--multiscan", action="store_true")
    options = parser.parse_args()
    native = multiscan_workflow.voxel_downsample_rust
    rows = []
    for offset in ((1e8,) if options.multiscan else (0.0, 1e8, -1e8)):
        rng = np.random.default_rng(20261203)
        sizes = (100_000, 130_000, 3_000) if options.multiscan else (100_000,)
        clouds = [
            rng.normal(size=(size, 3)) * [20.0, 8.0, 3.0] + [offset, -offset, offset / 2]
            for size in sizes
        ]
        transforms = [np.eye(4) for _ in clouds]
        if options.multiscan:
            transforms[1][:3, 3] = [3.25, -5.5, 1.75]
        args = ([{"points": points} for points in clouds], transforms)
        times = {"rust_cpu": [], "torch_cpu": []}
        calls = {"rust_cpu": 0, "torch_cpu": 0}

        def rust(points, size):
            calls["rust_cpu"] += 1
            result = native(points, size)
            if result is None:
                raise RuntimeError("Rust voxel reference unavailable")
            return result

        def candidate(points, size):
            calls["torch_cpu"] += 1
            return torch_world_grid(points, size)

        try:
            for iteration in range(3):
                results = {}
                variants = (("rust_cpu", rust), ("torch_cpu", candidate))
                for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
                    multiscan_workflow.voxel_downsample_rust = function
                    previous_calls = calls[name]
                    start = time.perf_counter()
                    value, meta = multiscan_workflow._balanced_multiscan_points(
                        *args, max_points=5_000, prefer_gpu=False
                    )
                    assert len(value) <= 5_000 and calls[name] > previous_calls
                    times[name].append((time.perf_counter() - start) * 1000)
                    results[name] = (value, meta)
                assert np.array_equal(results["rust_cpu"][0], results["torch_cpu"][0])
                assert results["rust_cpu"][1]["voxel_sizes"] == results["torch_cpu"][1]["voxel_sizes"]
                assert results["rust_cpu"][1]["sampled_point_counts"] == results["torch_cpu"][1]["sampled_point_counts"]
        finally:
            multiscan_workflow.voxel_downsample_rust = native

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
