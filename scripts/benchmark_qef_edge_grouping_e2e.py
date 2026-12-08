"""Measure complete dual-contouring output with Rust and Python topology loops."""

from __future__ import annotations

import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np

from scan2cad_recovery.adaptive.backends import surface_backends
from scan2cad_recovery.rust_geometry import rust_version

ROOT = Path(__file__).resolve().parents[1]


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
    native_group = getattr(surface_backends, "qef_edge_cell_groups_rust")
    native_grouped_qef = getattr(surface_backends, "qef_cell_grouped_rust")
    native_faces = getattr(surface_backends, "qef_dual_contouring_faces_rust")
    edge_count = 0

    def count_edges(
        coords: np.ndarray, axes: np.ndarray, resolution: int
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        nonlocal edge_count
        edge_count = len(coords)
        return cast(
            tuple[np.ndarray, np.ndarray, np.ndarray] | None,
            native_group(coords, axes, resolution),
        )

    setattr(surface_backends, "qef_edge_cell_groups_rust", count_edges)
    try:
        native_mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
    finally:
        setattr(surface_backends, "qef_edge_cell_groups_rust", native_group)

    def no_native(*_: Any) -> None:
        return None

    setattr(surface_backends, "qef_edge_cell_groups_rust", no_native)
    try:
        fallback_mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
    finally:
        setattr(surface_backends, "qef_edge_cell_groups_rust", native_group)
    np.testing.assert_array_equal(native_mesh.vertices, fallback_mesh.vertices)
    np.testing.assert_array_equal(native_mesh.faces, fallback_mesh.faces)

    modes = {
        "python_fallback": (no_native, no_native, no_native),
        "rust_group_python_qef_faces": (native_group, no_native, no_native),
        "rust_group_batch_qef_rust_faces": (native_group, no_native, native_faces),
        "rust_full": (native_group, native_grouped_qef, native_faces),
    }
    timings: dict[str, list[float]] = {name: [] for name in modes}
    for run in range(7):
        names = list(modes)
        names = names[run % len(names) :] + names[: run % len(names)]
        for name in names:
            edge_group, grouped_qef, face_emission = modes[name]
            setattr(surface_backends, "qef_edge_cell_groups_rust", edge_group)
            setattr(surface_backends, "qef_cell_grouped_rust", grouped_qef)
            setattr(surface_backends, "qef_dual_contouring_faces_rust", face_emission)
            try:
                start = time.perf_counter()
                mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=32)
                timings[name].append((time.perf_counter() - start) * 1000)
            finally:
                setattr(surface_backends, "qef_edge_cell_groups_rust", native_group)
                setattr(surface_backends, "qef_cell_grouped_rust", native_grouped_qef)
                setattr(surface_backends, "qef_dual_contouring_faces_rust", native_faces)
            np.testing.assert_array_equal(mesh.vertices, native_mesh.vertices)
            np.testing.assert_array_equal(mesh.faces, native_mesh.faces)

    report = {
        "scenario": "dual contouring full topology emission on deterministic 24-sample cube",
        "hardware": {"platform": platform.platform(), "processor": platform.processor()},
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "rust": rust_version()},
        "runs_per_backend": 7,
        "points": len(points),
        "sign_changing_edges": edge_count,
        "vertices": len(native_mesh.vertices),
        "faces": len(native_mesh.faces),
        "watertight": bool(native_mesh.is_watertight),
        "correctness_parity": True,
        "median_ms": {name: round(statistics.median(values), 4) for name, values in timings.items()},
        "p95_ms": {name: round(float(np.percentile(values, 95)), 4) for name, values in timings.items()},
        "speedup_vs_python_fallback": round(statistics.median(timings["python_fallback"]) / statistics.median(timings["rust_full"]), 3),
        "face_emission_speedup_vs_rust_group_batch_qef": round(statistics.median(timings["rust_group_python_qef_faces"]) / statistics.median(timings["rust_group_batch_qef_rust_faces"]), 3),
        "grouped_qef_speedup_vs_rust_group_batch_qef": round(statistics.median(timings["rust_group_python_qef_faces"]) / statistics.median(timings["rust_full"]), 3),
        "timings_ms": timings,
    }
    out = ROOT / "docs" / "superpowers" / "evidence" / "qef-topology-rust-benchmark-2026-11-29.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Evidence: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
