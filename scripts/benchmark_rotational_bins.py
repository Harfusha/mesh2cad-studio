"""Compare rotational completion's stable Python grouping with NumPy grouping."""

from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from scan2cad_recovery.scan_cleaning import (
    _basis,
    _excluded,
    _points,
    _unit,
    _validated_protected_regions,
    _rotational_added_points,
)


def python_reference(
    points: ArrayLike,
    *,
    axis_origin: ArrayLike,
    axis_direction: ArrayLike,
    excluded_regions: Any = None,
) -> NDArray[np.float64]:
    cloud = _points(points, "scan", minimum=12)
    protected = _validated_protected_regions(excluded_regions)
    eligible = np.ones(len(cloud), dtype=bool)
    for center, radius in protected:
        eligible &= np.linalg.norm(cloud - center, axis=1) > radius
    origin = np.asarray(axis_origin, dtype=np.float64)
    axis = _unit(axis_direction, "axis_direction")
    if not eligible.any():
        return np.empty((0, 3), dtype=np.float64)
    first, second = _basis(axis)
    relative = cloud - origin
    heights = relative @ axis
    xs, ys = relative @ first, relative @ second
    radii = np.hypot(xs, ys)
    angles = (np.arctan2(ys, xs) + 2 * np.pi) % (2 * np.pi)
    extent = max(float(np.ptp(heights[eligible])), 1e-8)
    height_origin = float(np.min(heights[eligible]))
    radius_extent = max(float(radii[eligible].max()), 1e-8)
    h_step, r_step = extent / 160, radius_extent / 120
    bins: defaultdict[tuple[int, int], defaultdict[int, list[int]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for index, (height, radius, angle) in enumerate(zip(heights, radii, angles)):
        if eligible[index]:
            key = (
                int(np.rint((height - height_origin) / h_step)),
                int(np.rint(radius / r_step)),
            )
            bins[key][int(angle / (np.pi / 2)) % 4].append(index)
    generated: list[NDArray[np.float64]] = []
    for sectors in bins.values():
        if len(sectors) < 3:
            continue
        h = float(np.median([np.median(heights[index]) for index in sectors.values()]))
        r = float(np.median([np.median(radii[index]) for index in sectors.values()]))
        for sector in range(4):
            if sector in sectors:
                continue
            angle = sector * np.pi / 2 + np.pi / 4
            point = origin + h * axis + r * (np.cos(angle) * first + np.sin(angle) * second)
            if not _excluded(point, excluded_regions):
                generated.append(point)
    return np.asarray(generated, dtype=np.float64).reshape((-1, 3))


def main() -> None:
    reports = []
    workloads = []
    for angular_count, height_count in ((48, 24), (384, 256)):
        angles = np.linspace(0, 1.5 * np.pi, angular_count, endpoint=False)
        heights = np.linspace(-2, 2, height_count)
        angle_grid, height_grid = np.meshgrid(angles, heights)
        workloads.append((f"regular_{angular_count}x{height_count}", np.column_stack((
            np.cos(angle_grid).ravel(), np.sin(angle_grid).ravel(), height_grid.ravel()
        ))))
    rng = np.random.default_rng(20261129)
    count = 98_304
    angle = rng.uniform(0.0, 1.5 * np.pi, count)
    radius = rng.uniform(0.2, 1.2, count)
    height = rng.uniform(-2.0, 2.0, count)
    workloads.append(("random_surface", np.column_stack((
        radius * np.cos(angle), radius * np.sin(angle), height
    ))))
    for workload_name, points in workloads:
        args: dict[str, ArrayLike] = {
            "axis_origin": [0, 0, 0],
            "axis_direction": [0, 0, 1],
        }
        expected = python_reference(points, **args)
        actual = _rotational_added_points(points, **args)
        np.testing.assert_allclose(actual, expected, rtol=0.0, atol=1e-15)
        times: dict[str, list[float]] = {"python_reference": [], "numpy_grouping": []}
        for _ in range(7):
            for method_name, function in (
                ("python_reference", python_reference),
                ("numpy_grouping", _rotational_added_points),
            ):
                start = time.perf_counter()
                result = function(points, **args)
                times[method_name].append((time.perf_counter() - start) * 1000)
                np.testing.assert_allclose(result, expected, rtol=0.0, atol=1e-15)
        reports.append({
            "name": workload_name,
            "points": len(points),
            "added_points": len(expected),
            "correctness_parity": True,
            "median_ms": {name: round(statistics.median(values), 4) for name, values in times.items()},
            "p95_ms": {name: round(float(np.percentile(values, 95)), 4) for name, values in times.items()},
            "speedup": round(statistics.median(times["python_reference"]) / statistics.median(times["numpy_grouping"]), 3),
        })
    print(json.dumps({"workloads": reports}, indent=2))


if __name__ == "__main__":
    main()
