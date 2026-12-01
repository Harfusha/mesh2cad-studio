from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery import mesh_components

pytestmark = pytest.mark.unit


@pytest.fixture
def boundary_lib(monkeypatch):
    path = os.environ.get("SCAN2CAD_TEST_BOUNDARY_DLL")
    lib = ctypes.CDLL(path) if path else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_boundary_components", None) if lib else None
    if native is None:
        pytest.skip("Native boundary export unavailable")
    native.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                       ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    return lib


def test_native_boundary_components_separates_shared_vertices(boundary_lib):
    edges = np.array([[0, 2**63 + 1], [2**63 + 1, 2**63 + 2], [0, 2**63 + 3]], dtype=np.uint64)
    owners = np.array([0, 0, 1], dtype=np.int64)
    actual = rust_geometry.boundary_components_rust(edges[::-1], owners[::-1], 3)
    assert actual is not None
    assert actual.tolist() == [1, 1, 0]


def test_native_boundary_components_match_random_graph_oracle(boundary_lib):
    rng = np.random.default_rng(42)
    for _ in range(50):
        edges = rng.integers(0, 80, size=(500, 2), dtype=np.int64)
        owners = rng.integers(0, 20, size=500, dtype=np.int64)
        expected = []
        for component in range(24):
            neighbors = {}
            for left, right in edges[owners == component]:
                neighbors.setdefault(int(left), set()).add(int(right))
                neighbors.setdefault(int(right), set()).add(int(left))
            remaining = set(neighbors)
            groups = 0
            while remaining:
                stack = [remaining.pop()]
                groups += 1
                while stack:
                    for vertex in neighbors[stack.pop()]:
                        if vertex in remaining:
                            remaining.remove(vertex)
                            stack.append(vertex)
            expected.append(groups)
        actual = rust_geometry.boundary_components_rust(edges, owners, 24)
        assert actual is not None
        assert actual.tolist() == expected


def test_native_boundary_rejects_bad_inputs_and_unavailable(monkeypatch):
    edges = np.array([[0, 1]], dtype=np.int64)
    owners = np.array([0], dtype=np.int64)
    for lib in (None, object(), SimpleNamespace(s2c_rust_boundary_components=lambda *_: -1)):
        monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
        assert rust_geometry.boundary_components_rust(edges, owners, 1) is None
    assert rust_geometry.boundary_components_rust(edges, np.array([1]), 1) is None
    assert rust_geometry.boundary_components_rust(np.array([[-1, 0]]), owners, 1) is None
    assert rust_geometry.boundary_components_rust(edges, owners, True) is None
    assert rust_geometry.boundary_components_rust(edges, np.array([0.0]), 1) is None


def test_boundary_signature_native_matches_fallback(boundary_lib, monkeypatch):
    count = 2500
    base = np.arange(count, dtype=np.uint64) * 4 + np.uint64(2**63)
    zeros = np.zeros(count, dtype=np.uint64)
    faces = np.vstack((np.column_stack((zeros, base + 1, base + 2)),
                       np.column_stack((zeros, base + 2, base + 3))))
    labels = np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: False)
    expected = mesh_components.component_boundary_signature(faces, labels)
    calls = []
    native = rust_geometry.boundary_components_rust
    def observe(*args):
        result = native(*args)
        calls.append(result is not None)
        return result
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(rust_geometry, "full_boundary_rust", lambda *_: None)
    monkeypatch.setattr(rust_geometry, "boundary_components_rust", observe)
    actual = mesh_components.component_boundary_signature(faces, labels)
    assert calls == [True]
    assert actual == expected == (1,) * count


@pytest.mark.parametrize("mode", ["rejected", "memory_error"])
def test_boundary_signature_native_failure_uses_python(monkeypatch, mode):
    count = 2500
    base = np.arange(count, dtype=np.int64)[:, None] * 4
    faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
    labels = np.tile(np.arange(count, dtype=np.int64), 2)
    monkeypatch.setattr(rust_geometry, "rust_library_loaded", lambda: True)
    monkeypatch.setattr(rust_geometry, "full_boundary_rust", lambda *_: None)
    calls = []
    def fail(*_args):
        calls.append(1)
        if mode == "memory_error":
            raise MemoryError("simulated native allocation failure")
        return None
    monkeypatch.setattr(rust_geometry, "boundary_components_rust", fail)
    assert mesh_components.component_boundary_signature(faces, labels) == (1,) * count
    assert calls == [1]
