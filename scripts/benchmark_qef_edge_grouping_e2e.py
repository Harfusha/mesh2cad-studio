"""Measure complete dual-contouring output with Rust and Python edge grouping."""

from __future__ import annotations

import json
import statistics
import time

import numpy as np

from scan2cad_recovery.adaptive.backends import surface_backends


def cube_surface(samples: int = 24) -> tuple[np.ndarray, np.ndarray]:
    axis = np.linspace(-1.0, 1.0, samples)
    points, normals = [], []
    for normal_axis in range(3):
        other_axes = [index for index in range(3) if index != normal_axis]
        for sign in (-1.0, 1.0):
            grid_a, grid_b = np.meshgrid(axis, axis, indexing="ij")
            face = np.zeros((grid_a.size, 3), dtype=np.float64)
            face[:, normal_axis] = sign
            face[:, other_axes[0]] = grid_a.ravel()
            face[:, other_axes[1]] = grid_b.ravel()
            points.append(face)
            normals.append(np.tile(np.eye(3)[normal_axis] * sign, (len(face), 1)))
    return np.vstack(points), np.vstack(normals)


def main() -> None:
    points, normals = cube_surface()
    native_group = surface_backends.qef_edge_cell_groups_rust
    edge_count = 0

    def count_edges(coords, axes, resolution):
        nonlocal edge_count
        edge_count = len(coords)
        return native_group(coords, axes, resolution)

    surface_backends.qef_edge_cell_groups_rust = count_edges
    try:
        native_mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
    finally:
        surface_backends.qef_edge_cell_groups_rust = native_group

    surface_backends.qef_edge_cell_groups_rust = lambda *_: None
    try:
        fallback_mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
    finally:
        surface_backends.qef_edge_cell_groups_rust = native_group
    np.testing.assert_array_equal(native_mesh.vertices, fallback_mesh.vertices)
    np.testing.assert_array_equal(native_mesh.faces, fallback_mesh.faces)

    timings = {"python_fallback": [], "rust_ffi": []}
    for _ in range(7):
        start = time.perf_counter()
        surface_backends.qef_edge_cell_groups_rust = lambda *_: None
        try:
            mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
        finally:
            surface_backends.qef_edge_cell_groups_rust = native_group
        timings["python_fallback"].append((time.perf_counter() - start) * 1000)
        np.testing.assert_array_equal(mesh.vertices, native_mesh.vertices)

        start = time.perf_counter()
        mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
        timings["rust_ffi"].append((time.perf_counter() - start) * 1000)
        np.testing.assert_array_equal(mesh.vertices, native_mesh.vertices)

    print(json.dumps({
        "points": len(points),
        "sign_changing_edges": edge_count,
        "vertices": len(native_mesh.vertices),
        "faces": len(native_mesh.faces),
        "watertight": bool(native_mesh.is_watertight),
        "correctness_parity": True,
        "median_ms": {name: round(statistics.median(values), 4) for name, values in timings.items()},
        "p95_ms": {name: round(float(np.percentile(values, 95)), 4) for name, values in timings.items()},
        "speedup": round(statistics.median(timings["python_fallback"]) / statistics.median(timings["rust_ffi"]), 3),
    }, indent=2))


if __name__ == "__main__":
    main()
