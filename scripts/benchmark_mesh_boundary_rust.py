from __future__ import annotations

import argparse
import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np

from scan2cad_recovery import auto_cleaning, rust_geometry


BoundaryDispatch = Callable[[np.ndarray, int], tuple[np.ndarray, np.ndarray] | None]


def make_grid(cells: int) -> tuple[np.ndarray, np.ndarray]:
    side = cells + 1
    x, y = np.meshgrid(np.arange(side), np.arange(side), indexing="xy")
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    grid = np.arange(side * side).reshape(side, side)
    faces = np.empty((cells * cells * 2, 3), dtype=np.int64)
    faces[0::2] = np.column_stack((grid[:-1, :-1].ravel(), grid[:-1, 1:].ravel(), grid[1:, 1:].ravel()))
    faces[1::2] = np.column_stack((grid[:-1, :-1].ravel(), grid[1:, 1:].ravel(), grid[1:, :-1].ravel()))
    return vertices, faces


def measure(
    function: Callable[[], list[list[int]]], runs: int
) -> tuple[list[float], list[list[list[int]]]]:
    timings: list[float] = []
    values: list[list[list[int]]] = []
    for _ in range(runs):
        start = time.perf_counter()
        result = function()
        timings.append((time.perf_counter() - start) * 1000)
        values.append(result)
    return timings, values


def disable_boundary_dispatch(_faces: np.ndarray, _vertex_count: int) -> None:
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--output", type=Path, default=Path("docs/superpowers/evidence/mesh-boundary-rust-2026-11-29.json"))
    args = parser.parse_args()
    dispatch = cast(
        BoundaryDispatch, getattr(auto_cleaning, "mesh_boundary_successors_fast")
    )
    results = []
    try:
        for cells in (22, 71, 224):
            vertices, faces = make_grid(cells)
            setattr(
                auto_cleaning, "mesh_boundary_successors_fast", disable_boundary_dispatch
            )
            try:
                expected = auto_cleaning.find_mesh_boundary_loops(vertices, faces)
                cpu_times, cpu_values = measure(lambda: auto_cleaning.find_mesh_boundary_loops(vertices, faces), args.runs)
            finally:
                setattr(auto_cleaning, "mesh_boundary_successors_fast", dispatch)
            rust_times, rust_values = measure(lambda: auto_cleaning.find_mesh_boundary_loops(vertices, faces), args.runs)
            parity = all(value == expected for value in cpu_values + rust_values)
            results.append({
                "grid_cells_per_side": cells,
                "vertices": len(vertices),
                "faces": len(faces),
                "boundary_edges": len(expected[0]) if expected else 0,
                "runs": args.runs,
                "python_cpu_ms": cpu_times,
                "rust_dispatch_ms": rust_times,
                "python_cpu_median_ms": statistics.median(cpu_times),
                "python_cpu_p95_ms": float(np.percentile(cpu_times, 95)),
                "rust_dispatch_median_ms": statistics.median(rust_times),
                "rust_dispatch_p95_ms": float(np.percentile(rust_times, 95)),
                "speedup": statistics.median(cpu_times) / statistics.median(rust_times),
                "exact_parity": parity,
            })
    finally:
        setattr(auto_cleaning, "mesh_boundary_successors_fast", dispatch)
    output = {
        "benchmark": "mesh boundary loop detection; same in-memory open planar grids; warm cache; Python CPU fallback vs production Rust dispatch",
        "python": __import__("sys").version.split()[0],
        "numpy": np.__version__,
        "rust_library": str(rust_geometry._find_rust_library()),
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
