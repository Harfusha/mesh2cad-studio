from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import torch

from scan2cad_recovery import gpu_metrology, rust_geometry


def _mesh(side: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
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
    stride = max(1, (side - 1) // 32)
    query_x, query_y = np.meshgrid(axis[::stride], axis[::stride], indexing="xy")
    points = np.column_stack(
        (query_x.ravel(), query_y.ravel(), np.full(query_x.size, 0.1))
    )
    return vertices, faces, points


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rust-dll", type=Path, required=True)
    parser.add_argument("--side", type=int, default=65)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.side < 3 or args.repeats < 3 or not args.rust_dll.is_file():
        parser.error("side >= 3, repeats >= 3 and an existing Rust DLL are required")

    vertices, faces, points = _mesh(args.side)
    inspector = gpu_metrology.GPUMetrologyInspector(device=torch.device("cpu"))

    def run_without_rust() -> dict[str, Any]:
        with patch.object(rust_geometry, "_get_rust_lib", return_value=None):
            return inspector.compute_deviation(points, vertices, faces)

    def run_with_rust() -> dict[str, Any]:
        with (
            patch.object(rust_geometry, "_RUST_LIB", None),
            patch.object(rust_geometry, "_find_rust_library", lambda: args.rust_dll),
        ):
            return inspector.compute_deviation(points, vertices, faces)

    baseline = run_without_rust()
    candidate = run_with_rust()
    np.testing.assert_allclose(
        candidate["distances"], baseline["distances"], rtol=1e-12, atol=1e-12
    )
    if (
        candidate["performance_profile"]["exact_triangle_evaluations"]
        != baseline["performance_profile"]["exact_triangle_evaluations"]
    ):
        raise AssertionError("CPU candidate changed the exact evaluation count")

    python_times: list[float] = []
    rust_times: list[float] = []
    for _ in range(args.repeats):
        started = time.perf_counter()
        reference = run_without_rust()
        python_times.append(time.perf_counter() - started)
        started = time.perf_counter()
        actual = run_with_rust()
        rust_times.append(time.perf_counter() - started)
        np.testing.assert_allclose(
            actual["distances"], reference["distances"], rtol=1e-12, atol=1e-12
        )

    python_median = statistics.median(python_times)
    rust_median = statistics.median(rust_times)
    report = {
        "schema_version": 1,
        "benchmark": "CPU metrology exact point-triangle candidate search",
        "vertex_count": int(len(vertices)),
        "face_count": int(len(faces)),
        "query_point_count": int(len(points)),
        "exact_triangle_evaluations": int(
            candidate["performance_profile"]["exact_triangle_evaluations"]
        ),
        "repeats": args.repeats,
        "python_seconds": python_times,
        "rust_seconds": rust_times,
        "python_median_seconds": python_median,
        "rust_median_seconds": rust_median,
        "median_speedup": python_median / rust_median,
        "parity": "exact CPU distance output within 1e-12 mm; exact evaluation counts",
        "rust_library": str(args.rust_dll.resolve()),
    }
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
