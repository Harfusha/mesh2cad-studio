from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import numpy as np

from scan2cad_recovery import mesh_sections, rust_geometry

T = TypeVar("T")
SectionResult = tuple[np.ndarray, int, int]

def _grid_mesh(side: int) -> tuple[np.ndarray, np.ndarray]:
    axis = np.linspace(-1.0, 1.0, side, dtype=np.float64)
    x, y = np.meshgrid(axis, axis, indexing="xy")
    z = np.sin(x * 7.3) * np.cos(y * 5.1)
    vertices = np.column_stack((x.ravel(), y.ravel(), z.ravel()))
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
    return vertices, faces


def _timed(function: Callable[[], T]) -> tuple[float, T]:
    started = time.perf_counter()
    result = function()
    return time.perf_counter() - started, result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rust-dll", required=True, type=Path)
    parser.add_argument("--grid-side", type=int, default=129)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.grid_side < 2 or args.repeats < 3 or not args.rust_dll.is_file():
        parser.error(
            "grid-side >= 2, repeats >= 3 and an existing Rust DLL are required"
        )

    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: args.rust_dll
    vertices, faces = _grid_mesh(args.grid_side)
    origin = np.zeros(3, dtype=np.float64)
    normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    def reference() -> SectionResult:
        return mesh_sections._section_segments_python(
            vertices, faces, origin, normal, 1e-12
        )

    def candidate() -> SectionResult | None:
        return rust_geometry.section_segments_rust(
            vertices, faces, origin, normal, 1e-12
        )
    expected = reference()
    actual = candidate()
    if actual is None:
        raise RuntimeError("Rust section-segment ABI is unavailable")
    np.testing.assert_allclose(actual[0], expected[0], rtol=0.0, atol=1e-12)
    if actual[1:] != expected[1:]:
        raise AssertionError("Rust section counters differ from the Python reference")

    python_times: list[float] = []
    rust_times: list[float] = []
    for _ in range(args.repeats):
        elapsed, result = _timed(reference)
        python_times.append(elapsed)
        np.testing.assert_allclose(result[0], expected[0], rtol=0.0, atol=1e-12)
        started = time.perf_counter()
        candidate_result = candidate()
        elapsed = time.perf_counter() - started
        rust_times.append(elapsed)
        if candidate_result is None:
            raise RuntimeError("Rust section-segment ABI is unavailable")
        np.testing.assert_allclose(candidate_result[0], expected[0], rtol=0.0, atol=1e-12)

    medians = statistics.median(python_times), statistics.median(rust_times)
    report: dict[str, Any] = {
        "schema_version": 1,
        "benchmark": "mesh plane section segments",
        "grid_side": args.grid_side,
        "face_count": int(len(faces)),
        "output_segment_count": int(len(expected[0])),
        "coplanar_face_count": expected[1],
        "ambiguous_face_count": expected[2],
        "repeats": args.repeats,
        "python_seconds": python_times,
        "rust_seconds": rust_times,
        "python_median_seconds": medians[0],
        "rust_median_seconds": medians[1],
        "median_speedup": medians[0] / medians[1],
        "parity": "exact counts; coordinates within 1e-12 mm",
        "rust_library": str(args.rust_dll.resolve()),
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + os.linesep, encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
