"""Compare scalar and sparse voxel representative loops in the full filter."""

from __future__ import annotations

import inspect
import json
import os
import platform
import statistics
import time
from pathlib import Path

import numpy as np
from scan2cad_recovery import pointcloud_octree as octree

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    code = inspect.getsource(octree.adaptive_voxel_grid_filter)
    start = code.index("    selected_indices = cell_starts.copy()")
    end = code.index("    decimated = sorted_pts[selected_indices]", start)
    old = """    selected_indices = []
    for i, start in enumerate(cell_starts):
        end = cell_starts[i + 1] if i + 1 < len(cell_starts) else n_pts
        if end - start == 1:
            selected_indices.append(start)
        else:
            cell_pts = sorted_pts[start:end]
            centroid = cell_pts.mean(axis=0)
            dists_sq = np.sum((cell_pts - centroid) ** 2, axis=1)
            selected_indices.append(start + int(np.argmin(dists_sq)))
"""
    namespace = dict(vars(octree))
    exec(compile(code[:start] + old + code[end:], octree.__file__, "exec"), namespace)
    baseline = namespace["adaptive_voxel_grid_filter"]
    candidate = octree.adaptive_voxel_grid_filter
    rng = np.random.default_rng(20261202)
    results: list[dict[str, object]] = []
    for count, width in (
        (10000, 100.0),
        (50000, 100.0),
        (200000, 100.0),
        (50000, 10.0),
    ):
        points = rng.uniform(0, width, size=(count, 3))
        expected = baseline(
            points, voxel_size_mm=2.0, target_max_points=count // 2
        )
        actual = candidate(
            points, voxel_size_mm=2.0, target_max_points=count // 2
        )
        np.testing.assert_array_equal(expected, actual)
        times: dict[str, list[float]] = {"baseline": [], "fast": []}
        for index in range(9):
            order = (("baseline", baseline), ("fast", candidate))
            for name, function in order if index % 2 == 0 else reversed(order):
                started = time.perf_counter()
                function(points, voxel_size_mm=2.0, target_max_points=count // 2)
                times[name].append(time.perf_counter() - started)
        old_time, new_time = (
            statistics.median(times[name]) for name in ("baseline", "fast")
        )
        results.append(
            {
                "points": count,
                "cube_width": width,
                "output_points": len(actual),
                "baseline_median_s": old_time,
                "fast_median_s": new_time,
                "baseline_p95_s": float(np.percentile(times["baseline"], 95)),
                "fast_p95_s": float(np.percentile(times["fast"], 95)),
                "speedup": old_time / new_time,
                "exact_parity": True,
            }
        )
    report = {
        "scenario": "full voxel filter, scalar versus multi-point-only loop",
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "runs_per_backend": 9,
        "cases": results,
        "limitations": [
            "Synthetic point clouds on one host; no physical scan or GPU benchmark."
        ],
    }
    path = ROOT / "docs/superpowers/evidence/voxel-representatives-2026-11-30.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
