"""Compare packaged and candidate indexed Rust metrology end to end."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import torch

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

if TYPE_CHECKING or __package__:
    from scripts.benchmark_metrology_cuda_scaling import _grid
else:
    from benchmark_metrology_cuda_scaling import _grid

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = (
    ROOT
    / "docs"
    / "superpowers"
    / "evidence"
    / "point-triangle-rust-parallel-2026-11-30.json"
)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def benchmark(
    baseline_path: Path, candidate_path: Path, sides: list[int], repeats: int
) -> dict[str, Any]:
    libraries = {
        "packaged": ctypes.CDLL(str(baseline_path)),
        "parallel_candidate": ctypes.CDLL(str(candidate_path)),
    }
    original_loader = rust_geometry._get_rust_lib
    cases = []
    try:
        for side in sides:
            vertices, faces, points = _grid(side)
            durations: dict[str, list[float]] = {name: [] for name in libraries}
            expected = None
            exact_evaluations = None
            for run in range(repeats + 1):
                order = (
                    ("packaged", "parallel_candidate")
                    if run % 2 == 0
                    else ("parallel_candidate", "packaged")
                )
                for name in order:
                    def get_selected_library(selected: str = name) -> ctypes.CDLL:
                        return libraries[selected]

                    rust_geometry._get_rust_lib = get_selected_library
                    started = time.perf_counter()
                    actual = GPUMetrologyInspector(
                        device=torch.device("cpu")
                    ).compute_deviation(points, vertices, faces)
                    elapsed = time.perf_counter() - started
                    evaluations = actual["performance_profile"][
                        "exact_triangle_evaluations"
                    ]
                    if expected is None:
                        expected = actual["distances"]
                        exact_evaluations = evaluations
                    else:
                        np.testing.assert_allclose(
                            actual["distances"], expected, rtol=1e-12, atol=1e-12
                        )
                        assert evaluations == exact_evaluations
                    if run:
                        durations[name].append(elapsed)

            medians = {
                name: statistics.median(samples) for name, samples in durations.items()
            }
            cases.append(
                {
                    "grid_side": side,
                    "vertex_count": len(vertices),
                    "face_count": len(faces),
                    "query_point_count": len(points),
                    "exact_triangle_evaluations": exact_evaluations,
                    "input_sha256": hashlib.sha256(
                        vertices.tobytes() + faces.tobytes() + points.tobytes()
                    ).hexdigest(),
                    "repeats": repeats,
                    "packaged_seconds": durations["packaged"],
                    "parallel_candidate_seconds": durations["parallel_candidate"],
                    "packaged_median_seconds": medians["packaged"],
                    "parallel_candidate_median_seconds": medians["parallel_candidate"],
                    "speedup": medians["packaged"] / medians["parallel_candidate"],
                    "distance_parity_atol_mm": 1e-12,
                    "distance_parity_passed": True,
                    "evaluation_count_parity_passed": True,
                }
            )
    finally:
        rust_geometry._get_rust_lib = original_loader

    return {
        "schema_version": 1,
        "benchmark": "full CPU metrology with packaged versus parallel indexed Rust",
        "device": "NVIDIA GeForce RTX 5070 Ti; CPU execution",
        "torch": torch.__version__,
        "cuda_runtime": torch.version.cuda,
        "cpu_logical_count": __import__("os").cpu_count(),
        "baseline_library": str(baseline_path),
        "baseline_sha256": _digest(baseline_path),
        "candidate_library": str(candidate_path),
        "candidate_sha256": _digest(candidate_path),
        "warmup_runs_per_path": 1,
        "parity": "distance arrays allclose at 1e-12 mm and exact candidate evaluation counts",
        "cases": cases,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-library", type=Path, required=True)
    parser.add_argument(
        "--candidate-library", type=Path, default=rust_geometry._find_rust_library()
    )
    parser.add_argument("--sides", type=int, nargs="+", default=[65, 129, 257, 513])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    if args.repeats < 3 or any(side < 3 for side in args.sides):
        parser.error("repeats must be >= 3 and grid sides >= 3")
    if not args.baseline_library.is_file():
        parser.error("baseline Rust library is missing")
    if args.candidate_library is None or not args.candidate_library.is_file():
        parser.error("candidate Rust library is missing")

    report = benchmark(
        args.baseline_library.resolve(),
        args.candidate_library.resolve(),
        args.sides,
        args.repeats,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
