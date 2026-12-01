from __future__ import annotations

import ctypes
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import importers, rust_geometry

pytestmark = pytest.mark.unit


@pytest.fixture
def native_lib(monkeypatch):
    dll = os.environ.get("SCAN2CAD_TEST_STL_DLL")
    lib = ctypes.CDLL(dll) if dll else rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_stl_areas", None) if lib else None
    if native is None:
        pytest.skip("STL Rust export unavailable")
    native.argtypes = [
        ctypes.POINTER(ctypes.c_ubyte),
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_size_t,
    ]
    native.restype = ctypes.c_int
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    return lib


def test_missing_stl_export_uses_numpy(monkeypatch, tmp_path):
    source = tmp_path / "mesh.stl"
    face = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    source.write_bytes(
        b"binary".ljust(80, b" ") + struct.pack("<I", 100_000) + face * 100_000
    )
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = importers._sample_binary_stl(source, with_face_indices=True)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: object())
    actual = importers._sample_binary_stl(source, with_face_indices=True)
    assert all(np.array_equal(a, b) for a, b in zip(expected, actual))


def test_native_stl_bridge_rejects_overlapping_buffers():
    data = np.zeros(400, dtype=np.uint8)
    assert rust_geometry.binary_stl_areas_rust(data, data[:64].view(np.float64)) is None


def test_small_stl_does_not_load_native(monkeypatch, tmp_path):
    source = tmp_path / "small.stl"
    face = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    source.write_bytes(
        b"binary".ljust(80, b" ") + struct.pack("<I", 99_999) + face * 99_999
    )

    def unexpected_native(*args):
        pytest.fail("Small STL must not initialize the Rust path")

    monkeypatch.setattr(rust_geometry, "binary_stl_areas_rust", unexpected_native)
    assert importers._sample_binary_stl(source).shape == (60_000, 3)


@pytest.mark.parametrize("count", [100_000, 100_001])
def test_native_stl_sampling_matches_numpy(native_lib, monkeypatch, tmp_path, count):
    source = tmp_path / "mesh.stl"
    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures/real_scans/featuretype.stl"
    )
    raw = fixture.read_bytes()
    body = raw[84:]
    n = struct.unpack("<I", raw[80:84])[0]
    source.write_bytes(
        raw[:80]
        + struct.pack("<I", count)
        + body * (count // n)
        + body[: 50 * (count % n)]
    )
    native = importers._sample_binary_stl(source, with_face_indices=True)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    baseline = importers._sample_binary_stl(source, with_face_indices=True)
    assert all(np.array_equal(a, b) for a, b in zip(native, baseline))


@pytest.mark.parametrize(
    "kind, expected",
    [
        ("vertex", "INVALID_TRIANGLES"),
        ("normal", "INVALID_NORMALS"),
        ("reversed", "INCONSISTENT_NORMALS"),
    ],
)
def test_native_stl_errors_match_numpy(
    native_lib, monkeypatch, tmp_path, kind, expected
):
    source = tmp_path / "invalid.stl"
    face = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    invalid = bytearray(face)
    offset, value = {
        "vertex": (12, float("nan")),
        "normal": (8, float("inf")),
        "reversed": (8, -1.0),
    }[kind]
    struct.pack_into("<f", invalid, offset, value)
    source.write_bytes(
        b"binary".ljust(80, b" ")
        + struct.pack("<I", 100_001)
        + face * 100_000
        + invalid
    )
    with pytest.raises(importers.ScanError, match=expected):
        importers._sample_binary_stl(source)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    with pytest.raises(importers.ScanError, match=expected):
        importers._sample_binary_stl(source)


@pytest.mark.parametrize(
    "invalid_index, expected",
    [(99_999, "INVALID_TRIANGLES"), (100_000, "INCONSISTENT_NORMALS")],
)
def test_native_stl_error_priority_matches_chunk_boundaries(
    native_lib, monkeypatch, tmp_path, invalid_index, expected
):
    source = tmp_path / "priority.stl"
    face = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    payload = bytearray(face * 100_001)
    struct.pack_into("<f", payload, 8, -1.0)
    struct.pack_into("<f", payload, invalid_index * 50 + 12, float("nan"))
    source.write_bytes(b"binary".ljust(80, b" ") + struct.pack("<I", 100_001) + payload)
    with pytest.raises(importers.ScanError, match=expected):
        importers._sample_binary_stl(source)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    with pytest.raises(importers.ScanError, match=expected):
        importers._sample_binary_stl(source)


def test_native_stl_areas_exact_and_concurrent(native_lib):
    dtype = np.dtype(
        [("normal", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")]
    )
    rng = np.random.default_rng(42)
    records = np.zeros(40_000, dtype=dtype)
    records["vertices"] = rng.normal(size=(len(records), 3, 3)).astype(np.float32)
    vertices = records["vertices"].astype(np.float64)
    cross = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
    expected = np.linalg.norm(cross, axis=1) * 0.5

    def run(_):
        areas = np.empty(len(records), dtype=np.float64)
        assert rust_geometry.binary_stl_areas_rust(records.view(np.uint8), areas) == 0
        return areas

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(run, range(8)))
    assert all(np.array_equal(result, expected) for result in results)


def test_native_stl_normal_thresholds_match_numpy(native_lib):
    dtype = np.dtype(
        [("normal", "<f4", (3,)), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")]
    )
    for kind, threshold in (("area", 2e-9), ("length", 1e-6), ("dot", 1e-6)):
        center = np.float32(threshold)
        observed = set()
        for value in (
            np.nextafter(center, np.float32(0)),
            center,
            np.nextafter(center, np.float32(np.inf)),
        ):
            record = np.zeros(1, dtype=dtype)
            height = value if kind == "area" else (2.0 if kind == "length" else 1.0)
            record["vertices"][0] = [[0, 0, 0], [1, 0, 0], [0, height, 0]]
            record["normal"][0] = (
                [0, 0, -1000.0]
                if kind == "area"
                else ([0, 0, -value] if kind == "length" else [1, 0, -value])
            )
            vertices = record["vertices"].astype(np.float64)
            normal = record["normal"].astype(np.float64)
            cross = np.cross(
                vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0]
            )
            expected_area = np.linalg.norm(cross, axis=1) * 0.5
            mask = (np.linalg.norm(normal, axis=1) > 1e-6) & (expected_area > 1e-9)
            rejected = np.any((np.sum(normal * cross, axis=1) < -1e-6) & mask)
            areas = np.empty(1)
            status = rust_geometry.binary_stl_areas_rust(record.view(np.uint8), areas)
            assert status == (3 if rejected else 0)
            observed.add(status)
            assert np.array_equal(areas, expected_area)
        assert observed == {0, 3}, kind
