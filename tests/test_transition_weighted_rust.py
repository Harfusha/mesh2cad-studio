from __future__ import annotations

import ctypes
import json
import os
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.reconstruction import geometric_evidence
from scan2cad_recovery.reconstruction.geometric_evidence import _weighted_transition_average
from test_general_primitive_evidence import _extruded_rounded_profile
import trimesh

pytestmark = pytest.mark.unit


@pytest.fixture
def weighted_lib(monkeypatch):
    path = os.environ.get("SCAN2CAD_TEST_WEIGHTED_DLL")
    lib = ctypes.CDLL(path) if path else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_weighted_face_pairs", None) if lib else None
    if native is None:
        pytest.skip("Native weighted face-pair export unavailable")
    native.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                       ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    return lib


def test_weighted_face_pairs_match_numpy_bits_with_strides_and_extremes(weighted_lib):
    rng = np.random.default_rng(42)
    samples = np.array([0.0, -0.0, 5e-324, -5e-324, 1e-200, -1e-200, 1.0, -1.0, 1e99, -1e99])
    values = rng.choice(samples, size=(1000, 3, 2, 3))[::-1]
    weights = rng.choice([0.0, 5e-324, 1e-200, 1.0, 1e99], size=(1000, 2))
    weights[(weights == 0).all(axis=1), 0] = 1.0
    with np.errstate(under="ignore"):
        expected = np.array([[_weighted_transition_average(v, w) for v in group] for group, w in zip(values, weights)])
        actual = rust_geometry.weighted_face_pairs_rust(values, weights)
    assert actual is not None
    np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))


def test_weighted_face_pairs_decline_invalid_and_unavailable(monkeypatch):
    values = np.ones((2, 3, 2, 3))
    weights = np.ones((2, 2))
    for lib in (None, object(), SimpleNamespace(s2c_rust_weighted_face_pairs=lambda *_: -1)):
        monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        assert rust_geometry.weighted_face_pairs_rust(values, weights) is None
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    assert rust_geometry.weighted_face_pairs_rust(values.astype(np.float32), weights) is None
    assert rust_geometry.weighted_face_pairs_rust(values, np.zeros_like(weights)) is None
    assert rust_geometry.weighted_face_pairs_rust(values, np.full_like(weights, np.nan)) is None
    assert rust_geometry.weighted_face_pairs_rust(values, -weights) is None
    assert rust_geometry.weighted_face_pairs_rust(values * 1e101, weights) is None
    assert rust_geometry.weighted_face_pairs_rust(values, weights[:, :1]) is None
    with np.errstate(under="raise"):
        assert rust_geometry.weighted_face_pairs_rust(values, weights) is None


@pytest.mark.parametrize("orientation", [-1.0, 0.0, 1.0])
def test_native_two_face_detector_matches_fallback(weighted_lib, monkeypatch, orientation):
    part = _extruded_rounded_profile(groove=False)
    mesh = trimesh.util.concatenate([part.copy().apply_translation((i * 100, 0, 0)) for i in range(110)])
    args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.area_faces),
            np.asarray(mesh.face_adjacency), np.asarray(mesh.face_normals), orientation, 0.1)
    monkeypatch.setattr(geometric_evidence, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(geometric_evidence, "weighted_face_pairs_rust", lambda *_: None)
    expected = geometric_evidence._detect_mesh_transition_evidence(*args)
    calls = []
    def observe(*args):
        result = rust_geometry.weighted_face_pairs_rust(*args)
        calls.append(result is not None)
        return result
    monkeypatch.setattr(geometric_evidence, "weighted_face_pairs_rust", observe)
    actual = geometric_evidence._detect_mesh_transition_evidence(*args)
    assert calls == [True]
    if orientation == 1.0:
        assert expected[0]
    encode = lambda obj: json.dumps(obj, sort_keys=True, default=lambda value: value.tolist())
    assert encode(actual) == encode(expected)


def test_two_face_batch_declines_strict_floating_point_mode(monkeypatch):
    monkeypatch.setattr(geometric_evidence, "rust_library_loaded", lambda: True)
    def forbidden(*_args):
        raise AssertionError("native path must not run")
    monkeypatch.setattr(geometric_evidence, "weighted_face_pairs_rust", forbidden)
    with np.errstate(under="raise"):
        result = geometric_evidence._two_face_transition_averages(
            np.arange(256), np.arange(0, 257, 2), np.ones(256),
            np.ones((256, 3)), np.ones((256, 3)), np.ones((256, 3)), 1.0,
        )
    assert result == {}
