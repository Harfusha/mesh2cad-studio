from __future__ import annotations

import hashlib
import json
import statistics
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

ROOT = Path(__file__).resolve().parents[1]


def _grid(side: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    axis = np.linspace(-1.0, 1.0, side, dtype=np.float64)
    x, y = np.meshgrid(axis, axis, indexing="xy")
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
    row = np.arange(side - 1, dtype=np.int64)[:, None]
    a = row * side + np.arange(side - 1, dtype=np.int64)[None, :]
    b, c, d = a + 1, a + side, a + side + 1
    faces = np.stack(
        (
            np.column_stack((a.ravel(), b.ravel(), d.ravel())),
            np.column_stack((a.ravel(), d.ravel(), c.ravel())),
        ),
        axis=1,
    ).reshape(-1, 3)
    query_axis = axis[::2]
    if query_axis[-1] != axis[-1]:
        query_axis = np.append(query_axis, axis[-1])
    query_x, query_y = np.meshgrid(query_axis, query_axis, indexing="xy")
    points = np.column_stack(
        (query_x.ravel(), query_y.ravel(), np.full(query_x.size, 0.1))
    )
    return vertices, faces, points


def _measure(
    inspector: GPUMetrologyInspector,
    points: np.ndarray,
    vertices: np.ndarray,
    faces: np.ndarray,
    repeats: int,
) -> tuple[dict[str, Any], list[float]]:
    durations = []
    result = None
    for _ in range(repeats):
        if inspector.device.type == "cuda":
            torch.cuda.synchronize()
        started = time.perf_counter()
        result = inspector.compute_deviation(points, vertices, faces)
        if inspector.device.type == "cuda":
            torch.cuda.synchronize()
        durations.append(time.perf_counter() - started)
    assert result is not None
    return result, durations


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sides", type=int, nargs="+", default=[65, 129, 257, 513])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "metrology-cuda-scaling-2026-11-30.json",
    )
    args = parser.parse_args()
    if args.repeats < 3 or any(side < 3 for side in args.sides):
        parser.error("repeats must be >= 3 and all grid sides >= 3")
    if not torch.cuda.is_available():
        parser.error("CUDA is unavailable")

    package_dll = rust_geometry._find_rust_library()
    if package_dll is None:
        raise RuntimeError("Rust geometry runtime DLL is unavailable")
    rust_lib = rust_geometry._get_rust_lib()
    if not rust_lib or not hasattr(rust_lib, "s2c_rust_point_triangle_distances"):
        raise RuntimeError("active Rust runtime lacks point-triangle ABI")

    cpu = GPUMetrologyInspector(device=torch.device("cpu"))
    cuda = GPUMetrologyInspector(device=torch.device("cuda"))
    cases = []
    for side in args.sides:
        vertices, faces, points = _grid(side)
        reference = cpu.compute_deviation(points, vertices, faces)
        actual = cuda.compute_deviation(points, vertices, faces)
        np.testing.assert_allclose(
            actual["distances"], reference["distances"], rtol=1e-12, atol=1e-12
        )
        assert actual["performance_profile"]["exact_triangle_evaluations"] == (
            reference["performance_profile"]["exact_triangle_evaluations"]
        )
        cuda_distances = actual["distances"]
        del reference, actual
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        cpu_result, cpu_times = _measure(cpu, points, vertices, faces, args.repeats)
        cuda_result, cuda_times = _measure(cuda, points, vertices, faces, args.repeats)
        error = float(np.max(np.abs(cuda_result["distances"] - cpu_result["distances"])))
        np.testing.assert_allclose(
            cuda_result["distances"], cpu_result["distances"], rtol=1e-12, atol=1e-12
        )
        exact_evaluations = cpu_result["performance_profile"][
            "exact_triangle_evaluations"
        ]
        assert exact_evaluations == cuda_result["performance_profile"][
            "exact_triangle_evaluations"
        ]
        cpu_median = statistics.median(cpu_times)
        cuda_median = statistics.median(cuda_times)
        cases.append(
            {
                "grid_side": side,
                "vertex_count": int(len(vertices)),
                "face_count": int(len(faces)),
                "query_point_count": int(len(points)),
                "exact_triangle_evaluations": exact_evaluations,
                "max_abs_error": error,
                "cpu_seconds": cpu_times,
                "cuda_seconds": cuda_times,
                "cpu_median_seconds": cpu_median,
                "cuda_median_seconds": cuda_median,
                "cuda_speedup": cpu_median / cuda_median,
                "cuda_peak_allocated_bytes": int(torch.cuda.max_memory_allocated()),
                "cuda_peak_reserved_bytes": int(torch.cuda.max_memory_reserved()),
            }
        )
        del vertices, faces, points, cuda_distances, cpu_result, cuda_result
        torch.cuda.empty_cache()

    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    report = {
        "schema_version": 1,
        "benchmark": "full exact metrology CPU/Rust versus CUDA scale sweep",
        "revision": revision,
        "device": torch.cuda.get_device_name(0),
        "torch": torch.__version__,
        "cuda_runtime": torch.version.cuda,
        "rust_runtime_dll": str(package_dll.resolve()),
        "rust_runtime_sha256": hashlib.sha256(package_dll.read_bytes()).hexdigest(),
        "repeats": args.repeats,
        "parity": "distance arrays within 1e-12 mm; exact triangle evaluation counts",
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
