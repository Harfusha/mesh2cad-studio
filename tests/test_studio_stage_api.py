from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


def test_get_default_studio_stage_for_new_project(fixture_client):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Studio Stage Project"}).json()
    pid = project["id"]

    resp = client.get(f"/api/v1/projects/{pid}/studio/stage")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["project_id"] == pid
    assert data["stage"] == "scan"
    assert data["stage_index"] == 0
    assert data["source"] == "initial"
    assert "realtime_streamer" in data["active_tools"]
    assert len(data["pipeline"]) == 4
    assert [p["name"] for p in data["pipeline"]] == ["scan", "clean", "cad", "inspect_export"]


def test_set_studio_stage_and_persistence(fixture_client):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Stage Transition Test"}).json()
    pid = project["id"]

    # Transition to Step 2: Clean
    resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "clean", "stage_index": 1, "source": "pcvr"},
    )
    assert resp.status_code == 200, resp.text
    clean_data = resp.json()
    assert clean_data["stage"] == "clean"
    assert clean_data["stage_index"] == 1
    assert clean_data["source"] == "pcvr"
    assert "crop_box" in clean_data["active_tools"]
    assert "point_brush" in clean_data["active_tools"]

    # Transition to Step 3: CAD
    resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "cad", "source": "desktop"},
    )
    assert resp.status_code == 200, resp.text
    cad_data = resp.json()
    assert cad_data["stage"] == "cad"
    assert cad_data["stage_index"] == 2
    assert "cad_reconstruct" in cad_data["active_tools"]
    assert "feature_lines" in cad_data["active_tools"]

    # Transition to Step 4: Inspect & Export
    resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "inspect_export", "source": "pcvr"},
    )
    assert resp.status_code == 200, resp.text
    inspect_data = resp.json()
    assert inspect_data["stage"] == "inspect_export"
    assert inspect_data["stage_index"] == 3
    assert "heatmap_viewer" in inspect_data["active_tools"]
    assert "virtual_caliper" in inspect_data["active_tools"]

    # Verify persistent state on subsequent GET
    get_resp = client.get(f"/api/v1/projects/{pid}/studio/stage")
    assert get_resp.status_code == 200
    assert get_resp.json()["stage"] == "inspect_export"


def test_studio_stage_error_guards(fixture_client):
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Guard Test"}).json()
    pid = project["id"]

    # Nonexistent project
    resp = client.get("/api/v1/projects/project-000000000000000000000000/studio/stage")
    assert resp.status_code == 404

    # Invalid stage name
    resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "invalid_magic_stage"},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "INVALID_STAGE_NAME"

    for stage_name in (None, 42, []):
        resp = client.post(
            f"/api/v1/projects/{pid}/studio/stage",
            json={"stage": stage_name},
        )
        assert resp.status_code == 422
        assert resp.json()["detail"]["code"] == "INVALID_STAGE_NAME"

    # Invalid stage index
    resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "scan", "stage_index": 99},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "INVALID_STAGE_INDEX"

    for stage_index in (0, True, 1.0):
        resp = client.post(
            f"/api/v1/projects/{pid}/studio/stage",
            json={"stage": "clean", "stage_index": stage_index},
        )
        assert resp.status_code == 422
        assert resp.json()["detail"]["code"] == "INVALID_STAGE_INDEX"

    stage = client.get(f"/api/v1/projects/{pid}/studio/stage").json()
    assert stage["stage"] == "scan"
    assert stage["stage_index"] == 0
