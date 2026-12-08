"""Benchmark an exact bincount replacement candidate for _sector_cost histograms."""

from __future__ import annotations

import json
import statistics
import time

import numpy as np
from numpy.typing import NDArray

from scan2cad_recovery.scan_cleaning import _basis, _sector_cost


def histogram2d_sector_cost(
    points: NDArray[np.float64],
    origin: NDArray[np.float64],
    axis: NDArray[np.float64],
) -> tuple[float, int, list[int], list[float]]:
    first, second = _basis(axis)
    relative = points - origin
    height = relative @ axis
    x, y = relative @ first, relative @ second
    radius = np.hypot(x, y)
    angle = (np.arctan2(y, x) + 2 * np.pi) % (2 * np.pi)
    z_bins = np.linspace(height.min() - 1e-9, height.max() + 1e-9, 5)
    radial_bins = np.linspace(0, max(radius.max(), 1e-9) + 1e-9, 7)
    sector_stats: list[NDArray[np.float64]] = []
    sector_counts: list[int] = []
    occupied = 0
    for sector in range(4):
        mask = (angle >= sector * np.pi / 2) & (angle < (sector + 1) * np.pi / 2)
        hist, _, _ = np.histogram2d(height[mask], radius[mask], bins=(z_bins, radial_bins))
        sector_counts.append(int(mask.sum()))
        hist /= max(float(hist.sum()), 1.0)
        occupied += int(np.count_nonzero(hist))
        sector_stats.append(hist.ravel())
    matrix = np.asarray(sector_stats)
    similarities: list[float] = []
    for index in range(4):
        if not sector_counts[index]:
            similarities.append(0.0)
            continue
        peers = np.delete(matrix, index, axis=0).mean(axis=0)
        distance = 0.5 * float(np.abs(matrix[index] - peers).sum())
        similarities.append(float(np.clip(1.0 - distance, 0.0, 1.0)))
    cost = float(np.mean(np.std(matrix, axis=0)) * 4.0)
    return min(max(cost, 0.0), 1.0), occupied, sector_counts, similarities


def main() -> None:
    rng = np.random.default_rng(183)
    points = rng.normal(0, 1, size=(1600, 3))
    points[:, 2] *= 2
    origin = np.array([0.12, -0.08, 0.01])
    axis = np.array([0.07, -0.11, 0.991])
    axis /= np.linalg.norm(axis)
    reference = histogram2d_sector_cost(points, origin, axis)
    candidate = _sector_cost(points, origin, axis)
    if reference[1:3] != candidate[1:3] or not np.allclose(reference[0], candidate[0], atol=1e-15) or not np.allclose(reference[3], candidate[3], atol=1e-15):
        raise AssertionError((reference, candidate))
    results: dict[str, list[float]] = {"histogram2d": [], "bincount": []}
    for _ in range(15):
        start = time.perf_counter()
        for _ in range(100):
            histogram2d_sector_cost(points, origin, axis)
        results["histogram2d"].append((time.perf_counter() - start) * 1000 / 100)
        start = time.perf_counter()
        for _ in range(100):
            _sector_cost(points, origin, axis)
        results["bincount"].append((time.perf_counter() - start) * 1000 / 100)
    report = {
        "points": len(points),
        "correctness_parity": True,
        "median_ms": {key: round(statistics.median(value), 6) for key, value in results.items()},
        "p95_ms": {key: round(float(np.percentile(value, 95)), 6) for key, value in results.items()},
        "speedup": round(statistics.median(results["histogram2d"]) / statistics.median(results["bincount"]), 3),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
