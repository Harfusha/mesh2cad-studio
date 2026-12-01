from __future__ import annotations

import ctypes
import inspect
import os
import random
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, localcontext
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import importers, rust_geometry

pytestmark = pytest.mark.unit


@pytest.fixture
def native_vertices():
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll:
        pytest.skip("Candidate DLL not supplied")
    library = ctypes.CDLL(dll)
    native = library.s2c_rust_validate_ascii_ply_vertices
    native.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
    ]
    native.restype = ctypes.c_int
    return native


def test_native_vertex_syntax_matches_python_regex(native_vertices):
    rng = random.Random(20261201)
    alphabet = b"0123456789.+-eE nan_\xff \t\r\v\f"
    for _ in range(10_000):
        token = bytes(rng.choice(alphabet) for _ in range(rng.randrange(24)))
        fields = token.split()
        expected = len(fields) == 1 and bool(
            importers._ASCII_FLOAT.fullmatch(fields[0])
        )
        assert bool(native_vertices(token, len(token), 1, 1)) == expected, token
    for sign in (b"", b"+", b"-"):
        for mantissa in (b"0", b"1.", b".5", b"12.34", b"001", b".", b""):
            for exponent in (b"", b"e3", b"E-4", b"e+2", b"e", b"e-", b"E+0"):
                token = sign + mantissa + exponent
                expected = bool(importers._ASCII_FLOAT.fullmatch(token))
                assert bool(native_vertices(token, len(token), 1, 1)) == expected, token


def test_concurrent_ascii_vertex_imports_match_fallback(
    tmp_path, monkeypatch, native_vertices
):
    calls = []

    def observe(*args):
        value = native_vertices(*args)
        calls.append(value)
        return value

    library = SimpleNamespace(s2c_rust_validate_ascii_ply_vertices=observe)
    header = (
        b"ply\nformat ascii 1.0\nelement vertex 10000\nproperty float x\n"
        b"property float y\nproperty float z\nend_header\n"
    )
    paths = []
    for index in range(8):
        rows = [b"1.000000059604644775390625 -0 1e-20\n"] * 10_000
        if index % 2:
            rows[4096] = b"nan 0 0\n"
        path = tmp_path / f"{index}.ply"
        path.write_bytes(header + b"".join(rows))
        paths.append(path)

    def read(path):
        try:
            points, metadata = importers.read_ply_with_metadata(path)
            return ("ok", points.tobytes(), metadata)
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
        b"nan 0 0 0\n",
        b"1e100 0 0 0\n",
        b"0x1 0 0 0\n",
        b"0 0 0\n",
        b"0 0 0 \xff\n",
        b"1" * 2050 + b" 0 0 0\n",
    ],
)
def test_native_vertices_match_fallback_and_errors(
    tmp_path, monkeypatch, native_vertices, replacement
):
    header = (
        b"ply\nformat ascii 1.0\nelement vertex 10000\nproperty float z\n"
        b"property float intensity\nproperty float x\nproperty float y\nend_header\n"
    )
    rows = [b"1 .5 2 3\n"] * 10_000
    if replacement is not None:
        rows[4096] = replacement
    path = tmp_path / "vertices.ply"
    path.write_bytes(header + b"".join(rows))
    calls = []

    def observe(*args):
        value = native_vertices(*args)
        calls.append(value)
        return value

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
        lambda: SimpleNamespace(s2c_rust_validate_ascii_ply_vertices=observe),
    )
    actual = read()
    assert calls and calls[0] == 1
    assert actual[0] == expected[0]
    if actual[0] == "ok":
        np.testing.assert_array_equal(
            actual[1].view(np.uint64), expected[1].view(np.uint64)
        )
        assert actual[2] == expected[2]
    else:
        assert actual[1] == expected[1]


def test_native_vertex_rounding_matches_scalar_parser(
    tmp_path, monkeypatch, native_vertices
):
    code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element.get("name") == "vertex"'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, "and False " + marker, 1), importers.__file__, "exec"
        ),
        namespace,
    )
    baseline = namespace["read_ply_with_metadata"]
    rng = np.random.default_rng(42)
    bits = np.r_[
        np.array([1, 0x007FFFFF, 0x00800000, 0x3F800000, 0x7F7FFFFD], dtype=np.uint32),
        rng.integers(1, 0x7F7FFFFE, size=300, dtype=np.uint32),
    ]
    tokens = []
    with localcontext() as context:
        context.prec = 200
        for bit in bits:
            low = np.asarray(bit, dtype=np.uint32).view(np.float32).item()
            high = (
                np.asarray(bit + np.uint32(1), dtype=np.uint32).view(np.float32).item()
            )
            left, right = Decimal.from_float(low), Decimal.from_float(high)
            midpoint, epsilon = (left + right) / 2, (right - left) * Decimal("1e-30")
            for value in (midpoint - epsilon, midpoint, midpoint + epsilon):
                tokens.extend((str(value), str(-value)))
    tokens = (tokens * (10_000 // len(tokens) + 1))[:10_000]
    path = tmp_path / "rounding.ply"
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 10000\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
        + "".join(f"{value} -0 1\n" for value in tokens).encode()
    )
    expected, _ = baseline(path)
    calls = []

    def observe(*args):
        value = native_vertices(*args)
        calls.append(value)
        return value

    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: SimpleNamespace(s2c_rust_validate_ascii_ply_vertices=observe),
    )
    actual, _ = importers.read_ply_with_metadata(path)
    assert calls == [1, 1, 1]
    np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))


@pytest.mark.parametrize("mode", ["missing", "rejected", "error"])
def test_native_vertex_unavailable_or_rejected_falls_back(tmp_path, monkeypatch, mode):
    path = tmp_path / "vertices.ply"
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 10000\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
        + b"0.1 0.2 0.3\n" * 10_000
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected, _ = importers.read_ply_with_metadata(path)
    calls = []

    def reject(*args):
        calls.append(True)
        if mode == "error":
            raise OSError("native error")
        return 0

    library = (
        object()
        if mode == "missing"
        else SimpleNamespace(s2c_rust_validate_ascii_ply_vertices=reject)
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: library)
    actual, _ = importers.read_ply_with_metadata(path)
    assert bool(calls) == (mode != "missing")
    np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))


def test_small_ascii_vertices_do_not_load_native(tmp_path, monkeypatch):
    path = tmp_path / "vertices.ply"
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 9999\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
        + b"0.1 0.2 0.3\n" * 9999
    )
    monkeypatch.setattr(
        rust_geometry,
        "_get_rust_lib",
        lambda: pytest.fail("small PLY must not load Rust"),
    )
    assert len(importers.read_ply_with_metadata(path)[0]) == 9999
