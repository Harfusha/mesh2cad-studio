"""Parity and matched timing for dual-contouring per-cell QEF solving."""
from __future__ import annotations

import argparse
import cProfile
import importlib
import json
import os
import platform
import pstats
import runpy
import statistics
import time
from pathlib import Path
from typing import Callable, Protocol, cast

import cv2
import numpy as np
from scan2cad_recovery.adaptive.photogrammetry import CameraParameters
from scan2cad_recovery.rust_geometry import rust_version

ROOT = Path(__file__).resolve().parents[1]
QefCell = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
RenderInput = tuple[np.ndarray, np.ndarray, CameraParameters, int, int]


class ProfileStats(Protocol):
    total_tt: float
    stats: dict[tuple[str, int, str], tuple[int, int, float, float, object]]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--rust-dll", type=Path)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("--runs must be at least 3")

    if args.rust_dll:
        import scan2cad_recovery.rust_geometry as rust_geometry

        rust_geometry._find_rust_library = lambda: args.rust_dll
    surface = importlib.import_module("scan2cad_recovery.adaptive.backends.surface_backends")
    native_solver: Callable[[list[QefCell]], np.ndarray | None] = cast(
        Callable[[list[QefCell]], np.ndarray | None],
        getattr(surface, "solve_cell_qef_batch_rust"),
    )
    native_grouped_solver: Callable[..., np.ndarray | None] = cast(
        Callable[..., np.ndarray | None], getattr(surface, "qef_cell_grouped_rust")
    )
    cad = importlib.import_module("scan2cad_recovery.adaptive.backends.cad_backends")
    native_renderer: Callable[
        [np.ndarray, np.ndarray, CameraParameters, int, int, np.ndarray | None],
        np.ndarray | None,
    ] = cast(Callable[..., np.ndarray | None], getattr(cad, "_render_box_silhouette_mask"))
    cells: list[QefCell] = []
    grouped_inputs: list[np.ndarray | int] = []
    render_inputs: list[RenderInput] = []

    def capture_and_fallback(qef_cells: list[QefCell]) -> None:
        cells.extend(
            (
                np.array(cell[0], dtype=np.float64, copy=True),
                np.array(cell[1], dtype=np.float64, copy=True),
                np.array(cell[2], dtype=np.float64, copy=True),
                np.array(cell[3], dtype=np.float64, copy=True),
            )
            for cell in qef_cells
        )
        return None

    def capture_grouped_and_fallback(*inputs: object) -> None:
        for value in inputs:
            if isinstance(value, np.ndarray):
                grouped_inputs.append(np.array(value, copy=True))
            elif isinstance(value, int):
                grouped_inputs.append(value)
            else:
                raise TypeError(f"Unexpected grouped QEF input: {type(value).__name__}")

    def capture_render(
        center: np.ndarray,
        dims: np.ndarray,
        cam: CameraParameters,
        height: int,
        width: int,
        rvec: np.ndarray | None = None,
    ) -> np.ndarray | None:
        render_inputs.append((center.copy(), dims.copy(), cam, height, width))
        return native_renderer(center, dims, cam, height, width, rvec)

    setattr(surface, "solve_cell_qef_batch_rust", capture_and_fallback)
    setattr(surface, "qef_cell_grouped_rust", capture_grouped_and_fallback)
    setattr(cad, "_render_box_silhouette_mask", capture_render)
    try:
        scenario = runpy.run_path(str(ROOT / "tests" / "test_adaptive_reconstruction_e2e.py"))
        t01 = cast(Callable[[], None], scenario["test_t01_scan_plus_four_photos_auto_registration"])
        t01()
    finally:
        setattr(surface, "solve_cell_qef_batch_rust", native_solver)
        setattr(surface, "qef_cell_grouped_rust", native_grouped_solver)
        setattr(cad, "_render_box_silhouette_mask", native_renderer)
    if len(cells) < 64:
        raise RuntimeError(f"Expected representative QEF batch; captured {len(cells)} cells")

    reference: Callable[[], np.ndarray] = lambda: np.vstack(
        [surface._solve_cell_qef(*cell) for cell in cells]
    )
    candidate: Callable[[], np.ndarray | None] = lambda: native_solver(cells)
    expected = reference()
    actual = candidate()
    if actual is None:
        raise RuntimeError("The compiled Rust QEF ABI is unavailable")
    if not np.allclose(actual, expected, rtol=1e-7, atol=1e-7):
        delta = float(np.max(np.abs(actual - expected)))
        raise AssertionError(f"Rust QEF parity failed; max absolute error={delta}")

    if len(grouped_inputs) != 9:
        raise RuntimeError(f"Expected grouped QEF inputs; captured {len(grouped_inputs)} values")
    grouped_actual = native_grouped_solver(*grouped_inputs)
    if grouped_actual is None:
        raise RuntimeError("The compiled grouped Rust QEF ABI is unavailable")
    grouped_delta = float(np.max(np.abs(grouped_actual - actual)))
    if not np.allclose(grouped_actual, actual, rtol=0, atol=1e-12):
        raise AssertionError(f"Grouped Rust QEF parity failed; max absolute error={grouped_delta}")

    rvecs: dict[int, np.ndarray] = {
        id(cam): cv2.Rodrigues(cam.r_mat)[0] for _, _, cam, _, _ in render_inputs
    }

    def render_reference(
        center: np.ndarray,
        dims: np.ndarray,
        cam: CameraParameters,
        height: int,
        width: int,
    ) -> np.ndarray | None:
        half = dims * 0.5
        corners = np.array(
            [
                [center[0] + sx * half[0], center[1] + sy * half[1], center[2] + sz * half[2]]
                for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)
            ],
            dtype=np.float64,
        )
        camera_points = (cam.r_mat @ corners.T + cam.t_vec.reshape(3, 1)).T
        if np.any(camera_points[:, 2] <= 5.0):
            return None
        rotation, _ = cv2.Rodrigues(cam.r_mat)
        projected, _ = cv2.projectPoints(corners, rotation, cam.t_vec, cam.k_matrix, cam.dist_coeffs)
        hull = cv2.convexHull(np.round(projected.reshape(-1, 2)).astype(np.int32))
        mask = np.zeros((height, width), dtype=np.uint8)
        cv2.fillConvexPoly(mask, hull, 255)
        return mask

    def render_cached(
        center: np.ndarray,
        dims: np.ndarray,
        cam: CameraParameters,
        height: int,
        width: int,
    ) -> np.ndarray | None:
        return native_renderer(center, dims, cam, height, width, rvecs[id(cam)])

    render_reference_times: list[float] = []
    render_cached_times: list[float] = []
    for sample in render_inputs:
        expected_mask = render_reference(*sample)
        actual_mask = render_cached(*sample)
        if expected_mask is None:
            if actual_mask is not None:
                raise AssertionError("Cached silhouette renderer output differs from reference")
        elif actual_mask is None or not np.array_equal(expected_mask, actual_mask):
            raise AssertionError("Cached silhouette renderer output differs from reference")
    for run in range(args.runs):
        order = (render_reference, render_cached) if run % 2 == 0 else (render_cached, render_reference)
        for render in order:
            started = time.perf_counter()
            for sample in render_inputs:
                render(*sample)
            elapsed = time.perf_counter() - started
            (render_reference_times if render is render_reference else render_cached_times).append(elapsed)

    profiler = cProfile.Profile()
    profiler.runcall(t01)
    profile_stats = cast(ProfileStats, pstats.Stats(profiler))
    profile_rows: list[dict[str, str | int | float]] = [
        {
            "file": os.path.relpath(file, ROOT),
            "line": line,
            "function": function,
            "calls": values[1],
            "self_seconds": values[2],
            "cumulative_seconds": values[3],
        }
        for (file, line, function), values in profile_stats.stats.items()
        if str(file).startswith(str(ROOT / "scan2cad_recovery")) and function != "<module>"
    ]

    def measure_pair(
        reference_solve: Callable[[], object], rust_solve: Callable[[], object]
    ) -> tuple[list[float], list[float]]:
        reference_solve()
        rust_solve()
        reference_times: list[float] = []
        rust_times: list[float] = []
        for run in range(args.runs):
            order = (reference_solve, rust_solve) if run % 2 == 0 else (rust_solve, reference_solve)
            for solve in order:
                started = time.perf_counter()
                solve()
                elapsed = time.perf_counter() - started
                (reference_times if solve is reference_solve else rust_times).append(elapsed)
        return reference_times, rust_times

    reference_times, rust_times = measure_pair(reference, candidate)
    _, grouped_rust_times = measure_pair(candidate, lambda: native_grouped_solver(*grouped_inputs))

    reference_median = statistics.median(reference_times)
    rust_median = statistics.median(rust_times)
    crossover: list[dict[str, float | int]] = []
    for size in sorted(set([1, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, len(cells)])):
        subset = cells[:size]

        def solve_reference_subset(subset: list[QefCell] = subset) -> np.ndarray:
            return np.vstack([surface._solve_cell_qef(*cell) for cell in subset])

        def solve_native_subset(
            subset: list[QefCell] = subset,
        ) -> np.ndarray | None:
            return native_solver(subset)

        ref_times, native_times = measure_pair(
            solve_reference_subset,
            solve_native_subset,
        )
        ref_median = statistics.median(ref_times)
        native_median = statistics.median(native_times)
        crossover.append(
            {
                "cell_count": size,
                "python_median_seconds": ref_median,
                "rust_median_seconds": native_median,
                "speedup": ref_median / native_median,
            }
        )
    report = {
        "schema_version": 1,
        "scenario": "T01 scan plus four calibrated photos; captured exact production QEF crossing arrays",
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "rust_engine": rust_version(),
        "runs_per_implementation": args.runs,
        "warmups_per_implementation": 1,
        "cell_count": len(cells),
        "crossing_count": sum(len(cell[0]) for cell in cells),
        "parity_verified": True,
        "max_abs_vertex_delta": float(np.max(np.abs(actual - expected))),
        "python_reference": {
            "median_seconds": reference_median,
            "p95_seconds": float(np.percentile(reference_times, 95)),
        },
        "rust_batch": {
            "median_seconds": rust_median,
            "p95_seconds": float(np.percentile(rust_times, 95)),
        },
        "speedup": reference_median / rust_median,
        "grouped_rust_qef": {
            "median_seconds": statistics.median(grouped_rust_times),
            "p95_seconds": float(np.percentile(grouped_rust_times, 95)),
            "speedup_vs_packed_rust_batch": statistics.median(rust_times) / statistics.median(grouped_rust_times),
            "max_abs_delta_vs_packed_rust_batch": grouped_delta,
        },
        "box_silhouette_renderer": {
            "calls_from_t01": len(render_inputs),
            "parity_verified": True,
            "reference_median_seconds": statistics.median(render_reference_times),
            "cached_vectorized_median_seconds": statistics.median(render_cached_times),
            "speedup": statistics.median(render_reference_times) / statistics.median(render_cached_times),
            "reference_p95_seconds": float(np.percentile(render_reference_times, 95)),
            "cached_vectorized_p95_seconds": float(np.percentile(render_cached_times, 95)),
        },
        "t01_current_rust_profile": {
            "total_seconds": profile_stats.total_tt,
            "top_self": sorted(profile_rows, key=lambda row: row["self_seconds"], reverse=True)[:20],
            "top_cumulative": sorted(profile_rows, key=lambda row: row["cumulative_seconds"], reverse=True)[:20],
        },
        "batch_crossover": crossover,
        "smallest_measured_faster_batch": next(
            (row["cell_count"] for row in crossover if row["speedup"] > 1.0), None
        ),
        "limitations": [
            "Measures the complete packed batch solver call, including Python array packing and ctypes overhead.",
            "This is a solver microbenchmark on real QEF arrays, not a full-pipeline speedup claim.",
        ],
    }
    out = ROOT / "docs" / "superpowers" / "evidence" / "qef-rust-benchmark-2026-11-29.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Evidence: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
