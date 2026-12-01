from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import mesh_components, rust_geometry

pytestmark = pytest.mark.unit


@pytest.fixture
def full_boundary_lib(monkeypatch):
    path = os.environ.get("SCAN2CAD_TEST_FULL_BOUNDARY_DLL")
    lib = ctypes.CDLL(path) if path else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_full_boundary", None) if lib else None
    if native is None:
        pytest.skip("Full native boundary export unavailable")
    native.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                       ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    return lib


def test_full_boundary_native_matches_existing_for_random_meshes(full_boundary_lib, monkeypatch):
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: False)
    rng = np.random.default_rng(42)
    for iteration in range(50):
        faces = rng.integers(0, 100, size=(500, 3), dtype=np.uint64) + np.uint64(2**63)
        owners = rng.integers(0, 20, size=500, dtype=np.int64)
        owners[:20] = np.arange(20)
        if iteration % 2:
            faces[:, 1] = faces[:, 0] + np.uint64(1)
            faces[:, 2] = faces[:, 0] + np.uint64(2)
            faces = faces + owners.astype(np.uint64)[:, None] * np.uint64(1000)
        try:
            expected = mesh_components.component_boundary_signature(faces, owners)
        except ValueError as exc:
            assert str(exc) == "INVALID_COMPONENT_BOUNDARY_SIGNATURE"
            with pytest.raises(ValueError, match="INVALID_COMPONENT_BOUNDARY_SIGNATURE"):
                rust_geometry.full_boundary_rust(faces, owners, 20)
        else:
            actual = rust_geometry.full_boundary_rust(faces, owners, 20)
            assert actual is not None
            assert tuple(sorted(map(int, actual))) == expected


def test_full_boundary_declines_invalid_and_unavailable(monkeypatch):
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    owners = np.array([0], dtype=np.int64)
    for lib in (None, object(), SimpleNamespace(s2c_rust_full_boundary=lambda *_: -1)):
        monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        assert rust_geometry.full_boundary_rust(faces, owners, 1) is None
    assert rust_geometry.full_boundary_rust(faces, np.array([1]), 1) is None
    assert rust_geometry.full_boundary_rust(np.array([[-1, 0, 1]]), owners, 1) is None
    assert rust_geometry.full_boundary_rust(faces, owners, True) is None
    assert rust_geometry.full_boundary_rust(faces, np.array([0.0]), 1) is None


def test_full_boundary_signature_native_matches_fallback(full_boundary_lib, monkeypatch):
    count = 2500
    base = np.arange(count, dtype=np.uint64) * 4 + np.uint64(2**63)
    zeros = np.zeros(count, dtype=np.uint64)
    faces = np.vstack((np.column_stack((zeros, base + 1, base + 2)),
                       np.column_stack((zeros, base + 2, base + 3))))
    labels = np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: False)
    expected = mesh_components.component_boundary_signature(faces, labels)
    calls = []
    native = rust_geometry.full_boundary_rust
    def observe(*args):
        calls.append(1)
        return native(*args)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(rust_geometry, "full_boundary_rust", observe)
    actual = mesh_components.component_boundary_signature(faces, labels)
    assert calls == [1]
    assert actual == expected == (1,) * count
    bad = faces.copy()
    bad[1] = bad[0]
    with pytest.raises(ValueError, match="INVALID_COMPONENT_BOUNDARY_SIGNATURE"):
        mesh_components.component_boundary_signature(bad, labels)
    assert calls == [1, 1]


@pytest.mark.parametrize("mode", ["rejected", "memory_error"])
def test_full_boundary_signature_failure_uses_python(monkeypatch, mode):
    count = 2500
    base = np.arange(count, dtype=np.int64)[:, None] * 4
    faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
    labels = np.tile(np.arange(count, dtype=np.int64), 2)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(rust_geometry, "boundary_components_rust", lambda *_: None)
    calls = []
    def fail(*_args):
        calls.append(1)
        if mode == "memory_error":
            raise MemoryError("simulated native allocation failure")
        return None
    monkeypatch.setattr(rust_geometry, "full_boundary_rust", fail)
    assert mesh_components.component_boundary_signature(faces, labels) == (1,) * count
    assert calls == [1]
