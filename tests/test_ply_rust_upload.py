from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.routes import scans

pytestmark = pytest.mark.integration


def test_ascii_ply_rust_upload_matches_python(fixture_client, monkeypatch):
    dll = os.environ.get("SCAN2CAD_TEST_PLY_DLL")
    if not dll:
        pytest.skip("Candidate DLL not supplied")
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: Path(dll))
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    library = rust_geometry._get_rust_lib()
    native = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None)
    native_vertices = getattr(library, "s2c_rust_validate_ascii_ply_vertices", None)
    assert native is not None and native_vertices is not None
    calls = []
    vertex_calls = []

    def observe_native(*args):
        result = native(*args)
        calls.append(result)
        return result

    monkeypatch.setattr(
        library, "s2c_rust_validate_ascii_ply_triangles", observe_native
    )

    def observe_vertices(*args):
        result = native_vertices(*args)
        vertex_calls.append(result)
        return result

    monkeypatch.setattr(
        library, "s2c_rust_validate_ascii_ply_vertices", observe_vertices
    )
    source = Path(__file__).resolve().parents[1] / "fixtures/real_scans/bunny.ply"
    payload = source.read_bytes()
    points = []
    load = scans.load_scan

    def observe_load(*args, **kwargs):
        value = load(*args, **kwargs)
        points.append(value.copy())
        return value

    monkeypatch.setattr(scans, "load_scan", observe_load)
    metadata_calls = []
    load_metadata = scans.scan_intake_metadata

    def observe_metadata(*args, **kwargs):
        before = len(calls)
        result = load_metadata(*args, **kwargs)
        metadata_calls.append(calls[before:])
        return result

    monkeypatch.setattr(scans, "scan_intake_metadata", observe_metadata)
    client, workspace = fixture_client
    results = []
    for mode in ("Rust", "Python"):
        monkeypatch.setattr(
            rust_geometry,
            "_get_rust_lib",
            (lambda: library) if mode == "Rust" else (lambda: None),
        )
        before = len(calls)
        before_vertices = len(vertex_calls)
        project = client.post("/api/v1/projects", json={"name": f"PLY {mode}"}).json()
        response = client.post(
            f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=scan.ply",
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
            / f"{result['asset_id']}.ply"
        )
        assert published.read_bytes() == payload
        recent = calls[before:]
        recent_vertices = vertex_calls[before_vertices:]
        assert (recent and all(recent)) if mode == "Rust" else not recent
        assert (
            (recent_vertices and all(recent_vertices))
            if mode == "Rust"
            else not recent_vertices
        )
        results.append(result)

    assert len(points) == 2 and np.array_equal(*points)
    assert (
        len(metadata_calls) == 2
        and metadata_calls[0]
        and all(metadata_calls[0])
        and not metadata_calls[1]
    )
    for key in ("sha256", "point_count", "intake_metadata"):
        assert results[0][key] == results[1][key]
