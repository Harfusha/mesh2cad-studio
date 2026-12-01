from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import pytest

from scan2cad_recovery import importers, rust_geometry

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "replacement",
    [
        None,
        b"3 0 1 3\n",
        b"03 0 1 2\n",
        b"3 -1 foo 9999999999\n",
        b"4 0 1 2 0\n",
        b"3 0 1\n",
        b"3 0 1 \xff\n",
        b"3 " + b"0" * 2050 + b" 1 2\n",
        b"",
    ],
)
def test_native_ascii_metadata_matches_legacy(tmp_path, monkeypatch, replacement):
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll:
        pytest.skip("Candidate DLL not supplied")
    library = ctypes.CDLL(dll)
    native = library.s2c_rust_validate_ascii_ply_triangles
    native.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_uint64,
    ]
    native.restype = ctypes.c_int
    calls = []

    def observe(*args):
        value = native(*args)
        calls.append(value)
        return value

    header = (
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 10000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
    )
    rows = [b"3 0 1 2\n"] * 10_000
    if replacement is not None:
        rows[4096] = replacement
    path = tmp_path / "metadata.ply"
    path.write_bytes(header + b"".join(rows))
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = importers._ply_intake_counts(path)
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: SimpleNamespace(s2c_rust_validate_ascii_ply_triangles=observe),
    )
    actual = importers._ply_intake_counts(path)
    assert calls and calls[0] == 1
    assert actual == expected


@pytest.mark.parametrize("mode", ["missing", "rejected", "error"])
def test_native_metadata_unavailable_or_rejected_falls_back(
    tmp_path, monkeypatch, mode
):
    path = tmp_path / "metadata.ply"
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 10000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
        + b"3 0 1 2\n"
        * 10_000
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = importers._ply_intake_counts(path)
    calls = []

    def reject(*args):
        calls.append(True)
        if mode == "error":
            raise OSError("native error")
        return 0

    library = (
        object()
        if mode == "missing"
        else SimpleNamespace(s2c_rust_validate_ascii_ply_triangles=reject)
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: library)
    assert importers._ply_intake_counts(path) == expected
    assert bool(calls) == (mode != "missing")


def test_small_ascii_metadata_does_not_load_native(tmp_path, monkeypatch):
    path = tmp_path / "metadata.ply"
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 9999\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
        + b"3 0 1 2\n"
        * 9999
    )
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: pytest.fail("small PLY must not load Rust"),
    )
    assert importers._ply_intake_counts(path) == (3, 9999)
