from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
import numpy as np
import pytest
import trimesh
from scan2cad_recovery.store import Store, ident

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


def test_3mf_export_requires_project_candidate_and_slicer_api(fixture_client, tmp_path):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "3MF Slicer Project"}).json()
    pid = project["id"]

    verts = [[0, 0, 0], [10, 0, 0], [0, 10, 0]]
    tris = [[0, 1, 2]]

    # Arbitrary client geometry is not a manufacturing candidate.
    resp = client.post(
        f"/api/v1/projects/{pid}/export/3mf",
        json={"vertices": verts, "triangles": tris, "title": "BracketPart"},
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["code"] == "CANDIDATE_ID_REQUIRED"

    missing_candidate = client.post(
        f"/api/v1/projects/{pid}/export/3mf",
        json={"candidate_id": "cad-000000000000000000000000", "title": "BracketPart"},
    )
    assert missing_candidate.status_code == 404

    missing_project = client.post(
        "/api/v1/projects/project-000000000000000000000000/export/3mf",
        json={"candidate_id": "cad-000000000000000000000000"},
    )
    assert missing_project.status_code == 404

    # Slicer dispatch (dry run)
    dummy_step = tmp_path / "test.step"
    dummy_step.write_text("ISO-10303-21;")
    slicer_resp = client.post(
        f"/api/v1/projects/{pid}/slicer/open",
        json={"slicer": "bambu", "model_path": str(dummy_step), "dry_run": True},
    )
    assert slicer_resp.status_code == 200, slicer_resp.text
    assert slicer_resp.json()["status"] == "DRY_RUN"


def test_3mf_export_uses_confirmed_hash_checked_candidate(fixture_client):
    client, store_root = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Manufacturing Export"}).json()
    pid = project["id"]
    candidate_id = "cad-" + "a" * 24
    mesh = trimesh.creation.box(extents=[10.0, 10.0, 10.0])
    stl_bytes = mesh.export(file_type="stl")
    source_asset_id = ident("asset")
    source_stl_bytes = mesh.export(file_type="stl")
    from hashlib import sha256
    source_sha256 = sha256(source_stl_bytes).hexdigest()
    artifacts = {
        "model.step": b"ISO-10303-21;",
        "model.stl": stl_bytes,
        "model.cad.json": json.dumps({"schema_version": 1, "family": "PLATE_FOUR_HOLES"}).encode(),
        "model.py": b"# reviewed CAD source\n",
        "validation.json": json.dumps({
            "status": "VALID", "is_valid": True,
            "step_roundtrip_valid": True, "solid_count": 1,
        }).encode(),
        "lineage.json": json.dumps({
            "schema_version": 1, "candidate_id": candidate_id,
            "status": "USER_CONFIRMED", "family": "PLATE_FOUR_HOLES",
            "source_asset_id": source_asset_id, "source_sha256": source_sha256,
        }).encode(),
    }
    store = Store(store_root)
    with store.transaction() as connection:
        source_relative = f"raw/{source_asset_id}.stl"
        store.publish(pid, source_relative, source_stl_bytes)
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (source_asset_id, pid, "stl", source_relative, source_sha256, "confirmed-source.stl", "2026-11-24T00:00:00+00:00"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (source_asset_id, pid, 1.0, "USER_CONFIRMED_TEST_SCALE", "2026-11-24T00:00:00+00:00"),
        )
        for kind, payload in artifacts.items():
            relative = f"cad/{candidate_id}/{kind}"
            digest = store.publish(pid, relative, payload)
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (ident("artifact"), pid, candidate_id, kind, relative, digest, "2026-11-24T00:00:00+00:00"),
            )

    response = client.post(
        f"/api/v1/projects/{pid}/export/3mf",
        json={"candidate_id": candidate_id, "title": "Část\r\nBad"},
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"
    assert response.headers["x-scan2cad-candidate-id"] == candidate_id
    assert response.headers["x-scan2cad-candidate-sha256"]
    assert "\r" not in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        model_xml = archive.read("3D/3dmodel.model").decode("utf-8")
    assert "Část" in model_xml and "Bad" in model_xml

    report = client.get(
        f"/api/v1/projects/{pid}/metrology/report",
        params={"candidate_id": candidate_id},
    )
    assert report.status_code == 200, report.text
    assert report.json()["overall_status"] == "INSUFFICIENT_DATA"
    assert report.json()["provenance"]["candidate_sha256"]

    heatmap = client.get(
        f"/api/v1/projects/{pid}/metrology/heatmap",
        params={"candidate_id": candidate_id},
    )
    assert heatmap.status_code == 200, heatmap.text
    assert heatmap.json()["candidate_id"] == candidate_id
    assert heatmap.json()["distance_kind"] == "EXACT_POINT_TO_TRIANGLE_UNSIGNED"
    assert heatmap.json()["rms_deviation_mm"] == pytest.approx(0.0, abs=1e-9)
    assert heatmap.json()["calibrated"] is False
    assert heatmap.json()["pcvr_ready"] is True

    heatmap_ply = client.get(
        f"/api/v1/projects/{pid}/metrology/heatmap.ply",
        params={"candidate_id": candidate_id},
    )
    assert heatmap_ply.status_code == 200, heatmap_ply.text
    assert b"element vertex" in heatmap_ply.content
    assert heatmap_ply.headers["X-Candidate-SHA256"] == heatmap.json()["candidate_sha256"]
    ply_summary = json.loads(heatmap_ply.headers["X-Heatmap-Summary"])
    assert ply_summary["candidate_id"] == candidate_id
    assert ply_summary["point_count"] == heatmap.json()["point_count"]


def test_metrology_report_requires_an_exact_candidate(fixture_client):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Metrology Binding"}).json()
    pid = project["id"]

    missing = client.get(f"/api/v1/projects/{pid}/metrology/report")
    assert missing.status_code == 422

    unknown = client.get(
        f"/api/v1/projects/{pid}/metrology/report",
        params={"candidate_id": "cad-" + "a" * 24},
    )
    assert unknown.status_code == 404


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


def test_deviation_heatmap_and_clean_api(fixture_client, tmp_path):
    client, store_root = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Heatmap & Clean Test"}).json()
    pid = project["id"]

    # 1. Test clean API with symmetry and CAD snapping
    pts = np.random.uniform(-10, 10, (100, 3)).tolist()
    clean_resp = client.post(
        f"/api/v1/projects/{pid}/clean",
        json={"points": pts, "snap_primitives": True, "heal_symmetry": True},
    )
    assert clean_resp.status_code == 200, clean_resp.text
    clean_data = clean_resp.json()
    assert clean_data["cleaned_success"] is True
    assert "symmetry_metrics" in clean_data
    assert "primitive_snap_metrics" in clean_data

    # 2. Test metrology heatmap endpoint with pre-stored artifact
    # Store dummy deviation_heatmap.ply artifact in project store
    from hashlib import sha256
    from scan2cad_recovery.store import Store
    store = Store(store_root)
    ply_content = b"ply\nformat ascii 1.0\nelement vertex 2\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n0 0 0 0 255 0\n1 1 1 255 0 0\n"
    digest = sha256(ply_content).hexdigest()
    cid = "cad-" + "a" * 24
    rel_path = f"cad/{cid}/deviation_heatmap.ply"
    full_path = Path(store_root) / "project_files" / pid / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(ply_content)

    with store.transaction() as c:
        c.execute(
            "INSERT INTO artifacts(id, project_id, candidate_id, kind, relative_path, sha256, created_at) VALUES(?,?,?,?,?,?,?)",
            ("art-heat-1", pid, cid, "deviation_heatmap.ply", rel_path, digest, "2026-11-22T00:00:00Z"),
        )

    # A stale project-level heatmap cannot stand in for a bound, calibrated source.
    heat_meta = client.get(
        f"/api/v1/projects/{pid}/metrology/heatmap",
        params={"candidate_id": cid},
    )
    assert heat_meta.status_code == 409
    assert heat_meta.json()["error"]["code"] == "CANDIDATE_ARTIFACTS_INCOMPLETE"

    heat_ply = client.get(
        f"/api/v1/projects/{pid}/metrology/heatmap.ply",
        params={"candidate_id": cid},
    )
    assert heat_ply.status_code == 409


