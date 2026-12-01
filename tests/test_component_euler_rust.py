from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import mesh_components, rust_geometry

pytestmark = pytest.mark.unit


@pytest.fixture
def euler_lib(monkeypatch):
    path = os.environ.get("SCAN2CAD_TEST_EULER_DLL")
    lib = ctypes.CDLL(path) if path else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_component_euler", None) if lib else None
    if native is None:
        pytest.skip("Native Euler export unavailable")
    native.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                       ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    return lib


def test_native_euler_matches_random_scalar_oracle(euler_lib):
    rng = np.random.default_rng(42)
    for _ in range(50):
        faces = rng.integers(0, 100, size=(500, 3), dtype=np.uint64) + np.uint64(2**63)
        owners = rng.integers(0, 20, size=500, dtype=np.int64)
        expected = []
        for owner in range(24):
            group = faces[owners == owner]
            vertices = {int(vertex) for vertex in group.reshape(-1)}
            edges = {tuple(sorted((int(face[a]), int(face[b])))) for face in group
                     for a, b in ((0, 1), (1, 2), (2, 0))}
            expected.append(len(vertices) - len(edges) + len(group))
        actual = rust_geometry.component_euler_rust(faces[::-1], owners[::-1], 24)
        assert actual is not None
        assert actual.tolist() == expected


def test_native_euler_declines_invalid_and_unavailable(monkeypatch):
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    owners = np.array([0], dtype=np.int64)
    for lib in (None, object(), SimpleNamespace(s2c_rust_component_euler=lambda *_: -1)):
        monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        assert rust_geometry.component_euler_rust(faces, owners, 1) is None
    assert rust_geometry.component_euler_rust(faces, np.array([1]), 1) is None
    assert rust_geometry.component_euler_rust(np.array([[-1, 0, 1]]), owners, 1) is None
    assert rust_geometry.component_euler_rust(faces, owners, True) is None
    assert rust_geometry.component_euler_rust(faces, np.array([0.0]), 1) is None


def test_euler_signature_native_matches_fallback(euler_lib, monkeypatch):
    count = 2500
    base = np.arange(count, dtype=np.uint64) * 4 + np.uint64(2**63)
    zeros = np.zeros(count, dtype=np.uint64)
    faces = np.vstack((np.column_stack((zeros, base + 1, base + 2)),
                       np.column_stack((zeros, base + 2, base + 3))))
    labels = np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2)
    faces[::13, 1] = faces[::13, 0]
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: False)
    expected = mesh_components.component_euler_signature(faces, labels)
    calls = []
    native = rust_geometry.component_euler_rust
    def observe(*args):
        result = native(*args)
        calls.append(result is not None)
        return result
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(rust_geometry, "component_euler_rust", observe)
    actual = mesh_components.component_euler_signature(faces, labels)
    assert calls == [True]
    assert actual == expected


@pytest.mark.parametrize("mode", ["rejected", "memory_error"])
def test_euler_signature_native_failure_uses_python(monkeypatch, mode):
    count = 2500
    base = np.arange(count, dtype=np.int64)[:, None] * 4
    faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
    labels = np.tile(np.arange(count, dtype=np.int64), 2)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    calls = []
    def fail(*_args):
        calls.append(1)
        if mode == "memory_error":
            raise MemoryError("simulated native allocation failure")
        return None
    monkeypatch.setattr(rust_geometry, "component_euler_rust", fail)
    assert mesh_components.component_euler_signature(faces, labels) == (1,) * count
    assert calls == [1]
