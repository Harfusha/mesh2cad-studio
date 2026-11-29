"""Parity and matched timing for dual-contouring per-cell QEF solving."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import runpy
import statistics
import time
from pathlib import Path

import numpy as np
from scan2cad_recovery.rust_geometry import rust_version

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("--runs must be at least 3")

    surface = importlib.import_module("scan2cad_recovery.adaptive.backends.surface_backends")
    native_solver = surface.solve_cell_qef_batch_rust
    cells = []

    def capture_and_fallback(qef_cells):
        cells.extend(
            tuple(np.array(value, dtype=np.float64, copy=True) for value in cell)
            for cell in qef_cells
        )
        return None

    surface.solve_cell_qef_batch_rust = capture_and_fallback
    try:
        scenario = runpy.run_path(str(ROOT / "tests" / "test_adaptive_reconstruction_e2e.py"))
        scenario["test_t01_scan_plus_four_photos_auto_registration"]()
    finally:
        surface.solve_cell_qef_batch_rust = native_solver
    if len(cells) < 64:
        raise RuntimeError(f"Expected representative QEF batch; captured {len(cells)} cells")

    reference = lambda: np.vstack([surface._solve_cell_qef(*cell) for cell in cells])
    candidate = lambda: native_solver(cells)
    expected = reference()
    actual = candidate()
    if actual is None:
        raise RuntimeError("The compiled Rust QEF ABI is unavailable")
    if not np.allclose(actual, expected, rtol=1e-7, atol=1e-7):
        delta = float(np.max(np.abs(actual - expected)))
        raise AssertionError(f"Rust QEF parity failed; max absolute error={delta}")

    def measure_pair(reference_solve, rust_solve):
        reference_solve()
        rust_solve()
        reference_times = []
        rust_times = []
        for run in range(args.runs):
            order = (reference_solve, rust_solve) if run % 2 == 0 else (rust_solve, reference_solve)
            for solve in order:
                started = time.perf_counter()
                solve()
                elapsed = time.perf_counter() - started
                (reference_times if solve is reference_solve else rust_times).append(elapsed)
        return reference_times, rust_times

    reference_times, rust_times = measure_pair(reference, candidate)

    reference_median = statistics.median(reference_times)
    rust_median = statistics.median(rust_times)
    crossover = []
    for size in sorted(set([1, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, len(cells)])):
        subset = cells[:size]
        ref_times, native_times = measure_pair(
            lambda subset=subset: np.vstack([surface._solve_cell_qef(*cell) for cell in subset]),
            lambda subset=subset: native_solver(subset),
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
