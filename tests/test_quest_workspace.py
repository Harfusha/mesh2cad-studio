"""VR workspace parity: source/CAD renderer receives only actual preview geometry.

The Oculus/Unity part still requires real-headset validation. API tests assert
bounded, authenticated, non-mutating workspace operations.
"""
from __future__ import annotations

import math
import numpy as np
import pytest

from test_quest_capture import _project
from scan2cad_recovery.quest_workspace_api import pack_vr_preview

pytestmark = pytest.mark.integration


def test_unity_preview_packs_real_surface_triangles_without_interpolating():
    input_preview = {
        "status": "PREVIEW_ONLY",
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "display_vertices": [[0, 0, 0], [10, 0, 0], [0, 5, 0]],
        "display_faces": [[0, 1, 2]],
        "display_points": [[2, 1, 0], [3, 2, 0]],
        "source_sha256": "f" * 64,
    }
    packed = pack_vr_preview(input_preview, model_type="SOURCE_SCAN", model_id="asset-123")
    assert packed["schema"] == "scan2cad.vr.model.v1"
    assert packed["status"] == "PREVIEW_ONLY"
    assert packed["vertex_count"] == 3
    assert packed["triangle_count"] == 1
    assert packed["point_count"] == 2
    assert packed["xyz_vertices"] == [0., 0., 0., 10., 0., 0., 0., 5., 0.]
    assert packed["triangle_indices"] == [0, 1, 2]
    assert packed["xyz_points"] == [2., 1., 0., 3., 2., 0.]
    assert packed["inspection_transform_independent"] is True
    assert packed["metrology_certified"] is False
    assert packed["geometry_changed"] is False


def test_vr_source_units_not_labeled_as_mm():
    preview = {"status": "PREVIEW_ONLY", "units": "source_units",
               "frame_id": "SCAN_RAW", "display_points": [[0., 1., 2.]]}
    response = pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id="scan")
    assert response["units"] == "source_units"
    assert "NO_PHYSICAL_SCALE_INSPECTION_ONLY" in response["warnings"]


@pytest.mark.parametrize("preview", [
    {"status": "PREVIEW_ONLY", "units": "mm", "display_vertices": [[0, 0, 0]],
     "display_faces": [[0, 1, 2]], "display_points": []},
    {"status": "PREVIEW_ONLY", "units": "mm", "display_points": [[0, float("nan"), 0]]},
    {"status": "PREVIEW_ONLY", "units": "mm", "display_points": [[1, 0]]},
    {"status": "PREVIEW_ONLY", "units": "mm", "display_points": [[0, 1, 2]] * 500001},
])
def test_untrusted_vr_preview_rejects_invalid_geometry(preview):
    with pytest.raises(ValueError):
        pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id="bad")


def test_vr_catalog_returns_current_sources_workflows_and_revision(fixture_client):
    client, pid, aid = _project(fixture_client)
    response = client.get(f"/api/v1/projects/{pid}/quest/workspace/catalog")
    assert response.status_code == 200, response.text
    catalog = response.json()
    assert catalog["schema"] == "scan2cad.vr.catalog.v1"
    assert catalog["project_id"] == pid
    assert catalog["revision"] == 1
    assert len(catalog["assets"]) == 1
    assert catalog["assets"][0]["asset_id"] == aid
    assert catalog["assets"][0]["calibrated"] is False
    assert catalog["pending_questions"] == 0
    assert catalog["geometry_changed"] is False

    path = f"/api/v1/projects/{pid}/quest/workspace/models/source/{aid}"
    preview = client.get(path + "?max_points=500")
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert result["schema"] == "scan2cad.vr.model.v1"
    assert result["model_type"] == "SOURCE_SCAN"
    assert result["model_id"] == aid
    assert result["metrology_certified"] is False
    assert result["units"] == "source_units"
    assert result["point_count"] > 0 or result["triangle_count"] > 0
    assert len(result["xyz_points"]) == 3 * result["point_count"]
    assert len(result["xyz_vertices"]) == 3 * result["vertex_count"]
    assert len(result["triangle_indices"]) == 3 * result["triangle_count"]
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1


def test_vr_source_preview_after_calibration_stays_read_only(fixture_client):
    client, pid, aid = _project(fixture_client)
    calibrated = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid,
              "scale_mm_per_source_unit": 1.0,
              "reference_id": "physical-caliper-verification", "user_confirmed": True},
    )
    assert calibrated.status_code == 200, calibrated.text
    result = client.get(
        f"/api/v1/projects/{pid}/quest/workspace/models/source/{aid}?max_points=500"
    )
    assert result.status_code == 200, result.text
    assert result.json()["units"] == "mm"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2


