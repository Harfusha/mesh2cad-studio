"""Paired exact-output screen for SciPy k-NN query worker counts."""

from __future__ import annotations

import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree as SciPyKDTree  # type: ignore[import-untyped]

from scan2cad_recovery import auto_cleaning


class QueryWorkers:
    def __init__(self, points: np.ndarray, workers: int) -> None:
        self._tree = SciPyKDTree(points)
        self._workers = workers

    def query(self, *args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("workers", self._workers)
        return self._tree.query(*args, **kwargs)


def equal_outputs(
    left: tuple[np.ndarray, np.ndarray, dict[str, Any]],
    right: tuple[np.ndarray, np.ndarray, dict[str, Any]],
) -> bool:
    if not np.array_equal(left[0], right[0]) or not np.array_equal(left[1], right[1]):
        return False
    return all(
        np.array_equal(left[2][key], value)
        if isinstance(value, np.ndarray)
        else left[2][key] == value
        for key, value in right[2].items()
    )


def main() -> None:
    rng = np.random.default_rng(20261130)
    worker_counts = (1, 2, 4, -1)
    results: dict[str, Any] = {
        "seed": 20261130,
        "repeats": 5,
        "worker_counts": list(worker_counts),
        "cases": [],
    }
    original_tree: Any = getattr(auto_cleaning, "cKDTree")
    try:
        for count in (1_000, 2_500, 5_000, 7_500, 10_000, 50_000, 200_000):
            points = rng.normal(size=(count, 3))
            samples: dict[int, list[float]] = {
                workers: [] for workers in worker_counts
            }
            reference = None
            for repeat in range(5):
                order = worker_counts if repeat % 2 == 0 else worker_counts[::-1]
                for workers in order:
                    setattr(
                        auto_cleaning,
                        "cKDTree",
                        lambda values, w=workers: QueryWorkers(values, w),
                    )
                    started = time.perf_counter()
                    output = auto_cleaning.statistical_outlier_removal(points)
                    samples[workers].append(time.perf_counter() - started)
                    if reference is None:
                        reference = output
                    else:
                        assert equal_outputs(reference, output), (
                            f"output mismatch for n={count}, workers={workers}"
                        )
            serial = statistics.median(samples[1])
            results["cases"].append(
                {
                    "points": count,
                    "exact_output_parity": True,
                    "median_seconds": {
                        str(workers): statistics.median(samples[workers])
                        for workers in worker_counts
                    },
                    "speedup_vs_workers_1": {
                        str(workers): serial / statistics.median(samples[workers])
                        for workers in worker_counts
                    },
                    "samples_seconds": {
                        str(workers): samples[workers] for workers in worker_counts
                    },
                }
            )
    finally:
        setattr(auto_cleaning, "cKDTree", original_tree)

    stress_points = [rng.normal(size=(50_000, 3)) for _ in range(4)]
    stress_results: dict[int, list[float]] = {
        workers: [] for workers in worker_counts
    }
    stress_reference = [
        auto_cleaning.statistical_outlier_removal(points) for points in stress_points
    ]
    for repeat in range(5):
        order = worker_counts if repeat % 2 == 0 else worker_counts[::-1]
        for workers in order:
            setattr(
                auto_cleaning,
                "cKDTree",
                lambda values, w=workers: QueryWorkers(values, w),
            )
            started = time.perf_counter()
            with ThreadPoolExecutor(max_workers=len(stress_points)) as executor:
                outputs = list(
                    executor.map(
                        auto_cleaning.statistical_outlier_removal, stress_points
                    )
                )
            stress_results[workers].append(time.perf_counter() - started)
            assert all(
                equal_outputs(expected, actual)
                for expected, actual in zip(stress_reference, outputs)
            )
    setattr(auto_cleaning, "cKDTree", original_tree)
    stress_medians = {
        str(workers): statistics.median(stress_results[workers])
        for workers in worker_counts
    }
    results["four_concurrent_50k_scans"] = {
        "exact_output_parity": True,
        "median_seconds": stress_medians,
        "speedup_vs_workers_1": {
            str(workers): stress_medians["1"] / stress_medians[str(workers)]
            for workers in worker_counts
        },
        "samples_seconds": {
            str(workers): stress_results[workers] for workers in worker_counts
        },
    }

    path = Path(
        "docs/superpowers/evidence/statistical-outlier-workers-screen-2026-11-30.json"
    )
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
