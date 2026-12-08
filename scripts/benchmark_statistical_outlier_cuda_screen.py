"""Paired CPU/CUDA statistical outlier removal screen with exact mask parity."""

from __future__ import annotations

import json
from pathlib import Path
import statistics
import time
from typing import Any

import numpy as np
import torch

from scan2cad_recovery.auto_cleaning import statistical_outlier_removal
from scan2cad_recovery.gpu_pointcloud import gpu_knn
from scan2cad_recovery.gpu_runtime import cuda_is_usable


def _cloud(count: int) -> np.ndarray:
    rng = np.random.default_rng(20261130 + count)
    point_count = count - max(10, count // 1000)
    points = rng.normal(0.0, 5.0, size=(point_count, 3))
    outliers = rng.uniform(100.0, 200.0, size=(count - point_count, 3))
    return np.vstack((points, outliers))


def _cuda_sor(
    points: np.ndarray, k_neighbors: int = 16, std_ratio: float = 2.0
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    device = torch.device("cuda")
    source = torch.as_tensor(points, dtype=torch.float64, device=device)
    distances = torch.empty(len(points), dtype=torch.float64, device=device)
    k = min(k_neighbors + 1, len(points))
    for start in range(0, len(points), 2048):
        stop = min(start + 2048, len(points))
        topk, _ = gpu_knn(
            source[start:stop],
            k,
            reference_points=source,
            query_indices=torch.arange(start, stop, device=device),
            query_chunk_size=2048,
            reference_chunk_size=4096,
            algorithm="tiled",
            use_tree_cache=False,
        )
        distances[start:stop] = topk[:, 1:].mean(dim=1)
    mean_distance = distances.mean()
    std_distance = distances.std(unbiased=False)
    cutoff = mean_distance + std_ratio * std_distance
    mask = (distances <= cutoff).cpu().numpy()
    metrics = {
        "initial_points": len(points),
        "retained_points": int(mask.sum()),
        "removed_outliers": int((~mask).sum()),
        "inlier_mask": mask,
        "outlier_ratio": float((~mask).sum() / len(points)),
        "mean_neighbor_dist_mm": float(mean_distance.cpu()),
        "std_neighbor_dist_mm": float(std_distance.cpu()),
        "cutoff_distance_mm": float(cutoff.cpu()),
    }
    return points[mask], points[~mask], metrics


def _equal_outputs(
    left: tuple[np.ndarray, np.ndarray, dict[str, Any]],
    right: tuple[np.ndarray, np.ndarray, dict[str, Any]],
) -> bool:
    if not np.array_equal(left[0], right[0]) or not np.array_equal(left[1], right[1]):
        return False
    return all(
        np.array_equal(left[2][key], value)
        if isinstance(value, np.ndarray)
        else np.isclose(left[2][key], value, rtol=0.0, atol=1e-12)
        if isinstance(value, float)
        else left[2][key] == value
        for key, value in right[2].items()
    )


def benchmark(repeats: int = 5) -> dict[str, Any]:
    result: dict[str, Any] = {
        "cuda_usable": bool(cuda_is_usable(torch)),
        "torch_version": torch.__version__,
        "device_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "repeats": repeats,
        "cases": [],
    }
    if not result["cuda_usable"]:
        return result

    _cuda_sor(_cloud(256))
    torch.cuda.synchronize()
    for count in (1_000, 5_000, 10_000, 50_000):
        points = _cloud(count)
        samples: dict[str, list[float]] = {"cpu": [], "cuda": []}
        for repeat in range(repeats):
            order = ("cpu", "cuda") if repeat % 2 == 0 else ("cuda", "cpu")
            outputs: dict[str, tuple[np.ndarray, np.ndarray, dict[str, Any]]] = {}
            for method in order:
                torch.cuda.synchronize()
                started = time.perf_counter()
                outputs[method] = (
                    statistical_outlier_removal(points)
                    if method == "cpu"
                    else _cuda_sor(points)
                )
                torch.cuda.synchronize()
                samples[method].append(time.perf_counter() - started)
            assert _equal_outputs(outputs["cpu"], outputs["cuda"]), (
                f"output mismatch for n={count}"
            )
        cpu_median = statistics.median(samples["cpu"])
        cuda_median = statistics.median(samples["cuda"])
        result["cases"].append(
            {
                "points": count,
                "exact_output_parity": True,
                "cpu_median_seconds": cpu_median,
                "cuda_median_seconds": cuda_median,
                "speedup": cpu_median / cuda_median,
                "cpu_samples_seconds": samples["cpu"],
                "cuda_samples_seconds": samples["cuda"],
            }
        )
    return result


def main() -> None:
    result = benchmark()
    output = Path(
        "docs/superpowers/evidence/statistical-outlier-cuda-screen-2026-11-30.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
