from __future__ import annotations

import ctypes
import os

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.auto_cleaning import snap_points_to_cad_primitives

pytestmark = pytest.mark.integration


def test_rust_plane_snap_matches_numpy_and_preserves_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dll = os.environ.get("SCAN2CAD_TEST_PLANE_DLL")
    lib = ctypes.CDLL(dll) if dll else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_plane_scores_guarded", None) if lib else None
    if native is None:
        pytest.skip("Guarded plane-score export unavailable")
    native.argtypes = [
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    calculate = rust_geometry.plane_scores_guarded_rust
    calls = []

    def observe(
        input_points: np.ndarray,
        planes: np.ndarray,
        threshold: float,
    ) -> np.ndarray | None:
        result = calculate(input_points, planes, threshold)
        calls.append(result is not None)
        return result

    monkeypatch.setattr(rust_geometry, "plane_scores_guarded_rust", observe)
    rng = np.random.default_rng(42)
    points = rng.uniform(-20, 20, (10_000, 3))
    points[:, 2] = 5.0 + rng.normal(0, 0.05, len(points))
    original = points.copy()
    actual, metrics = snap_points_to_cad_primitives(points, distance_threshold_mm=0.2)
    assert calls and all(calls)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected, expected_metrics = snap_points_to_cad_primitives(
        points, distance_threshold_mm=0.2
    )
    assert np.array_equal(actual, expected)
    assert metrics == expected_metrics
    assert np.array_equal(points, original)
    assert metrics["planes_snapped"] > 0
