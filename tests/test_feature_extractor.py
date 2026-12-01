"""Unit and integration tests for sharp crease & feature edge extraction."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor

pytestmark = [pytest.mark.unit, pytest.mark.integration]


def test_feature_extractor_cube_sharp_edges():
    # 8 vertices of a unit cube
    vertices = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [1.0, 1.0, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, 0.0, 1.0],
        [1.0, 0.0, 1.0],
        [1.0, 1.0, 1.0],
        [0.0, 1.0, 1.0],
    ])

    # 12 triangles forming the 6 faces of a closed cube (normals at 90 degrees)
    faces = np.array([
        # Bottom (z=0)
        [0, 1, 2], [0, 2, 3],
        # Top (z=1)
        [4, 6, 5], [4, 7, 6],
        # Front (y=0)
        [0, 5, 1], [0, 4, 5],
        # Back (y=1)
        [3, 2, 6], [3, 6, 7],
        # Left (x=0)
        [0, 3, 7], [0, 7, 4],
        # Right (x=1)
        [1, 5, 6], [1, 6, 2],
    ])

    extractor = FeatureEdgeExtractor(threshold_deg=35.0)
    res = extractor.extract_features(vertices, faces)

    assert res["status"] == "FEATURES_EXTRACTED"
    # A cube has 12 sharp 90-degree edges; coplanar diagonals have 0 deg dihedral angle
    assert res["crease_segments_count"] == 12
    assert len(res["crease_polylines"]) > 0
    # Closed cube has 0 boundary edges
    assert res["boundary_segments_count"] == 0


def test_feature_extractor_open_sheet_boundary():
    # Single quad (2 triangles) forming a flat sheet
    vertices = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [1.0, 1.0, 0.0],
        [0.0, 1.0, 0.0],
    ])
    faces = np.array([
        [0, 1, 2],
        [0, 2, 3],
    ])

    extractor = FeatureEdgeExtractor(threshold_deg=35.0)
    res = extractor.extract_features(vertices, faces)

    assert res["status"] == "FEATURES_EXTRACTED"
    # Coplanar triangles have 0 crease edges
    assert res["crease_segments_count"] == 0
    # 4 outer boundary edges
    assert res["boundary_segments_count"] == 4
    assert len(res["boundary_loops"]) > 0


def test_feature_extractor_handles_empty():
    extractor = FeatureEdgeExtractor()
    res = extractor.extract_features([], [])
    assert res["status"] == "EMPTY"
    assert res["crease_segments_count"] == 0


@pytest.mark.parametrize("simplify, expected", [
    (False, [[4, 3, 2, 1], [0, 1], [0, 2]]),
    (True, [[4, 1], [0, 1], [0, 2]]),
])
def test_feature_edge_chaining_preserves_branch_order_and_chain_limit(simplify, expected):
    vertices = np.column_stack((np.arange(5, dtype=float), np.zeros(5), np.zeros(5)))
    edges = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4)]
    actual = FeatureEdgeExtractor()._chain_edges_to_polylines(vertices, edges, max_chain_len=4, simplify=simplify)
    assert actual == [vertices[chain].tolist() for chain in expected]


def test_feature_edge_chaining_handles_duplicate_self_and_disconnected_edges():
    vertices = np.column_stack((np.arange(6, dtype=float), np.zeros(6), np.zeros(6)))
    edges = [(0, 1), (1, 0), (1, 2), (2, 2), (4, 5)]
    actual = FeatureEdgeExtractor()._chain_edges_to_polylines(vertices, edges, max_chain_len=4, simplify=False)
    assert actual == [vertices[chain].tolist() for chain in [[4, 5], [0, 1, 2, 2]]]


def test_native_feature_edge_groups_fallback(monkeypatch):
    from scan2cad_recovery import rust_geometry

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    assert rust_geometry.feature_edge_groups_rust(np.array([[0, 1, 2]], dtype=np.int64)) is None


def test_native_feature_grouping_dispatch_threshold(monkeypatch):
    from scan2cad_recovery import rust_geometry

    calls = []
    monkeypatch.setattr(rust_geometry, "feature_edge_groups_rust", lambda faces: calls.append(len(faces)))
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    extractor = FeatureEdgeExtractor()
    extractor.extract_features(vertices, np.tile([[0, 1, 2]], (4095, 1)))
    assert calls == []
    extractor.extract_features(vertices, np.tile([[0, 1, 2]], (4096, 1)))
    assert calls == [4096]


def test_native_feature_grouping_upper_dispatch_limit(monkeypatch):
    from scan2cad_recovery import rust_geometry

    calls = []
    monkeypatch.setattr(rust_geometry, "feature_edge_groups_rust", lambda faces: calls.append(len(faces)))
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    result = FeatureEdgeExtractor().extract_features(vertices, np.tile([[0, 1, 2]], (250_001, 1)))
    assert calls == []
    assert result["total_edges"] == 3
    assert result["boundary_segments_count"] == 0


@pytest.mark.parametrize("direction", [-np.inf, np.inf])
def test_native_edge_classification_preserves_rounding_near_threshold(monkeypatch, direction):
    from scan2cad_recovery.feature_extractor import _classify_native_edge_groups

    normals = np.array([[0.6, 0.8, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    dot = float(np.dot(normals[0], normals[1]))
    threshold = np.nextafter(dot, direction)
    groups = np.array([[0, 1, 0, 1, 2], [1, 2, 0, -1, 1], [2, 3, 0, 2, 2], [3, 4, 0, 1, 3]])
    original_dot = np.dot
    calls = []

    def scalar_dot(a, b):
        calls.append(1)
        return original_dot(a, b)

    monkeypatch.setattr(np, "dot", scalar_dot)
    crease, boundary = _classify_native_edge_groups(groups, normals, np.array([True, True, False]), threshold)
    assert crease == ([(0, 1)] if dot < threshold else [])
    assert boundary == [(1, 2)]
    assert calls == [1]


@pytest.fixture
def feature_geometry_lib(monkeypatch):
    from scan2cad_recovery import rust_geometry

    dll_path = os.environ.get("SCAN2CAD_TEST_GEOMETRY_DLL")
    if not dll_path:
        pytest.skip("candidate Rust DLL not supplied")
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: Path(dll_path))
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    lib = rust_geometry._get_rust_lib()
    assert lib is not None and hasattr(lib, "s2c_rust_feature_edge_groups")
    return lib


def test_native_feature_edge_groups_real_abi(monkeypatch, feature_geometry_lib):
    from scan2cad_recovery import rust_geometry

    faces = np.array([[0, 1, 2], [2, 1, 3], [0, 0, 1]], dtype=np.int64)
    assert rust_geometry.feature_edge_groups_rust(faces).tolist() == [
        [0, 1, 0, 2, 3], [1, 2, 0, 1, 2], [0, 2, 0, -1, 1],
        [1, 3, 1, -1, 1], [2, 3, 1, -1, 1], [0, 0, 2, -1, 1],
    ]
    assert rust_geometry.feature_edge_groups_rust(np.empty((0, 3), dtype=np.int64)) is None
    rng = np.random.default_rng(42)
    vertices = rng.normal(size=(64, 3))
    faces = rng.integers(-64, 64, size=(4096, 3), dtype=np.int64)
    faces[1:4] = faces[0]
    extractor = FeatureEdgeExtractor()
    baseline = extractor.extract_features(vertices, faces, simplify=False)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    fallback = extractor.extract_features(vertices, faces, simplify=False)
    assert baseline == fallback


def test_native_feature_edge_groups_maximum_size(feature_geometry_lib):
    from scan2cad_recovery import rust_geometry

    faces = np.arange(750_000, dtype=np.int64).reshape(-1, 3)
    groups = rust_geometry.feature_edge_groups_rust(faces)
    assert groups is not None and groups.shape == (750_000, 5)
    assert groups[:3].tolist() == [[0, 1, 0, -1, 1], [1, 2, 0, -1, 1], [0, 2, 0, -1, 1]]
    assert groups[-1].tolist() == [749_997, 749_999, 249_999, -1, 1]
    assert rust_geometry.feature_edge_groups_rust(np.vstack((faces, [[0, 1, 2]]))) is None


def test_feature_edges_http_native_fallback_parity(fixture_client, feature_geometry_lib, monkeypatch):
    from scan2cad_recovery import rust_geometry

    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Feature edge parity"})
    assert project.status_code == 201, project.text
    base = f"/api/v1/projects/{project.json()['id']}"
    fixture = Path(__file__).resolve().parents[1] / "fixtures/real_scans/bunny.ply"
    upload = client.post(
        f"{base}/upload?expected_revision=0&filename=bunny.ply",
        content=fixture.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    native = feature_geometry_lib.s2c_rust_feature_edge_groups
    calls = []

    def observe(faces, length, *output):
        status = native(faces, length, *output)
        calls.append((length // 3, status))
        return status

    monkeypatch.setattr(feature_geometry_lib, "s2c_rust_feature_edge_groups", observe)
    fast = client.get(f"{base}/features/edges")
    assert fast.status_code == 200, fast.text
    assert calls == [(69_451, 0)]
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    slow = client.get(f"{base}/features/edges")
    assert slow.status_code == 200, slow.text
    assert slow.content == fast.content
    assert fast.json()["boundary_segments_count"] > 0


def test_feature_extractor_rdp_simplification():
    extractor = FeatureEdgeExtractor()
    # Straight collinear line with 6 points along X axis
    line = [
        [0.0, 0.0, 0.0],
        [20.0, 0.0, 0.0],
        [40.0, 0.0, 0.0],
        [60.0, 0.0, 0.0],
        [80.0, 0.0, 0.0],
        [100.0, 0.0, 0.0],
    ]
    simplified = extractor.simplify_polyline(line, tol=0.05)
    # Perfectly straight line should be simplified down to endpoints
    assert len(simplified) == 2
    assert simplified[0] == [0.0, 0.0, 0.0]
    assert simplified[-1] == [100.0, 0.0, 0.0]

    # Line with a prominent 90-degree corner
    corner = [
        [0.0, 0.0, 0.0],
        [50.0, 0.0, 0.0],
        [50.0, 50.0, 0.0],
    ]
    simplified_corner = extractor.simplify_polyline(corner, tol=0.05)
    # Corner point deviates by 35.35 mm from chord, so it MUST be preserved
    assert len(simplified_corner) == 3
