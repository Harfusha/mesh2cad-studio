from __future__ import annotations

import ctypes
import os
import struct
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.routes import scans

pytestmark = pytest.mark.integration


def test_stl_rust_upload_matches_numpy(fixture_client, monkeypatch):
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

    source = Path(__file__).resolve().parents[1] / "fixtures/real_scans/featuretype.stl"
    raw = source.read_bytes()
    body = raw[84:]
    original_count = struct.unpack("<I", raw[80:84])[0]
    count = 100_000
    payload = (
        raw[:80]
        + struct.pack("<I", count)
        + body * (count // original_count)
        + body[: 50 * (count % original_count)]
    )
    captured, statuses = [], []
    load = scans.load_scan
    calculate = rust_geometry.binary_stl_areas_rust

    def observe_load(*args, **kwargs):
        points = load(*args, **kwargs)
        captured.append(points.copy())
        return points

    def observe_native(*args, **kwargs):
        status = calculate(*args, **kwargs)
        statuses.append(status)
        return status

    monkeypatch.setattr(scans, "load_scan", observe_load)
    monkeypatch.setattr(rust_geometry, "binary_stl_areas_rust", observe_native)
    client, workspace = fixture_client
    results = []
    for mode in ("Rust", "NumPy"):
        if mode == "NumPy":
            monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
        project = client.post("/api/v1/projects", json={"name": f"STL {mode}"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=scan.stl",
            content=payload,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 201, response.text
        result = response.json()
        published = (
            workspace
            / "project_files"
            / project["id"]
            / "raw"
            / f"{result['asset_id']}.stl"
        )
        assert published.read_bytes() == payload
        results.append(result)

    assert statuses == [0, None]
    assert len(captured) == 2 and np.array_equal(*captured)
    for key in ("sha256", "point_count", "intake_metadata"):
        assert results[0][key] == results[1][key]
