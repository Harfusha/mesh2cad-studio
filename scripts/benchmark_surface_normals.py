"""Matched reference/production benchmark for consistent point-cloud normals."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import scipy  # type: ignore[import-untyped]
from scipy.sparse import csr_matrix  # type: ignore[import-untyped]
from scipy.sparse.csgraph import minimum_spanning_tree  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scan2cad_recovery.adaptive.backends.surface_backends import estimate_consistent_normals


def reference(pts: np.ndarray, k: int = 12) -> np.ndarray:
    count = len(pts)
    k_eff = min(max(4, k), max(4, count))
    _, idxs = cKDTree(pts).query(pts, k=k_eff)
    normals = np.zeros_like(pts, dtype=np.float64)
    for i in range(count):
        neighbors = pts[idxs[i]]
        covariance = np.cov((neighbors - neighbors.mean(axis=0)).T)
        vector = np.linalg.eigh(covariance)[1][:, 0]
        length = float(np.linalg.norm(vector))
        normals[i] = vector / length if length > 1e-12 else [0.0, 0.0, 1.0]

    rows: list[int] = []
    columns: list[int] = []
    weights: list[float] = []
    for i in range(count):
        for position in range(1, min(6, max(2, k_eff - 1)) + 1):
            j = int(idxs[i, position])
            weight = max(1e-6, 1.0 - abs(float(np.dot(normals[i], normals[j]))))
            rows.extend((i, j))
            columns.extend((j, i))
            weights.extend((weight, weight))
    graph = csr_matrix((weights, (rows, columns)), shape=(count, count))
    mst = minimum_spanning_tree(graph).tocoo()
    adjacency: dict[int, list[int]] = {i: [] for i in range(count)}
    for u, v in zip(mst.row, mst.col):
        adjacency[int(u)].append(int(v))
        adjacency[int(v)].append(int(u))

    centroid = pts.mean(axis=0)
    root = int(np.argmax(np.linalg.norm(pts - centroid, axis=1)))
    if float(np.dot(normals[root], pts[root] - centroid)) < 0:
        normals[root] *= -1
    visited = {root}
    queue = [root]
    while queue:
        current = queue.pop(0)
        for neighbor in adjacency[current]:
            if neighbor not in visited:
                if float(np.dot(normals[current], normals[neighbor])) < 0:
                    normals[neighbor] *= -1
                visited.add(neighbor)
                queue.append(neighbor)
    for i in range(count):
        if i not in visited and float(np.dot(normals[i], pts[i] - centroid)) < 0:
            normals[i] *= -1
    return normals


def timed(
    operation: Callable[[], np.ndarray], runs: int
) -> tuple[np.ndarray, list[float]]:
    result = operation()
    samples: list[float] = []
    for _ in range(runs):
        started = time.perf_counter()
        result = operation()
        samples.append(time.perf_counter() - started)
    return result, samples


def benchmark(sizes: list[int], runs: int) -> dict[str, object]:
    rng = np.random.default_rng(9201)
    records: list[dict[str, object]] = []
    for size in sizes:
        points = rng.normal(size=(size, 3))
        points /= np.linalg.norm(points, axis=1)[:, None]
        points *= rng.uniform(0.98, 1.02, (size, 1))
        expected, baseline_times = timed(lambda: reference(points), runs)
        actual, optimized_times = timed(lambda: estimate_consistent_normals(points), runs)
        cosine = np.clip(np.abs(np.einsum("ij,ij->i", expected, actual)), -1.0, 1.0)
        max_angle_degrees = float(np.degrees(np.arccos(cosine)).max())
        assert max_angle_degrees < 1e-4, max_angle_degrees
        records.append(
            {
                "point_count": size,
                "runs": runs,
                "reference_median_seconds": statistics.median(baseline_times),
                "reference_p95_seconds": float(np.percentile(baseline_times, 95)),
                "production_median_seconds": statistics.median(optimized_times),
                "production_p95_seconds": float(np.percentile(optimized_times, 95)),
                "speedup": statistics.median(baseline_times)
                / statistics.median(optimized_times),
                "max_unoriented_angle_degrees": max_angle_degrees,
            }
        )
    return {
        "benchmark": "consistent point-cloud normals; per-point np.cov vs batched covariance/eigh",
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "platform": platform.platform(),
        "sizes": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[4000, 16000])
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs/superpowers/evidence/surface-normals-vectorized-2026-11-29.json",
    )
    args = parser.parse_args()
    result = benchmark(args.sizes, args.runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
