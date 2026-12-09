from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import scipy.spatial  # type: ignore[import-untyped]
import torch

from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

if TYPE_CHECKING or __package__:
    from scripts.benchmark_metrology_cuda_scaling import _grid
else:
    from benchmark_metrology_cuda_scaling import _grid

ROOT = Path(__file__).resolve().parents[1]


def _run(
    points: np.ndarray, vertices: np.ndarray, faces: np.ndarray, workers: int
) -> dict[str, Any]:
    base_tree = scipy.spatial.cKDTree

    class WorkerTree:
        def __init__(self, data: np.ndarray) -> None:
            self._tree = base_tree(data)

        def query(
            self, points: np.ndarray, *, k: int = 1, workers: int = 1
        ) -> Any:
            return self._tree.query(points, k=k, workers=workers_override)

        def query_ball_point(
            self,
            points: np.ndarray,
            radius: float,
            *,
            workers: int = 1,
            return_length: bool = False,
            return_sorted: bool | None = None,
        ) -> Any:
            return self._tree.query_ball_point(
                points,
                radius,
                workers=workers_override,
                return_length=return_length,
                return_sorted=return_sorted,
            )

    original_tree = scipy.spatial.cKDTree
    workers_override = workers
    scipy.spatial.cKDTree = WorkerTree
    try:
        return GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
            points, vertices, faces
        )
    finally:
        scipy.spatial.cKDTree = original_tree


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sides", type=int, nargs="+", default=[65, 129, 257, 513])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs/superpowers/evidence/metrology-query-workers-2026-11-30.json",
    )
    args = parser.parse_args()
    if args.repeats < 3 or any(side < 3 for side in args.sides):
        parser.error("repeats must be >= 3 and all grid sides >= 3")

    cases: list[dict[str, object]] = []
    for side in args.sides:
        vertices, faces, points = _grid(side)
        input_hash = hashlib.sha256(
            vertices.tobytes() + faces.tobytes() + points.tobytes()
        ).hexdigest()
        outputs = {
            workers: _run(points, vertices, faces, workers) for workers in (1, -1)
        }
        np.testing.assert_allclose(
            outputs[1]["distances"], outputs[-1]["distances"], rtol=1e-12, atol=1e-12
        )
        expected_count = outputs[1]["performance_profile"]["exact_triangle_evaluations"]
        assert (
            outputs[-1]["performance_profile"]["exact_triangle_evaluations"]
            == expected_count
        )
        samples: dict[int, list[float]] = {1: [], -1: []}
        for repeat in range(args.repeats):
            order = (1, -1) if repeat % 2 == 0 else (-1, 1)
            for workers in order:
                started = time.perf_counter()
                result = _run(points, vertices, faces, workers)
                samples[workers].append(time.perf_counter() - started)
                np.testing.assert_allclose(
                    result["distances"], outputs[1]["distances"], rtol=1e-12, atol=1e-12
                )
                assert (
                    result["performance_profile"]["exact_triangle_evaluations"]
                    == expected_count
                )
        serial = statistics.median(samples[1])
        parallel = statistics.median(samples[-1])
        cases.append(
            {
                "grid_side": side,
                "query_point_count": len(points),
                "face_count": len(faces),
                "exact_triangle_evaluations": expected_count,
                "input_sha256": input_hash,
                "workers_1_seconds": samples[1],
                "workers_all_seconds": samples[-1],
                "workers_1_median_seconds": serial,
                "workers_all_median_seconds": parallel,
                "all_worker_speedup": serial / parallel,
                "distance_parity": True,
                "candidate_count_parity": True,
            }
        )
    report = {
        "schema_version": 1,
        "benchmark": "CPU exact metrology cKDTree worker scaling",
        "revision": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
        "torch": torch.__version__,
        "cuda_runtime": torch.version.cuda,
        "cpu_logical_count": os.cpu_count(),
        "repeats": args.repeats,
        "parity": "distance arrays within 1e-12 mm and exact candidate-evaluation counts",
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
