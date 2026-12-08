"""Matched cKDTree/BFS and Rust assembly-clustering benchmark."""
from __future__ import annotations

import argparse
import cProfile
from collections import deque
from collections.abc import Callable
import json
import platform
import statistics
import sys
import time
from pathlib import Path
import pstats
from typing import Any, cast

import numpy as np
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scan2cad_recovery.assembly_separator import AssemblySeparator
from scan2cad_recovery import rust_geometry


def python_component_labels(points: np.ndarray, radius: float, min_points: int) -> np.ndarray:
    """Reference implementation matching the previous production cKDTree/BFS path."""
    tree = cKDTree(points)
    visited = np.zeros(len(points), dtype=bool)
    clusters: list[list[int]] = []
    for start in range(len(points)):
        if visited[start]:
            continue
        cluster = []
        queue = deque([start])
        visited[start] = True
        while queue:
            current = queue.popleft()
            cluster.append(current)
            for neighbor in tree.query_ball_point(points[current], r=radius):
                if not visited[neighbor]:
                    visited[neighbor] = True
                    queue.append(neighbor)
        if len(cluster) >= min_points:
            clusters.append(cluster)
    clusters.sort(key=len, reverse=True)
    labels = np.full(len(points), -1, dtype=np.int32)
    for label, cluster in enumerate(clusters):
        labels[cluster] = label
    return labels


def measure(function: Callable[[], object], runs: int) -> dict[str, float]:
    function()
    samples: list[float] = []
    for _ in range(runs):
        start = time.perf_counter()
        function()
        samples.append(time.perf_counter() - start)
    return {
        "runs": runs,
        "median_seconds": statistics.median(samples),
        "p95_seconds": float(np.percentile(samples, 95)),
    }


def make_scan(count: int) -> np.ndarray:
    per_body = (count + 1) // 2
    side = int(np.ceil(per_body ** (1.0 / 3.0)))
    axis = np.arange(side, dtype=np.float64)
    points = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), axis=-1).reshape(-1, 3)
    points = points[:per_body]
    rng = np.random.default_rng(42)
    first = points + rng.uniform(-0.04, 0.04, points.shape)
    second = points + np.array([side + 4.0, 0.0, 0.0])
    second += rng.uniform(-0.04, 0.04, second.shape)
    return np.vstack([first, second[:count - len(first)]])


def profile_python_reference(
    points: np.ndarray, radius: float, min_points: int
) -> list[dict[str, object]]:
    profiler = cProfile.Profile()
    profiler.runcall(python_component_labels, points, radius, min_points)
    stats = cast(Any, pstats.Stats(profiler))
    rows = sorted(stats.stats.items(), key=lambda item: item[1][3], reverse=True)[:8]
    return [
        {
            "function": f"{Path(filename).name}:{line}({name})",
            "calls": calls,
            "cumulative_seconds": cumulative,
        }
        for (filename, line, name), (_primitive_calls, calls, _total, cumulative, _callers) in rows
    ]


def benchmark(sizes: list[int], runs: int) -> dict[str, object]:
    if not rust_geometry.is_rust_available():
        raise RuntimeError("Rust geometry library is unavailable")
    radius = 1.15
    min_points = 30
    results: list[dict[str, object]] = []
    for size in sizes:
        points = make_scan(size)
        python_labels = python_component_labels(points, radius, min_points)
        rust_labels = rust_geometry.connected_components_fast(points, radius, min_points)
        if rust_labels is None or not np.array_equal(python_labels, rust_labels):
            raise AssertionError(f"Component labels diverged at {size} points")
        cpu = measure(lambda: python_component_labels(points, radius, min_points), runs)
        rust = measure(
            lambda: rust_geometry.connected_components_fast(points, radius, min_points), runs
        )
        results.append(
            {
                "point_count": size,
                "component_count": int(rust_labels.max()) + 1,
                "parity_verified": True,
                "python_ckdtree_bfs": cpu,
                "rust_spatial_hash": rust,
                "speedup": cpu["median_seconds"] / rust["median_seconds"],
            }
        )

    points = make_scan(max(sizes))
    original_rust_lib = rust_geometry._get_rust_lib
    try:
        rust_geometry._get_rust_lib = lambda: None
        python_result = AssemblySeparator(radius, min_points).segment_assembly(points)
        python_full = measure(
            lambda: AssemblySeparator(radius, min_points).segment_assembly(points), runs
        )
    finally:
        rust_geometry._get_rust_lib = original_rust_lib
    rust_result = AssemblySeparator(radius, min_points).segment_assembly(points)
    if (
        python_result["status"] != rust_result["status"]
        or len(python_result["bodies"]) != len(rust_result["bodies"])
        or not np.array_equal(python_result["body_labels"], rust_result["body_labels"])
    ):
        raise AssertionError("Full segmentation labels diverged")
    for python_body, rust_body in zip(python_result["bodies"], rust_result["bodies"]):
        if (
            python_body["point_count"] != rust_body["point_count"]
            or python_body["family"] != rust_body["family"]
            or not np.allclose(python_body["centroid"], rust_body["centroid"])
            or not np.isclose(python_body["confidence"], rust_body["confidence"])
            or not np.allclose(
                python_body["bounding_box_extents"],
                rust_body["bounding_box_extents"],
                rtol=0,
                atol=0,
            )
        ):
            raise AssertionError("Full segmentation body result diverged")
    rust_full = measure(
        lambda: AssemblySeparator(radius, min_points).segment_assembly(points), runs
    )
    profile_points = make_scan(max(sizes))
    return {
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": sys.version.split()[0],
            "rust_version": rust_geometry.rust_version(),
        },
        "workload": {
            "kind": "deterministic jittered 3D unit lattice",
            "cluster_radius": radius,
            "minimum_body_points": min_points,
            "runs_after_warmup": runs,
        },
        "clustering": results,
        "python_reference_profile": {
            "point_count": len(profile_points),
            "top_cumulative_functions": profile_python_reference(
                profile_points, radius, min_points
            ),
        },
        "full_assembly_segmentation": {
            "point_count": len(points),
            "body_count": rust_result["body_count"],
            "parity_verified": True,
            "python_fallback": python_full,
            "rust": rust_full,
            "speedup": python_full["median_seconds"] / rust_full["median_seconds"],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[1_000, 10_000, 40_000])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "reports" / "rust_assembly_clustering_2026-11-29.json",
    )
    args = parser.parse_args()
    report = benchmark(args.sizes, args.runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