def test_vr_workspace_rejects_bad_models_and_host_origin(fixture_client):
    client, pid, aid = _project(fixture_client)
    assert client.get(
        f"/api/v1/projects/{pid}/quest/workspace/models/source/../../bad"
    ).status_code in (400, 404, 422)
    invalid = client.get(
        f"/api/v1/projects/{pid}/quest/workspace/models/source/asset-invalid"
    )
    assert invalid.status_code == 422
    forbidden = client.get(
        f"/api/v1/projects/{pid}/quest/workspace/catalog",
        headers={"Origin": "http://attacker.example"},
    )
    assert forbidden.status_code == 403
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1


def test_vr_project_picker_is_bounded_authenticated_and_updates(fixture_client):
    client, pid, aid = _project(fixture_client)
    project_two = client.post("/api/v1/projects", json={"name": "Second VR project"})
    assert project_two.status_code == 201, project_two.text
    second_id = project_two.json()["id"]

    response = client.get("/api/v1/quest/projects")
    assert response.status_code == 200, response.text
    listing = response.json()
    assert listing["schema"] == "scan2cad.vr.projects.v1"
    assert listing["truncated"] is False
    assert {x["id"] for x in listing["projects"]} == {pid, second_id}
    assert all(set(p) == {"id", "name", "revision"} for p in listing["projects"])
    assert all(x["revision"] >= 0 for x in listing["projects"])
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1
    assert client.get(f"/api/v1/projects/{second_id}").json()["revision"] == 0

    forbidden = client.get(
        "/api/v1/quest/projects",
        headers={"Origin": "http://attacker.example"},
    )
    assert forbidden.status_code == 403

    unauthenticated = client.get(
        "/api/v1/quest/projects",
        headers={"Authorization": "Bearer invalid"},
    )
    assert unauthenticated.status_code in (401, 403)


def test_vr_workspace_mesh_preview_exposes_actual_stl_triangles_only(fixture_client):
    import trimesh
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Triangle preview"})
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    scan = trimesh.creation.box(extents=(20., 40., 6.))
    scan.update_faces(np.arange(len(scan.faces)-1))
    raw = scan.export(file_type="stl")
    upload = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=part.stl",
        content=raw, headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    aid = upload.json()["asset_id"]
    endpoint = f"/api/v1/projects/{pid}/quest/workspace/models/source/{aid}?max_points=300"
    mesh = client.get(endpoint)
    assert mesh.status_code == 200, mesh.text
    payload = mesh.json()
    assert payload["model_type"] == "SOURCE_SCAN"
    assert payload["units"] == "source_units"
    assert payload["triangle_count"] == len(scan.faces)
    assert payload["vertex_count"] == 3 * len(scan.faces)
    assert len(payload["xyz_vertices"]) == 3 * payload["vertex_count"]
    assert len(payload["triangle_indices"]) == 3 * payload["triangle_count"]
    assert payload["geometry_changed"] is False
    assert payload["metrology_certified"] is False

    # Legacy browser endpoint remains point-based for compatibility.
    browser_preview = client.get(
        f"/api/v1/projects/{pid}/assets/{aid}/preview?max_points=300"
    )
    assert browser_preview.status_code == 200, browser_preview.text
    assert "display_vertices" not in browser_preview.json()
    assert "display_faces" not in browser_preview.json()
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1

def test_vr_project_picker_reports_exact_128_item_limit(fixture_client):
    client, _ = fixture_client
    for index in range(128):
        response = client.post("/api/v1/projects",
                               json={"name": f"PCVR project {index:03d}"})
        assert response.status_code == 201, response.text
    listing = client.get("/api/v1/quest/projects")
    assert listing.status_code == 200, listing.text
    assert len(listing.json()["projects"]) == 128
    assert listing.json()["truncated"] is False

    overflow = client.post("/api/v1/projects", json={"name": "Overflow project"})
    assert overflow.status_code == 201
    listing = client.get("/api/v1/quest/projects")
    assert listing.status_code == 200, listing.text
    assert len(listing.json()["projects"]) == 128
    assert listing.json()["truncated"] is True
    assert listing.json()["projects"][0]["id"] == overflow.json()["id"]
