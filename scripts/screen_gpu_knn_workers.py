"""Screen cKDTree worker counts through the production CPU KNN path."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np
import scipy  # type: ignore[import-untyped]
import scipy.spatial  # type: ignore[import-untyped]
import torch

from scan2cad_recovery.gpu_pointcloud import gpu_knn


POINT_COUNT = 100_000
K = 6
WORKER_COUNTS = (1, 2, 4, 8, -1)
MEASURED_ROUNDS = 6


def _run(
    points: torch.Tensor, query_indices: torch.Tensor, workers: int
) -> tuple[torch.Tensor, torch.Tensor]:
    tree_type = scipy.spatial.cKDTree

    class WorkerTree:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._tree = tree_type(*args, **kwargs)

        def query(self, *args: Any, **kwargs: Any) -> Any:
            return self._tree.query(*args, workers=workers, **kwargs)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._tree, name)

    scipy.spatial.cKDTree = WorkerTree
    try:
        return gpu_knn(
            points,
            K,
            query_indices=query_indices,
            algorithm="kdtree",
            use_tree_cache=False,
        )
    finally:
        scipy.spatial.cKDTree = tree_type


def _assert_exact(
    actual: tuple[torch.Tensor, torch.Tensor],
    expected: tuple[torch.Tensor, torch.Tensor],
    workers: int,
) -> None:
    distances, indices = actual
    expected_distances, expected_indices = expected
    if not torch.equal(indices, expected_indices):
        raise AssertionError(f"workers={workers}: nearest-neighbor indices differ")
    if not torch.equal(distances, expected_distances):
        raise AssertionError(f"workers={workers}: nearest-neighbor distances differ")


def run(output: Path) -> dict[str, object]:
    torch.set_num_threads(1)
    rng = np.random.default_rng(20261201)
    point_array = rng.uniform(-100.0, 100.0, size=(POINT_COUNT, 3)).astype(np.float32)
    points = torch.from_numpy(point_array)
    query_indices = torch.arange(POINT_COUNT, dtype=torch.int64)
    input_sha256 = hashlib.sha256(point_array.tobytes()).hexdigest()

    baseline = gpu_knn(
        points,
        K,
        query_indices=query_indices,
        algorithm="kdtree",
        use_tree_cache=False,
    )

    for workers in WORKER_COUNTS:
        _assert_exact(_run(points, query_indices, workers), baseline, workers)

    samples_ms: dict[int, list[float]] = {workers: [] for workers in WORKER_COUNTS}
    for round_index in range(MEASURED_ROUNDS):
        shift = round_index % len(WORKER_COUNTS)
        order = WORKER_COUNTS[shift:] + WORKER_COUNTS[:shift]
        for workers in order:
            started = time.perf_counter_ns()
            actual = _run(points, query_indices, workers)
            samples_ms[workers].append((time.perf_counter_ns() - started) / 1e6)
            _assert_exact(actual, baseline, workers)

    baseline_median = statistics.median(samples_ms[1])
    results: list[dict[str, object]] = []
    for workers in WORKER_COUNTS:
        values = samples_ms[workers]
        median_ms = statistics.median(values)
        results.append(
            {
                "workers": workers,
                "samples_ms": values,
                "median_ms": median_ms,
                "p95_ms": float(np.percentile(values, 95)),
                "speedup_vs_workers_1": baseline_median / median_ms,
                "exact_distance_and_index_parity": True,
            }
        )

    result = {
        "schema_version": 1,
        "candidate": "scipy.spatial.cKDTree.query workers on production gpu_knn CPU path",
        "method": "Identical seeded float32 cloud; fresh tree each call; alternating worker order; six timed rounds after parity warmups.",
        "input": {
            "point_count": POINT_COUNT,
            "query_count": POINT_COUNT,
            "k": K,
            "dtype": str(points.dtype),
            "sha256": input_sha256,
        },
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "logical_cpu_count": os.cpu_count(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "torch": torch.__version__,
            "device": "cpu",
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        },
        "results": results,
        "decision": "No production default change; benchmark only.",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs/superpowers/evidence/gpu-knn-workers-100k-2026-12-01.json",
    )
    args = parser.parse_args()
    print(json.dumps(run(args.output), indent=2))


if __name__ == "__main__":
    main()
