from __future__ import annotations

import math
import numpy as np
import pytest

import scan2cad_recovery.rust_geometry as rust_geometry
from scan2cad_recovery.symmetry_engine import (
    detect_reflection_symmetry,
    detect_circular_patterns,
    synthesize_symmetry_cadquery,
)
from scan2cad_recovery.section_extractor import (
    slice_mesh_with_plane,
    auto_fit_2d_sketch,
    generate_svg_section,
)
from scan2cad_recovery.rust_geometry import (
    fit_circle_2d_fast,
    evaluate_reflection_symmetry_fast,
)

pytestmark = pytest.mark.unit


def test_fit_circle_2d_accuracy():
    """Test 2D circle fitting in Rust / Python fallback."""
    theta = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    cx, cy, r = 12.5, -8.0, 20.0
    x = cx + r * np.cos(theta)
    y = cy + r * np.sin(theta)
    coords = np.column_stack((x, y))

    res = fit_circle_2d_fast(coords, distance_threshold=0.05)
    assert res is not None
    assert abs(res["center_x"] - cx) < 1e-3
    assert abs(res["center_y"] - cy) < 1e-3
    assert abs(res["radius"] - r) < 1e-3
    assert res["inlier_count"] == 24
    assert res["rms_error"] < 1e-3


def test_circle_fit_numpy_fallback_matches_native(monkeypatch):
    theta = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    coords = np.column_stack((12.5 + 20 * np.cos(theta), -8 + 20 * np.sin(theta)))
    native = fit_circle_2d_fast(coords, distance_threshold=0.05)
    assert native is not None

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    fallback = fit_circle_2d_fast(coords, distance_threshold=0.05)

    assert fallback is not None
    for key in ("center_x", "center_y", "radius", "rms_error"):
        assert fallback[key] == pytest.approx(native[key], abs=1e-9)
    assert fallback["inlier_count"] == native["inlier_count"]


def test_reflection_symmetry_bilateral():
    """Test planar reflection symmetry detection on a symmetric plate."""
    # Create symmetric box points across YZ plane (x = 0)
    rng = np.random.default_rng(42)
    half_pts = rng.uniform(low=[0.1, -20.0, -5.0], high=[40.0, 20.0, 5.0], size=(200, 3))
    mirrored_half = half_pts.copy()
    mirrored_half[:, 0] *= -1.0
    pts = np.vstack((half_pts, mirrored_half))

    sym_res = detect_reflection_symmetry(pts, tolerance_mm=0.5)
    assert sym_res["is_symmetric"] is True
    assert sym_res["confidence"] > 0.8
    assert abs(sym_res["plane_normal"][0]) > 0.9  # Normal is [1, 0, 0] (YZ plane)


def test_reflection_numpy_fallback_matches_native(monkeypatch):
    rng = np.random.default_rng(42)
    half_pts = rng.uniform(low=[0.1, -20.0, -5.0], high=[40.0, 20.0, 5.0], size=(200, 3))
    mirrored_half = half_pts.copy()
    mirrored_half[:, 0] *= -1.0
    points = np.vstack((half_pts, mirrored_half))
    native = evaluate_reflection_symmetry_fast(points, [1.0, 0.0, 0.0], 0.0, 0.5)
    assert native is not None

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    fallback = evaluate_reflection_symmetry_fast(points, [1.0, 0.0, 0.0], 0.0, 0.5)

    assert fallback is not None
    for key in ("mean_error", "rms_error", "max_error", "symmetric_ratio"):
        assert fallback[key] == pytest.approx(native[key], abs=1e-9)
    assert fallback["inlier_count"] == native["inlier_count"]


def test_circular_pattern_detection_with_ghost_reconstruction():
    """Test 6-hole bolt circle detection with 2 missing/occluded holes."""
    pcd = 80.0
    radius = pcd / 2.0
    n_total = 6
    # 6 ideal angles: 0, 60, 120, 180, 240, 300 degrees
    # Omit holes at 120 and 240 degrees (occluded / clamped)
    observed_indices = [0, 1, 3, 5]  # 4 observed holes
    observed_centers = []
    for idx in observed_indices:
        ang = idx * (2.0 * math.pi / n_total)
        x = radius * math.cos(ang)
        y = radius * math.sin(ang)
        z = 10.0
        observed_centers.append([x, y, z])

    pattern = detect_circular_patterns(observed_centers)
    assert pattern["is_pattern"] is True
    assert pattern["count"] == 6
    assert pattern["observed_count"] == 4
    assert pattern["missing_instances_count"] == 2
    assert abs(pattern["pitch_circle_diameter_mm"] - pcd) < 1.0
    assert len(pattern["ghost_positions"]) == 2

    # Check that ghost positions reconstruct the missing holes
    ghosts = np.array(pattern["ghost_positions"])
    assert ghosts.shape == (2, 3)
    # Radii of ghosts should match PCD / 2
    ghost_r = np.hypot(ghosts[:, 0], ghosts[:, 1])
    assert np.allclose(ghost_r, radius, atol=1.0)


