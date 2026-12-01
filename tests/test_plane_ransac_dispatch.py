from __future__ import annotations

import ctypes
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter

pytestmark = pytest.mark.unit


@pytest.fixture
def plane_lib(monkeypatch):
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
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    return lib


@pytest.mark.parametrize("mode", ["native", "rejected"])
def test_plane_dispatch_matches_numpy_and_preserves_rng(plane_lib, monkeypatch, mode):
    data_rng = np.random.default_rng(42)
    points = data_rng.normal(size=(10_000, 3))
    points[:, 2] *= 0.05
    worker = GeometricPointSegmenter(distance_threshold_mm=0.05)
    original = rust_geometry.plane_scores_guarded_rust
    calls = []

    def observe(*args):
        calls.append(True)
        return None if mode == "rejected" else original(*args)

    monkeypatch.setattr(rust_geometry, "plane_scores_guarded_rust", observe)
    rng_native = np.random.default_rng(981)
    result = worker._fit_plane_ransac(points, rng_native)
    assert calls
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    rng_numpy = np.random.default_rng(981)
    expected = worker._fit_plane_ransac(points, rng_numpy)
    assert all(np.array_equal(a, b) for a, b in zip(result, expected))
    assert rng_native.bit_generator.state == rng_numpy.bit_generator.state


@pytest.mark.parametrize(
    "bitgen",
    [
        np.random.PCG64,
        np.random.PCG64DXSM,
        np.random.MT19937,
        np.random.Philox,
        np.random.SFC64,
    ],
)
@pytest.mark.parametrize("rejected", [False, True])
def test_plane_dispatch_preserves_generator_streams(
    plane_lib, monkeypatch, bitgen, rejected
):
    points = np.random.default_rng(42).normal(size=(10_000, 3))
    points[:, 2] *= 0.05
    worker = GeometricPointSegmenter(distance_threshold_mm=0.05)
    original = rust_geometry.plane_scores_guarded_rust
    calls = []

    def observe(*args):
        calls.append(True)
        return None if rejected else original(*args)

    monkeypatch.setattr(rust_geometry, "plane_scores_guarded_rust", observe)
    actual_rng = np.random.Generator(bitgen(981))
    actual = worker._fit_plane_ransac(points, actual_rng)
    assert calls
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected_rng = np.random.Generator(bitgen(981))
    expected = worker._fit_plane_ransac(points, expected_rng)
    assert all(np.array_equal(a, b) for a, b in zip(actual, expected))
    assert np.array_equal(actual_rng.random(32), expected_rng.random(32))


@pytest.mark.parametrize("count", [250, 9_999])
def test_plane_dispatch_skips_small_inputs(plane_lib, monkeypatch, count):
    monkeypatch.setattr(
        rust_geometry,
        "plane_scores_guarded_rust",
        lambda *args: pytest.fail("small inputs must use NumPy"),
    )
    points = np.random.default_rng(3).normal(size=(count, 3))
    GeometricPointSegmenter()._fit_plane_ransac(points, np.random.default_rng(9))


def test_plane_dispatch_preserves_numpy_raise_mode(plane_lib, monkeypatch):
    monkeypatch.setattr(
        rust_geometry,
        "plane_scores_guarded_rust",
        lambda *args: pytest.fail("raise mode must use NumPy"),
    )
    points = np.random.default_rng(3).normal(size=(10_000, 3))
    with np.errstate(over="raise"):
        GeometricPointSegmenter()._fit_plane_ransac(points, np.random.default_rng(9))


def test_plane_dispatch_preserves_float32_behavior(plane_lib, monkeypatch):
    monkeypatch.setattr(
        rust_geometry,
        "plane_scores_guarded_rust",
        lambda *args: pytest.fail("float32 must use NumPy"),
    )
    points = np.random.default_rng(3).normal(size=(10_000, 3)).astype(np.float32)
    GeometricPointSegmenter()._fit_plane_ransac(points, np.random.default_rng(9))


def test_plane_dispatch_concurrent_results_match_scalar(plane_lib, monkeypatch):
    generator = np.random.default_rng(914)
    clouds = []
    for scale in (0.01, 0.05, 0.2, 1.0):
        points = generator.normal(size=(10_000, 3))
        points[:, 2] *= scale
        clouds.append(points)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = [
        GeometricPointSegmenter(distance_threshold_mm=0.05).segment(p) for p in clouds
    ]
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: plane_lib)
    original = rust_geometry.plane_scores_guarded_rust
    call_lock = threading.Lock()
    calls = []

    def observe(*args):
        result = original(*args)
        with call_lock:
            calls.append(result is not None)
        return result

    monkeypatch.setattr(rust_geometry, "plane_scores_guarded_rust", observe)

    def run(index):
        return GeometricPointSegmenter(distance_threshold_mm=0.05).segment(
            clouds[index]
        )

    indices = [i % len(clouds) for i in range(24)]
    with ThreadPoolExecutor(max_workers=4) as executor:
        actual = list(executor.map(run, indices))
    assert len(calls) >= len(indices) and all(calls)
    assert all(result == expected[index] for index, result in zip(indices, actual))
