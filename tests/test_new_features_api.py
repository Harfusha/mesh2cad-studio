from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

pytestmark = pytest.mark.integration


def test_sketch_slice_and_fit_api(fixture_client):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Sketch Test Project"}).json()
    pid = project["id"]

    # Generate synthetic 3D points on a cylinder
    theta = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    pts = np.column_stack([15.0 * np.cos(theta), 15.0 * np.sin(theta), np.zeros(40)])

    # Slice at Z=0
    resp = client.post(
        f"/api/v1/projects/{pid}/sketch/slice",
        json={"plane_point": [0, 0, 0], "plane_normal": [0, 0, 1], "points": pts.tolist(), "thickness_mm": 1.0},
    )
    assert resp.status_code == 200, resp.text
    slice_data = resp.json()
    assert slice_data["point_count"] == 40
    assert len(slice_data["points_2d"]) == 40

    # Fit circle to slice
    fit_resp = client.post(
        f"/api/v1/projects/{pid}/sketch/fit",
        json={"primitive_type": "circle", "points_2d": slice_data["points_2d"]},
    )
    assert fit_resp.status_code == 200, fit_resp.text
    circle_data = fit_resp.json()
    assert circle_data["type"] == "CIRCLE"
    assert np.isclose(circle_data["radius"], 15.0, atol=0.2)

    # Compile sketch
    compile_resp = client.post(
        f"/api/v1/projects/{pid}/sketch/compile",
        json={
            "entities": [{"type": "CIRCLE", "center": [0, 0], "radius": 15.0}],
            "depth_mm": 10.0,
            "operation": "extrude",
        },
    )
    assert compile_resp.status_code == 200, compile_resp.text
    comp_data = compile_resp.json()
    assert comp_data["is_solid"] is True
    assert comp_data["step_bytes_len"] > 500


def test_cad_auto_surface_and_generic_brep_api(fixture_client):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Auto Surface Project"}).json()
    pid = project["id"]

    # Small synthetic sphere
    u, v = np.mgrid[0 : 2 * np.pi : 12j, 0 : np.pi : 8j]
    pts = np.vstack([10 * np.cos(u).ravel() * np.sin(v).ravel(), 10 * np.sin(u).ravel() * np.sin(v).ravel(), 10 * np.cos(v).ravel()]).T

    # Auto-surface
    as_resp = client.post(
        f"/api/v1/projects/{pid}/cad/auto-surface",
        json={"points": pts.tolist(), "target_patches": 6, "closed_solid": True, "hybrid": False},
    )
    assert as_resp.status_code == 200, as_resp.text
    as_data = as_resp.json()
    assert as_data["is_solid"] is True
    assert as_data["step_bytes_len"] > 1000

    # Generic B-Rep
    gb_resp = client.post(
        f"/api/v1/projects/{pid}/cad/generic-brep",
        json={"points": pts.tolist()},
    )
    assert gb_resp.status_code == 200, gb_resp.text
    gb_data = gb_resp.json()
    assert gb_data["is_solid"] is True


def test_export_3mf_and_slicer_api(fixture_client, tmp_path):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "3MF Slicer Project"}).json()
    pid = project["id"]

    verts = [[0, 0, 0], [10, 0, 0], [0, 10, 0]]
    tris = [[0, 1, 2]]

    # 3MF Export
    resp = client.post(
        f"/api/v1/projects/{pid}/export/3mf",
        json={"vertices": verts, "triangles": tris, "title": "BracketPart"},
    )
    assert resp.status_code == 200, resp.text
    assert len(resp.content) > 0
    assert resp.headers["content-type"] == "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"

    # Slicer dispatch (dry run)
    dummy_step = tmp_path / "test.step"
    dummy_step.write_text("ISO-10303-21;")
    slicer_resp = client.post(
        f"/api/v1/projects/{pid}/slicer/open",
        json={"slicer": "bambu", "model_path": str(dummy_step), "dry_run": True},
    )
    assert slicer_resp.status_code == 200, slicer_resp.text
    assert slicer_resp.json()["status"] == "DRY_RUN"


def test_octree_streaming_api(fixture_client, tmp_path):
    from scan2cad_recovery.pointcloud_octree import PointCloudOctreeBuilder
    client, store_root = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Octree Streaming Project"}).json()
    pid = project["id"]

    # Build octree in project directory
    oct_dir = Path(store_root) / "project_files" / pid / "octree"
    builder = PointCloudOctreeBuilder(oct_dir, max_points_per_node=500, max_depth=2)
    pts = np.random.uniform(-10, 10, (1500, 3))
    builder.build(pts)

    # Test meta endpoint
    meta_resp = client.get(f"/api/v1/projects/{pid}/octree/meta")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert meta["total_points"] == 1500
    assert "r" in meta["nodes"]

    # Test node tile endpoint
    tile_resp = client.get(f"/api/v1/projects/{pid}/octree/node/r")
    assert tile_resp.status_code == 200
    assert len(tile_resp.content) > 0
    assert tile_resp.headers["content-type"] == "application/octet-stream"

