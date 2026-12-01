from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.viewer_preview import sample_point_cloud_feature_aware

pytestmark = pytest.mark.unit


@pytest.fixture
def centroid_lib(monkeypatch):
    dll = os.environ.get("SCAN2CAD_TEST_PREVIEW_DLL")
    lib = ctypes.CDLL(dll) if dll else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_neighbor_centroid_deltas", None) if lib else None
    if native is None:
        pytest.skip("Native neighbor centroid export unavailable")
    native.argtypes = [
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
    ]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    return lib


@pytest.mark.parametrize("count,k", [(5, 4), (100, 5), (5000, 15)])
def test_native_centroid_matches_numpy_for_strided_inputs(centroid_lib, count, k):
    rng = np.random.default_rng(42)
    points = rng.normal(size=(count, 3))[::-1]
    indices = rng.integers(0, count, (count, k), dtype=np.int64)[:, ::-1]
    expected = points[indices].mean(axis=1) - points
    actual = rust_geometry.neighbor_centroid_deltas_rust(points, indices)
    assert actual is not None
    assert np.array_equal(actual, expected)


@pytest.mark.parametrize("scale", [1e-100, 1.0, 1e99])
def test_native_centroid_matches_numpy_across_scales(centroid_lib, scale):
    rng = np.random.default_rng(99)
    points = rng.uniform(-scale, scale, size=(5000, 3))
    indices = rng.integers(0, len(points), (len(points), 15), dtype=np.int64)
    expected = points[indices].mean(axis=1) - points
    actual = rust_geometry.neighbor_centroid_deltas_rust(points, indices)
    assert actual is not None
    assert np.array_equal(actual, expected)


@pytest.mark.parametrize("neighbors", range(1, 16))
def test_native_centroid_adversarial_magnitudes(centroid_lib, neighbors):
    rng = np.random.default_rng(20261201 + neighbors)
    values = np.array([0.0, -0.0, 5e-324, -5e-324, 1e-200, -1e-200, 1.0, -1.0, 1e99, -1e99])
    points = rng.choice(values, size=(4096, 3))
    indices = rng.integers(0, len(points), size=(len(points), neighbors))
    with np.errstate(under="ignore"):
        expected = points[indices].mean(axis=1) - points
        actual = rust_geometry.neighbor_centroid_deltas_rust(points, indices)
    assert actual is not None
    assert np.array_equal(actual.view(np.uint64), expected.view(np.uint64))


def test_native_centroid_bridge_falls_back_when_unavailable(monkeypatch):
    points = np.zeros((5, 3))
    indices = np.zeros((5, 4), dtype=np.int64)
    for lib in (
        None,
        object(),
        SimpleNamespace(s2c_rust_neighbor_centroid_deltas=lambda *args: -1),
    ):
        monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        assert rust_geometry.neighbor_centroid_deltas_rust(points, indices) is None


@pytest.mark.parametrize("mode", ["native", "rejected"])
def test_preview_native_dispatch_matches_fallback(centroid_lib, monkeypatch, mode):
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    original = rust_geometry.neighbor_centroid_deltas_rust
    calls = []

    def observe(*args):
        calls.append(True)
        return None if mode == "rejected" else original(*args)

    monkeypatch.setattr(rust_geometry, "neighbor_centroid_deltas_rust", observe)
    points = np.random.default_rng(42).normal(size=(10_000, 3))
    actual = sample_point_cloud_feature_aware(points, max_points=500)
    assert calls
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = sample_point_cloud_feature_aware(points, max_points=500)
    assert actual == expected


@pytest.mark.parametrize("count", [5_000, 49_999])
def test_preview_native_dispatch_skips_small_cold_input(
    centroid_lib, monkeypatch, count
):
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: False)
    monkeypatch.setattr(
        rust_geometry,
        "neighbor_centroid_deltas_rust",
        lambda *args: pytest.fail("cold small preview must use NumPy"),
    )
    points = np.random.default_rng(42).normal(size=(count, 3))
    sample_point_cloud_feature_aware(points, max_points=500)


def test_preview_native_dispatch_at_cold_threshold(centroid_lib, monkeypatch):
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: False)
    original = rust_geometry.neighbor_centroid_deltas_rust
    calls = []

    def observe(*args):
        calls.append(True)
        return original(*args)

    monkeypatch.setattr(rust_geometry, "neighbor_centroid_deltas_rust", observe)
    points = np.random.default_rng(42).normal(size=(50_000, 3))
    actual = sample_point_cloud_feature_aware(points, max_points=500)
    assert calls
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    assert actual == sample_point_cloud_feature_aware(points, max_points=500)


@pytest.mark.parametrize(
    "indices",
    [
        np.zeros((5, 4), dtype=float),
        np.full((5, 4), -1),
        np.full((5, 4), 5),
        np.zeros((4, 4), dtype=int),
        np.zeros((5, 16), dtype=int),
    ],
)
def test_native_centroid_rejects_bad_indices_before_loading(monkeypatch, indices):
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: pytest.fail("must validate before loading DLL"),
    )
    assert (
        rust_geometry.neighbor_centroid_deltas_rust(np.zeros((5, 3)), indices) is None
    )
