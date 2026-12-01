from __future__ import annotations

import ctypes
import os
import random
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import importers, rust_geometry

pytestmark = pytest.mark.unit


def _candidate_function():
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll:
        pytest.skip("Candidate DLL not supplied")
    library = ctypes.CDLL(dll)
    function = library.s2c_rust_validate_ascii_ply_triangles
    function.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_uint64,
    ]
    function.restype = ctypes.c_int
    return function


def test_native_ascii_face_rows_match_python_on_random_bytes():
    native = _candidate_function()
    rng = random.Random(20261201)
    whitespace = [b" ", b"\t", b"\r", b"\v", b"\f"]
    indices = [
        b"0",
        b"1",
        b"2",
        b"3",
        b"000000002",
        b"0000000002",
        b"-1",
        b"+1",
        b"\xff",
        b"",
        b"2x",
    ]
    for iteration in range(5000):
        if iteration % 3:
            fields = [rng.choice([b"3", b"03", b"4", b"\xff"])] + [
                rng.choice(indices) for _ in range(rng.randrange(2, 5))
            ]
            row = rng.choice(whitespace).join(fields)
        else:
            row = bytes(
                rng.choice([*range(0, 10), *range(11, 256)])
                for _ in range(rng.randrange(40))
            )
        if rng.randrange(2):
            row += b"\n"
        fields = row.split()
        expected = bool(
            row
            and len(row) <= 2048
            and len(fields) == 4
            and fields[0] == b"3"
            and all(
                part.isdigit() and len(part) <= 9 and int(part) <= 2
                for part in fields[1:]
            )
        )
        assert bool(native(row, len(row), 1, 2)) == expected, row


def test_concurrent_ascii_ply_imports_match_fallback(tmp_path, monkeypatch):
    native = _candidate_function()
    calls = []

    def observe(*args):
        value = native(*args)
        calls.append(value)
        return value

    library = SimpleNamespace(s2c_rust_validate_ascii_ply_triangles=observe)
    header = (
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 10000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
    )
    paths = []
    for index in range(8):
        rows = [b"3 0 1 2\n"] * 10_000
        if index % 2:
            rows[4096] = b"3 0 1 3\n"
        path = tmp_path / f"{index}.ply"
        path.write_bytes(header + b"".join(rows))
        paths.append(path)

    def read(path):
        try:
            points, metadata = importers.read_ply_with_metadata(path)
            return ("ok", points.tolist(), metadata)
        except importers.ScanError as exc:
            return ("error", str(exc))

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = [read(path) for path in paths]
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: library)
    with ThreadPoolExecutor(max_workers=8) as executor:
        actual = list(executor.map(read, paths * 4))
    assert actual == expected * 4
    assert calls.count(1) >= 32 and calls.count(0) == 16


@pytest.mark.parametrize(
    "replacement",
    [
        None,
        b"03 0 1 2\n",
        b"3 0 -1 2\n",
        b"3 0 1 3\n",
        b"3 0 1 2 extra\n",
        b"3 " + b"0" * 2050 + b" 1 2\n",
    ],
)
def test_rust_ascii_faces_match_original_and_errors(tmp_path, monkeypatch, replacement):
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll:
        pytest.skip("Candidate DLL not supplied")
    library = ctypes.CDLL(dll)
    function = library.s2c_rust_validate_ascii_ply_triangles
    function.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_uint64,
    ]
    function.restype = ctypes.c_int
    calls = []

    def observe(*args):
        value = function(*args)
        calls.append(value)
        return value

    path = tmp_path / "input.ply"
    header = (
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 10000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
    )
    rows = [b"3 0 1 2\n"] * 10_000
    if replacement is not None:
        rows[4096] = replacement
    path.write_bytes(header + b"".join(rows))

    def read():
        try:
            points, metadata = importers.read_ply_with_metadata(path)
            return ("ok", points, metadata)
        except Exception as exc:
            return (type(exc).__name__, str(exc))

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = read()
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: SimpleNamespace(s2c_rust_validate_ascii_ply_triangles=observe),
    )
    actual = read()
    assert calls and calls[0] == 1
    if replacement is not None and len(replacement) <= 2048:
        assert 0 in calls
    assert actual[0] == expected[0]
    if actual[0] == "ok":
        np.testing.assert_array_equal(actual[1], expected[1])
        assert actual[2] == expected[2]
    else:
        assert actual[1] == expected[1]


@pytest.mark.parametrize("mode", ["missing", "rejected", "unknown", "error"])
def test_native_unavailable_or_rejected_falls_back(tmp_path, monkeypatch, mode):
    path = tmp_path / "input.ply"
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 10000\nproperty list uchar int vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
        + b"3 0 1 2\n"
        * 10_000
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected, _ = importers.read_ply_with_metadata(path)
    calls = []

    def reject(*args):
        calls.append(True)
        if mode == "error":
            raise OSError("native error")
        return 2 if mode == "unknown" else 0

    library = (
        object()
        if mode == "missing"
        else SimpleNamespace(s2c_rust_validate_ascii_ply_triangles=reject)
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: library)
    actual, _ = importers.read_ply_with_metadata(path)
    assert bool(calls) == (mode != "missing")
    np.testing.assert_array_equal(actual, expected)


def test_small_ascii_faces_do_not_load_native(tmp_path, monkeypatch):
    path = tmp_path / "input.ply"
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
    assert len(importers.read_ply_with_metadata(path)[0]) == 3


def test_native_ascii_faces_all_integer_declarations(tmp_path, monkeypatch):
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll:
        pytest.skip("Candidate DLL not supplied")
    library = ctypes.CDLL(dll)
    function = library.s2c_rust_validate_ascii_ply_triangles
    function.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_uint64,
    ]
    function.restype = ctypes.c_int
    path = tmp_path / "types.ply"
    types = ("char", "uchar", "short", "ushort", "int", "uint")
    calls = []

    def observe(*args):
        value = function(*args)
        calls.append(value)
        return value

    for count_type in types:
        for index_type in types:
            header = (
                "ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
                f"element face 10000\nproperty list {count_type} {index_type} vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
            ).encode()
            path.write_bytes(header + b"3 0 1 2\n" * 10_000)
            monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
            expected, metadata = importers.read_ply_with_metadata(path)
            monkeypatch.setattr(
                rust_geometry,
                "_get_rust_lib",
                lambda: SimpleNamespace(s2c_rust_validate_ascii_ply_triangles=observe),
            )
            before = len(calls)
            actual, result_metadata = importers.read_ply_with_metadata(path)
            assert calls[before:] == [1, 1, 1]
            np.testing.assert_array_equal(actual, expected)
            assert result_metadata == metadata
