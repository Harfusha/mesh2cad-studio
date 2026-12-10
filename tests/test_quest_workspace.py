"""VR workspace parity: source/CAD renderer receives only actual preview geometry.

The Oculus/Unity part still requires real-headset validation. API tests assert
bounded, authenticated, non-mutating workspace operations.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from test_quest_capture import _project
from scan2cad_recovery.quest_workspace_api import pack_vr_preview
from scan2cad_recovery.store import Store, utc

pytestmark = pytest.mark.integration


def test_unity_preview_packs_real_surface_triangles_without_interpolating() -> None:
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


def test_vr_source_units_not_labeled_as_mm() -> None:
    preview = {"status": "PREVIEW_ONLY", "units": "source_units",
               "frame_id": "SCAN_RAW", "display_points": [[0., 1., 2.]]}
    response = pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id="scan")
    assert response["units"] == "source_units"
    assert "NO_PHYSICAL_SCALE_INSPECTION_ONLY" in response["warnings"]


def test_vr_binding_order_and_dict_subclass() -> None:
    class Binding(dict[str, str]):
        def __getitem__(self, key: str) -> str:
            return super().__getitem__(key).upper()

    plain: dict[str, str] = {
        "feature_id": "hole",
        "parameter_key": "radius",
        "surface_type": "cylinder",
    }
    preview = {
        "status": "PREVIEW_ONLY", "units": "mm",
        "display_vertices": [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
        "display_faces": [[0, 1, 2]] * 3,
        "display_face_bindings": [plain, None, Binding(plain)],
    }
    result = pack_vr_preview(preview, model_type="CAD_CANDIDATE", model_id="candidate")
    assert result["display_face_bindings"] == [
        {"triangle_index": 0, **plain},
        {"triangle_index": 2, **{key: value.upper() for key, value in plain.items()}},
    ]


@pytest.mark.parametrize("binding", [{}, {"feature_id": "hole", "parameter_key": "", "surface_type": "face"}, 42])
def test_vr_binding_rejects_bad_label_before_index_error(binding: Any) -> None:
    preview = {
        "status": "PREVIEW_ONLY", "units": "mm",
        "display_vertices": [[0, 0, 0]], "display_faces": [[0, 1, 2]],
        "display_face_bindings": [binding],
    }
    with pytest.raises(ValueError, match="^VR_PREVIEW_BINDINGS_INVALID$"):
        pack_vr_preview(preview, model_type="CAD_CANDIDATE", model_id="candidate")


@pytest.mark.parametrize("preview", [
    {"status": "PREVIEW_ONLY", "units": "mm", "display_vertices": [[0, 0, 0]],
     "display_faces": [[0, 1, 2]], "display_points": []},
    {"status": "PREVIEW_ONLY", "units": "mm", "display_points": [[0, float("nan"), 0]]},
    {"status": "PREVIEW_ONLY", "units": "mm", "display_points": [[1, 0]]},
    {"status": "PREVIEW_ONLY", "units": "mm", "display_points": [[0, 1, 2]] * 500001},
])
def test_untrusted_vr_preview_rejects_invalid_geometry(preview: Any) -> None:
    with pytest.raises(ValueError):
        pack_vr_preview(preview, model_type="SOURCE_SCAN", model_id="bad")


def test_vr_catalog_returns_current_sources_workflows_and_revision(
    fixture_client: tuple[TestClient, Path],
) -> None:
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


def test_vr_catalog_marks_adaptive_workflows_including_mode_selected_types(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, asset_id = _project(fixture_client)
    now = utc()
    rows: tuple[tuple[str, str, dict[str, Any]], ...] = (
        ("wf-adaptive-type", "ADAPTIVE_RECONSTRUCTION", {"mode": "ADAPTIVE_RECONSTRUCTION"}),
        ("wf-adaptive-mode", "DESIGN_AROUND", {
            "mode": "ADAPTIVE_RECONSTRUCTION", "primary_asset_id": asset_id,
        }),
        ("wf-ordinary", "REVERSE_ENGINEERING", {"parameters": {}}),
    )
    data_dir = fixture_client[1]
    with Store(data_dir).transaction() as connection:
        for workflow_id, workflow_type, payload in rows:
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (workflow_id, pid, workflow_type, "INTERRUPTED", "RESUME", json.dumps(payload), now, now),
            )

    response = client.get(f"/api/v1/projects/{pid}/quest/workspace/catalog")
    assert response.status_code == 200, response.text
    workflows = {item["workflow_id"]: item for item in response.json()["workflows"]}
    assert {workflow_id: item["adaptive"] for workflow_id, item in workflows.items()} == {
        "wf-adaptive-type": True,
        "wf-adaptive-mode": True,
        "wf-ordinary": False,
    }
    assert workflows["wf-adaptive-mode"]["asset_id"] == asset_id


def test_vr_symmetry_reviews_and_persists_each_axis_without_moving_source(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, aid = _project(fixture_client)
    model = f"/api/v1/projects/{pid}/quest/workspace/models/source/{aid}"
    preview = client.get(model + "?max_points=500").json()
    points = np.reshape(preview["xyz_points"] or preview["xyz_vertices"], (-1, 3))
    origin = np.mean(points, axis=0).tolist()
    route = model + "/symmetry"
    initial = client.post(route, json={})
    assert initial.status_code == 200, initial.text
    assert initial.json()["model_id"] == aid
    edits = [
        {"id": "suggested-0", "kind": "mirror", "order": 0, "origin": origin, "axis": [0, 1, 0]},
        {"id": "suggested-1", "kind": "rotation", "order": 2, "origin": origin, "axis": [0, 0, 1]},
    ]
    for edit in edits:
        saved = client.post(route, json={"axis": edit, "save": True})
        assert saved.status_code == 200, saved.text
        assert saved.json()["geometry_changed"] is False
        assert saved.json()["axes"][0]["id"] == edit["id"]
    reloaded = {axis["id"]: axis for axis in client.post(route, json={}).json()["axes"]}
    for edit in edits:
        assert reloaded[edit["id"]]["axis"] == edit["axis"]
        assert reloaded[edit["id"]]["origin"] == pytest.approx(origin)
    bad = client.post(route, json={"axis": {**edits[0], "axis": [0, 0, 0]}, "save": True})
    assert bad.status_code == 422
    assert client.get(model + "?max_points=500").json() == preview
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1


def test_vr_source_preview_after_calibration_stays_read_only(
    fixture_client: tuple[TestClient, Path],
) -> None:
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


def test_vr_workspace_rejects_bad_models_and_host_origin(
    fixture_client: tuple[TestClient, Path],
) -> None:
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


def test_vr_project_picker_is_bounded_authenticated_and_updates(
    fixture_client: tuple[TestClient, Path],
) -> None:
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
    assert all(
        set(p) == {"id", "name", "revision", "reconstruction_status"}
        and p["reconstruction_status"] == ""
        for p in listing["projects"]
    )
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


def test_vr_workspace_mesh_preview_exposes_actual_stl_triangles_only(
    fixture_client: tuple[TestClient, Path],
) -> None:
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

def test_vr_project_picker_can_reach_projects_beyond_first_batch(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, _ = fixture_client
    expected = []
    for index in range(128):
        response = client.post("/api/v1/projects",
                               json={"name": f"PCVR project {index:03d}"})
        assert response.status_code == 201, response.text
        expected.append(response.json()["id"])
    listing = client.get("/api/v1/quest/projects")
    assert listing.status_code == 200, listing.text
    assert len(listing.json()["projects"]) == 128
    assert listing.json()["truncated"] is False
    assert listing.json()["next_cursor"] is None

    for index in range(131):
        response = client.post("/api/v1/projects",
                               json={"name": f"More PCVR projects {index:03d}"})
        assert response.status_code == 201, response.text
        expected.append(response.json()["id"])
    listing = client.get("/api/v1/quest/projects")
    assert listing.status_code == 200, listing.text
    first = listing.json()
    assert len(first["projects"]) == 128
    assert first["truncated"] is True

    # A new project must not shift the boundary for a list already being read.
    added = client.post("/api/v1/projects", json={"name": "Created while listing"})
    assert added.status_code == 201, added.text
    second = client.get("/api/v1/quest/projects", params={"cursor": first["next_cursor"]})
    assert second.status_code == 200, second.text
    second = second.json()
    assert len(second["projects"]) == 128
    last = client.get("/api/v1/quest/projects", params={"cursor": second["next_cursor"]})
    assert last.status_code == 200, last.text
    last = last.json()
    assert len(last["projects"]) == 3
    assert last["truncated"] is False
    assert last["next_cursor"] is None
    listed = [p["id"] for page in (first, second, last) for p in page["projects"]]
    assert len(listed) == len(set(listed)) == len(expected)
    assert set(listed) == set(expected)
    assert client.get("/api/v1/quest/projects", params={"cursor": "invalid"}).status_code == 422


def test_vr_catalog_keeps_explicit_model_selection_within_its_project(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, project_id, _ = _project(fixture_client)
    _, other_project, foreign_asset = _project(fixture_client)
    store = Store(fixture_client[1])
    oldest_model = "cad-" + f"{0:024x}"
    foreign_model = "cad-" + f"{200:024x}"
    newest_asset = "asset-" + f"{200:024x}"
    with store.transaction() as connection:
        connection.executemany(
            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES (?,?,?,?,?,?,?)",
            [
                (f"artifact-{i:024x}", project_id if i < 129 else other_project,
                 f"cad-{i if i < 129 else 200:024x}", "model.stl", f"test/{i}/model.stl", "0" * 64,
                 f"2026-12-01T00:00:00.{i:06d}Z")
                for i in range(130)
            ],
        )
        connection.executemany(
            "INSERT INTO assets(id,project_id,kind,original_name,relative_path,sha256,created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            [
                (f"asset-{i:024x}", project_id, "stl", f"test-{i}.stl", f"test/{i}/input.stl",
                 "1" * 64, f"2026-12-01T00:00:00.{i:06d}Z")
                for i in range(72, 201)
            ],
        )
    path = f"/api/v1/projects/{project_id}/quest/workspace/catalog"
    baseline = client.get(path).json()
    assert len(baseline["candidates"]) == len(baseline["assets"]) == 128
    assert oldest_model not in {row["candidate_id"] for row in baseline["candidates"]}
    assert newest_asset not in {row["asset_id"] for row in baseline["assets"]}

    requested = client.get(path, params={"candidate_id": oldest_model, "asset_id": newest_asset})
    assert requested.status_code == 200, requested.text
    selected = requested.json()
    assert len(selected["candidates"]) == len(selected["assets"]) == 128
    assert selected["candidates"][-1]["candidate_id"] == oldest_model
    assert newest_asset in {row["asset_id"] for row in selected["assets"]}

    foreign = client.get(path, params={"candidate_id": foreign_model, "asset_id": foreign_asset})
    assert foreign.status_code == 200, foreign.text
    assert foreign.json()["candidates"] == baseline["candidates"]
    assert foreign.json()["assets"] == baseline["assets"]
    assert client.get(path, params={"candidate_id": "cad-invalid"}).status_code == 422
