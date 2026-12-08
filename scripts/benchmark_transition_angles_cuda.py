"""Screen CUDA face-angle math; production dispatch is intentionally absent."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

import numpy as np
import torch


def cpu_angles(normals: np.ndarray, adjacency: np.ndarray) -> np.ndarray:
    left, right = adjacency.T
    alignments = np.abs(np.einsum("ij,ij->i", normals[left], normals[right]))
    result = np.degrees(np.arccos(np.clip(alignments, -1.0, 1.0)))
    return np.asarray(result)


def cuda_angles(normals: np.ndarray, adjacency: np.ndarray) -> np.ndarray:
    normals = np.require(normals, dtype=np.float64, requirements=["C", "W"])
    adjacency = np.require(adjacency, dtype=np.int64, requirements=["C", "W"])
    device = torch.device("cuda")
    normals_gpu = torch.as_tensor(normals, device=device)
    adjacency_gpu = torch.as_tensor(adjacency, device=device)
    dot = torch.sum(
        normals_gpu[adjacency_gpu[:, 0]] * normals_gpu[adjacency_gpu[:, 1]], dim=1
    ).abs()
    angles = torch.rad2deg(torch.acos(dot.clamp(-1.0, 1.0)))
    result = angles.cpu().numpy()
    uncertain = torch.stack(
        [(angles - threshold).abs() <= 1e-10 for threshold in (0.1, 1.0, 35.0)]
    ).any(dim=0)
    indices = torch.nonzero(uncertain).flatten().cpu().numpy()
    if len(indices):
        left, right = adjacency[indices].T
        alignments = np.abs(np.einsum("ij,ij->i", normals[left], normals[right]))
        result[indices] = np.degrees(np.arccos(np.clip(alignments, -1.0, 1.0)))
    return result


def main() -> None:
    if not torch.cuda.is_available():
        raise SystemExit("CUDA unavailable")
    rng = np.random.default_rng(0x5CA2CAD)
    cases = []
    for pair_count in (65_536, 262_144):
        normal_count = pair_count // 4
        normals = rng.normal(size=(normal_count, 3)).astype(np.float64)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        adjacency = rng.integers(0, normal_count, size=(pair_count, 2), dtype=np.int64)
        thresholds = (0.1, 1.0, 35.0)
        angles = np.deg2rad(
            np.array(
                [
                    0.1 - 1e-12,
                    0.1,
                    0.1 + 1e-12,
                    1.0 - 1e-12,
                    1.0,
                    1.0 + 1e-12,
                    35.0 - 1e-12,
                    35.0,
                    35.0 + 1e-12,
                ]
            )
        )
        for index, angle in enumerate(angles):
            normals[index * 2] = [1.0, 0.0, 0.0]
            normals[index * 2 + 1] = [np.cos(angle), np.sin(angle), 0.0]
            adjacency[index] = (index * 2, index * 2 + 1)
        expected = cpu_angles(normals, adjacency)
        actual = cuda_angles(normals, adjacency)
        parity = all(
            np.array_equal(actual <= threshold, expected <= threshold)
            for threshold in thresholds
        )
        cpu_samples: list[float] = []
        cuda_samples: list[float] = []
        for repeat in range(21):
            order = ("cpu", "cuda") if repeat % 2 == 0 else ("cuda", "cpu")
            for backend in order:
                started = time.perf_counter()
                values = (
                    cpu_angles(normals, adjacency)
                    if backend == "cpu"
                    else cuda_angles(normals, adjacency)
                )
                if backend == "cuda":
                    torch.cuda.synchronize()
                (cpu_samples if backend == "cpu" else cuda_samples).append(
                    time.perf_counter() - started
                )
                if any(
                    not np.array_equal(values <= threshold, expected <= threshold)
                    for threshold in thresholds
                ):
                    parity = False
        cpu_median = statistics.median(cpu_samples)
        cuda_median = statistics.median(cuda_samples)
        cases.append(
            {
                "adjacent_face_pairs": pair_count,
                "exact_cutoff_parity": parity,
                "cpu_median_ms": cpu_median * 1000,
                "cuda_median_ms_including_transfers_ms": cuda_median * 1000,
                "cuda_speedup": cpu_median / cuda_median,
            }
        )
    report = {
        "benchmark": "CUDA face-angle kernel screen (not end-to-end)",
        "runtime": torch.__version__,
        "cuda": torch.version.cuda,
        "device": torch.cuda.get_device_name(0),
        "repeats_per_backend": 21,
        "includes_host_to_device_and_result_transfers": True,
        "production_dispatch": False,
        "cases": cases,
    }
    path = Path(
        "docs/superpowers/evidence/transition-angles-cuda-stage-screen-2026-11-30.json"
    )
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not all(case["exact_cutoff_parity"] for case in cases):
        raise SystemExit("CPU/CUDA face-angle cutoff parity failed")


if __name__ == "__main__":
    main()