def test_synthesize_symmetry_cadquery():
    """Test CadQuery script generator with polarArray and mirror."""
    pattern_info = {
        "is_pattern": True,
        "pitch_circle_diameter_mm": 60.0,
        "count": 4,
        "missing_instances_count": 1,
    }
    script = synthesize_symmetry_cadquery({}, pattern_info)
    assert "polarArray(radius=30.0" in script
    assert "count=4" in script
    assert "import cadquery as cq" in script


def test_slice_mesh_and_fit_2d_sketch():
    """Test slicing a cylinder mesh and fitting a 2D circular sketch."""
    import trimesh

    cylinder = trimesh.creation.cylinder(radius=15.0, height=30.0, sections=32)
    verts = cylinder.vertices
    faces = cylinder.faces

    # Slice at z = 0
    seg2d, u_ax, v_ax = slice_mesh_with_plane(verts, faces, normal=[0, 0, 1], offset_d=0.0)
    assert len(seg2d) >= 16

    sketch_res = auto_fit_2d_sketch(seg2d, arc_tolerance_mm=0.5)
    assert sketch_res["arc_count"] == 1
    assert abs(sketch_res["primitives"][0]["radius"] - 15.0) < 0.5
    assert "circle(15" in sketch_res["cadquery_sketch"]

    # Test SVG generator
    svg = generate_svg_section(sketch_res["primitives"], sketch_res.get("extents"))
    assert "<svg" in svg
    assert "<circle" in svg


def test_api_symmetry_and_section_endpoints(tmp_path: pytest.TempPathFactory) -> None:
    """Test FastAPI endpoints for symmetry detection and dynamic 2D section slicing."""
    import json
    import trimesh
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app
    from scan2cad_recovery.store import Store, ident

    store = Store(tmp_path / "ws")
    tok = "a" * 32
    app = create_app(store.root, token=tok)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})

    # 1. Create project
    c_res = client.post("/api/v1/projects", json={"name": "Symmetry & Section Test"})
    assert c_res.status_code == 201
    pid = c_res.json()["id"]

    # 2. Add mesh asset directly in store
    aid = ident("asset")
    asset_rel = f"raw/{aid}.ply"
    mesh = trimesh.creation.cylinder(radius=20.0, height=40.0, sections=32)
    temp_ply = tmp_path / "temp.ply"
    mesh.export(temp_ply)
    raw_bytes = temp_ply.read_bytes()
    with store.transaction() as c:
        sha256 = store.publish(pid, asset_rel, raw_bytes)
        c.execute(
            "INSERT INTO assets (id, project_id, original_name, relative_path, sha256, kind, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (aid, pid, "cylinder.ply", asset_rel, sha256, "ply", "2026-01-01T00:00:00Z"),
        )

    # 3. Call Symmetry Detect Endpoint
    sym_res = client.post(
        f"/api/v1/projects/{pid}/cad/symmetry-detect",
        json={"tolerance_mm": 0.5},
    )
    assert sym_res.status_code == 200
    sym_data = sym_res.json()
    assert "symmetry" in sym_data
    assert "pattern" in sym_data
    assert "cadquery_script" in sym_data
    assert sym_data["symmetry"]["is_symmetric"] is True

    # 4. Call Section Slice Endpoint
    sec_res = client.post(
        f"/api/v1/projects/{pid}/cad/section-slice",
        json={"normal": [0.0, 0.0, 1.0], "offset_d": 0.0},
    )
    assert sec_res.status_code == 200
    sec_data = sec_res.json()
    assert sec_data["arc_count"] == 1
    assert "svg_data" in sec_data
    assert "<svg" in sec_data["svg_data"]
    assert "cadquery_sketch" in sec_data

