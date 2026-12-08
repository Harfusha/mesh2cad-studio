"""Measure bounded validation search and fallback in isolated Windows processes."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
import trimesh

from scan2cad_recovery import rust_geometry, scan_cleaning, triangle_distance
from scan2cad_recovery.adaptive import validation
from scan2cad_recovery.adaptive.contracts import Candidate


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def memory() -> dict[str, int]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(MemoryCounters),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    value = MemoryCounters()
    value.cb = ctypes.sizeof(value)
    if not psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(value), value.cb
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "working_set": int(value.WorkingSetSize),
        "peak_working_set": int(value.PeakWorkingSetSize),
        "private_bytes": int(value.PrivateUsage),
        "peak_pagefile": int(value.PeakPagefileUsage),
    }


def child(mode: str, point_count: int) -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "dist/codex-validation-precision-native-20261201/release/scan2cad_geometry_core.dll"
    )
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    mesh = trimesh.Trimesh(
        vertices=[[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 1.0, 0.0]],
        faces=np.tile([[0, 1, 2]], (5000, 1)),
        process=False,
    )
    points = np.column_stack(
        [
            np.linspace(-0.1, 0.1, point_count),
            np.zeros(point_count),
            np.full(point_count, 0.1),
        ]
    )
    original_search = scan_cleaning._closest_surface_distances
    original_pair = triangle_distance.point_triangle_distances_safe
    original_native = rust_geometry.point_triangle_distances_rust
    observed = {
        "search_calls": 0,
        "incomplete_points": 0,
        "max_pair_batch": 0,
        "native_success": 0,
        "native_fallback": 0,
    }

    def search(
        points: NDArray[np.float64],
        triangles: NDArray[np.float64],
        **kwargs: Any,
    ) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
        distances, complete = original_search(points, triangles, **kwargs)
        observed["search_calls"] += 1
        observed["incomplete_points"] += int(np.count_nonzero(~complete))
        return distances, complete

    def pair(
        points: NDArray[np.float64], triangles: NDArray[np.float64]
    ) -> NDArray[np.float64]:
        observed["max_pair_batch"] = max(observed["max_pair_batch"], len(points))
        return original_pair(points, triangles)

    def native(*args: Any, **kwargs: Any) -> NDArray[np.float64] | None:
        value = None if mode == "cpu" else original_native(*args, **kwargs)
        observed["native_fallback" if value is None else "native_success"] += 1
        return value

    scan_cleaning._closest_surface_distances = search
    triangle_distance.point_triangle_distances_safe = pair
    rust_geometry.point_triangle_distances_rust = native
    before = memory()
    try:
        start = time.perf_counter()
        result = validation._source_surface_distances(
            Candidate(id="memory-stress", geometry_ref=mesh), points, points
        )
        elapsed = (time.perf_counter() - start) * 1000
        after = memory()
    finally:
        scan_cleaning._closest_surface_distances = original_search
        triangle_distance.point_triangle_distances_safe = original_pair
        rust_geometry.point_triangle_distances_rust = original_native
    np.testing.assert_allclose(result, 0.1, rtol=0, atol=1e-12)
    assert observed["search_calls"] == 1
    assert observed["incomplete_points"] == point_count
    assert observed["max_pair_batch"] <= 64 * 2048
    assert (
        (observed["native_success"] > 0)
        if mode == "native"
        else (observed["native_fallback"] > 0 and observed["native_success"] == 0)
    )
    print(
        json.dumps(
            {
                "mode": mode,
                "points": point_count,
                "faces": len(mesh.faces),
                "elapsed_ms": elapsed,
                "before": before,
                "after": after,
                "peak_working_set_increase": max(
                    0, after["peak_working_set"] - before["peak_working_set"]
                ),
                "observed": observed,
                "result_sha256": hashlib.sha256(result.tobytes()).hexdigest(),
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", choices=("native", "cpu"))
    parser.add_argument("--points", type=int, default=128)
    args = parser.parse_args()
    if args.child:
        child(args.child, args.points)
        return
    root = Path(__file__).resolve().parents[1]
    child_env = {
        **os.environ,
        "CUDA_VISIBLE_DEVICES": "-1",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
    child_env.pop("PYTHONPATH", None)
    results = []
    for mode in ("native", "cpu"):
        for size in (32, 128):
            run = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--child",
                    mode,
                    "--points",
                    str(size),
                ],
                cwd=root,
                env=child_env,
                capture_output=True,
                text=True,
                check=False,
            )
            if run.returncode:
                raise RuntimeError(f"{mode}/{size} failed: {run.stderr[-4000:]}")
            results.append(json.loads(run.stdout.splitlines()[-1]))
    for size in (32, 128):
        by_mode = {r["mode"]: r for r in results if r["points"] == size}
        assert by_mode["native"]["result_sha256"] == by_mode["cpu"]["result_sha256"]
    report = {
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "scan_cleaning_sha256": hashlib.sha256(
            Path(scan_cleaning.__file__).read_bytes()
        ).hexdigest(),
        "triangle_distance_sha256": hashlib.sha256(
            Path(triangle_distance.__file__).read_bytes()
        ).hexdigest(),
        "dll_sha256": hashlib.sha256(
            (
                root
                / "dist/codex-validation-precision-native-20261201/release/scan2cad_geometry_core.dll"
            ).read_bytes()
        ).hexdigest(),
        "results": results,
        "limits": "Windows process peak includes imports and prior allocations; peak increase is a lower bound, not isolated allocation. Identical overlapping synthetic faces force full fallback; not a physical scan, installed app or GPU/VR.",
    }
    (
        root
        / "docs/superpowers/evidence/validation-surface-memory-stress-reuse-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
