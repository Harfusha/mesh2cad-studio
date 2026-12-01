from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry

pytestmark = pytest.mark.unit


def test_plane_score_bridge_falls_back_when_native_is_unavailable(monkeypatch):
    points = np.zeros((3, 3))
    planes = np.array([[1.0, 0.0, 0.0, 0.0]])
    for lib in (None, object()):
        monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        assert rust_geometry.plane_scores_guarded_rust(points, planes, 0.1) is None


def test_plane_score_bridge_falls_back_on_native_rejection(monkeypatch):
    lib = SimpleNamespace(s2c_rust_plane_scores_guarded=lambda *args: -1)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    assert (
        rust_geometry.plane_scores_guarded_rust(np.zeros((3, 3)), np.zeros((1, 4)), 0.1)
        is None
    )


@pytest.fixture
def scorer():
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
    return native


@pytest.mark.parametrize("scale", [1e-300, 1e-150, 1.0, 1e150, 1e300])
def test_guarded_score_matches_numpy_or_requests_recalculation(scorer, scale):
    rng = np.random.default_rng(20261205)
    unflagged = 0
    for iteration in range(300):
        points = rng.normal(size=(64, 3)) * scale
        normal = rng.normal(size=3)
        normal /= np.linalg.norm(normal)
        offset = float(rng.normal() * scale)
        plane = np.array([[*normal, offset]])
        distances = np.abs(np.dot(points, normal) + offset)
        threshold = (
            float(distances[int(rng.integers(len(points)))])
            if iteration % 2 == 0
            else float(rng.uniform(0, 2) * scale)
        )
        expected = int(np.count_nonzero(distances <= threshold))
        counts = np.empty(1, dtype=np.uintp)
        flags = np.empty(1, dtype=np.uint8)
        status = scorer(
            points.ctypes.data,
            points.size,
            plane.ctypes.data,
            plane.size,
            threshold,
            counts.ctypes.data,
            1,
            flags.ctypes.data,
            1,
        )
        assert status == 0
        assert flags[0] in (0, 1)
        assert flags[0] or int(counts[0]) == expected
        unflagged += int(flags[0] == 0)
        if iteration % 2 == 0:
            assert flags[0] == 1
    assert unflagged > 0


def test_plane_score_bridge_recomputes_boundary_scores(scorer, monkeypatch):
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: SimpleNamespace(s2c_rust_plane_scores_guarded=scorer),
    )
    rng = np.random.default_rng(99)
    points = rng.normal(size=(500, 3))
    planes = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
    threshold = abs(points[17, 0])
    counts = rust_geometry.plane_scores_guarded_rust(points, planes, threshold)
    expected = [
        np.count_nonzero(np.abs(np.dot(points, p[:3]) + p[3]) <= threshold)
        for p in planes
    ]
    assert counts is not None
    assert counts.tolist() == expected


@pytest.mark.parametrize("scale", [1e-300, 1.0, 1e300])
def test_plane_score_bridge_matches_numpy_with_cancellation_and_mixed_candidates(
    scorer, monkeypatch, scale
):
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: SimpleNamespace(s2c_rust_plane_scores_guarded=scorer),
    )
    rng = np.random.default_rng(814)
    points = rng.normal(size=(1_000, 3)) * scale
    normals = rng.normal(size=(80, 3))
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    offsets = -np.einsum("ij,ij->i", normals, points[:80])
    planes = np.column_stack((normals, offsets))
    threshold = abs(float(np.dot(points[10], normals[10]) + offsets[10]))
    actual = rust_geometry.plane_scores_guarded_rust(points, planes, threshold)
    expected = [
        np.count_nonzero(np.abs(np.dot(points, p[:3]) + p[3]) <= threshold)
        for p in planes
    ]
    assert actual is not None
    assert actual.tolist() == expected


@pytest.mark.parametrize("threshold", [-1.0, float("nan"), float("inf")])
def test_plane_score_bridge_rejects_bad_threshold(monkeypatch, threshold):
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: pytest.fail("must validate before loading DLL"),
    )
    assert (
        rust_geometry.plane_scores_guarded_rust(
            np.zeros((3, 3)), np.zeros((1, 4)), threshold
        )
        is None
    )


@pytest.mark.parametrize(
    "points, planes",
    [
        (np.zeros((3, 2)), np.zeros((1, 4))),
        (np.zeros((3, 3)), np.zeros((1, 3))),
        (np.array([[float("nan"), 0.0, 0.0]]), np.zeros((1, 4))),
        (np.zeros((3, 3)), np.array([[2.0, 0.0, 0.0, 0.0]])),
    ],
)
def test_plane_score_bridge_rejects_invalid_arrays(monkeypatch, points, planes):
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: pytest.fail("must validate before loading DLL"),
    )
    assert rust_geometry.plane_scores_guarded_rust(points, planes, 0.1) is None
