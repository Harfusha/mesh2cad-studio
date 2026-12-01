"""Integration tests for AI and OpenCode API endpoints (§32–33)."""
from __future__ import annotations
import io, json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from conftest import ROOT, PLY
from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import Store
pytestmark = pytest.mark.integration


@pytest.fixture
def client_env(tmp_path):
    ws = tmp_path / "workspace"
    token = "ai-test-token-" + ("A" * 40)
    app = create_app(ws, token)
    c = TestClient(app, base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}
    return c, headers, ws


def test_ai_interpret(client_env):
    c, headers, _ = client_env
    # Sleeve intent
    r = c.post("/api/v1/ai/interpret", json={"text": "Souosé pouzdro vnější r=18 vnitřní r=7 výška 22"}, headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert data["parameters"]["outer_radius"] == 18.0
    assert data["parameters"]["bore_radius"] == 7.0
    assert data["parameters"]["height"] == 22.0

    # Guard intent
    r2 = c.post("/api/v1/ai/interpret", json={"text": "Clearance montážní ochrana rám vůle 0.5 mm"}, headers=headers)
    assert r2.status_code == 200, r2.text
    data2 = r2.json()
    assert data2["family"] == "DESIGN_AROUND_GUARD"

    # Plate intent
    r3 = c.post("/api/v1/ai/interpret", json={"text": "Pravoúhlá destička 90 45 6 4"}, headers=headers)
    assert r3.status_code == 200, r3.text
    data3 = r3.json()
    assert data3["family"] == "PLATE_FOUR_HOLES"
    assert data3["parameters"]["length"] == 90.0
    assert data3["parameters"]["width"] == 45.0


def test_ai_hypotheses_without_scan_evidence_returns_no_hypotheses(client_env):
    c, headers, _ = client_env
    # Create project
    pr = c.post("/api/v1/projects", json={"name": "AI Hypo Test"}, headers=headers)
    pid = pr.json()["id"]

    # An empty project is not evidence for a specific part family.
    r = c.post(f"/api/v1/projects/{pid}/ai/hypotheses", json={}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == []


def test_ai_repair(client_env):
    c, headers, _ = client_env
    # Plate with overlapping holes
    bad_plate = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 15.0,
        "pitch_x": 75.0,
        "pitch_y": 35.0,
    }
    r = c.post("/api/v1/ai/repair", json={"family": "PLATE_FOUR_HOLES", "parameters": bad_plate}, headers=headers)
    assert r.status_code == 200, r.text
    res = r.json()
    assert len(res["corrections_made"]) >= 1
    repaired = res["repaired_parameters"]
    assert repaired["pitch_x"] + repaired["hole_diameter"] < repaired["length"]

    # Sleeve with thin wall
    bad_sleeve = {
        "outer_radius": 10.0,
        "bore_radius": 9.8,
        "height": 16.0,
    }
    r2 = c.post("/api/v1/ai/repair", json={"family": "COAXIAL_THROUGH_BORE_SLEEVE", "parameters": bad_sleeve}, headers=headers)
    assert r2.status_code == 200, r2.text
    res2 = r2.json()
    assert len(res2["corrections_made"]) >= 1
    assert res2["repaired_parameters"]["outer_radius"] >= res2["repaired_parameters"]["bore_radius"] + 1.0


def test_ai_repair_requires_missing_dimensions_instead_of_defaults(client_env):
    c, headers, _ = client_env
    response = c.post(
        "/api/v1/ai/repair",
        json={"family": "PLATE_FOUR_HOLES", "parameters": {"length": 80.0}},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "NEEDS_USER_INPUT"
    assert response.json()["missing_parameters"] == [
        "width", "thickness", "hole_diameter", "pitch_x", "pitch_y",
    ]
    assert response.json()["repaired_parameters"] == {"length": 80.0}


def test_ai_models_and_mcp_status(client_env):
    c, headers, _ = client_env
    # Models endpoint
    rm = c.get("/api/v1/ai/models", headers=headers)
    assert rm.status_code == 200, rm.text
    mdata = rm.json()
    assert "models" in mdata
    assert len(mdata["models"]) >= 3
    assert "active_model" in mdata
    assert "ollama_probe" in mdata

    # MCP status endpoint
    rc = c.get("/api/v1/mcp/status", headers=headers)
    assert rc.status_code == 200, rc.text
    cdata = rc.json()
    assert cdata["mcp_server"] == "scan2cad"
    from scan2cad_recovery.mcp_server import mcp
    import asyncio
    assert cdata["tools_count"] == len(asyncio.run(mcp.list_tools()))
    assert cdata["status"] == "SERVER_TOOLS_AVAILABLE"
    assert cdata["client_connection"] == "NOT_CHECKED"
    assert cdata["offline_mode"] is True


def test_mcp_status_does_not_register_or_change_config(client_env, monkeypatch):
    c, headers, _ = client_env
    import scan2cad_recovery.opencode_bridge as bridge
    def forbidden(*args, **kwargs):
        raise AssertionError('status check must not register anything')
    monkeypatch.setattr(bridge, 'verify_agent_integration', forbidden)
    monkeypatch.setattr(bridge, 'get_opencode_config_path', forbidden)
    response = c.get('/api/v1/mcp/status', headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()['client_connection'] == 'NOT_CHECKED'


def test_cad_candidate_preview(client_env):
    c, headers, _ = client_env
    # Create project and asset
    pr = c.post("/api/v1/projects", json={"name": "Preview Test"}, headers=headers)
    pid = pr.json()["id"]

    ar = c.post(f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=test.ply", content=PLY.read_bytes(), headers=headers)
    assert ar.status_code == 201, ar.text
    aid = ar.json()["asset_id"]

    # Calibrate
    c.post(f"/api/v1/projects/{pid}/calibrate", json={
        "expected_revision": 1,
        "asset_id": aid,
        "scale_mm_per_source_unit": 1.0,
        "reference_id": "cal-ref",
        "user_confirmed": True,
    }, headers=headers)

    # Propose
    prop = c.post(f"/api/v1/projects/{pid}/analyze", json={
        "expected_revision": 2,
        "asset_id": aid,
        "family": "PLATE_FOUR_HOLES",
    }, headers=headers)
    prop_id = prop.json()["proposal_id"]

    # Build
    build = c.post(f"/api/v1/projects/{pid}/cad/build", json={
        "expected_revision": 3,
        "asset_id": aid,
        "proposal_id": prop_id,
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 5.0,
        "pitch_x": 50.0,
        "pitch_y": 24.0,
        "user_confirmed": True,
    }, headers=headers)
    assert build.status_code == 201, build.text
    cid = build.json()["candidate_id"]

    # Fetch CAD 3D preview
    pv = c.get(f"/api/v1/projects/{pid}/cad/candidates/{cid}/preview?max_points=500", headers=headers)
    assert pv.status_code == 200, pv.text
    pv_data = pv.json()
    assert pv_data["status"] == "PREVIEW_ONLY"
    assert pv_data["frame_id"] == "PART_LOCAL"
    assert pv_data["units"] == "mm"
    assert len(pv_data["display_points"]) > 50
    assert "bounds" in pv_data
    assert "min" in pv_data["bounds"]
    assert "max" in pv_data["bounds"]
    bindings = pv_data.get("display_face_bindings")
    assert bindings is not None and len(bindings) == len(pv_data["display_faces"])
    assert any(binding and binding["parameter_key"] == "hole_diameter"
               and binding["surface_type"] == "CYLINDER" for binding in bindings)

    from scan2cad_recovery.quest_workspace_api import pack_vr_preview

    revision = c.get(f"/api/v1/projects/{pid}", headers=headers).json()["revision"]
    vr = c.get(
        f"/api/v1/projects/{pid}/quest/workspace/models/cad/{cid}?max_points=500",
        headers=headers,
    )
    assert vr.status_code == 200, vr.text
    assert vr.json() == pack_vr_preview(pv_data, model_type="CAD_CANDIDATE", model_id=cid)
    assert any(binding["parameter_key"] == "hole_diameter" for binding in vr.json()["display_face_bindings"])
    assert c.get(f"/api/v1/projects/{pid}", headers=headers).json()["revision"] == revision
