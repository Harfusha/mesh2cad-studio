"""Unit tests for Scan2CAD Studio MCP Server (§33.2)."""
from __future__ import annotations
from pathlib import Path
import json
import pytest
from conftest import ROOT, PLY
from scan2cad_recovery.store import Store
import scan2cad_recovery.mcp_server as ms


@pytest.fixture
def mcp_env(tmp_path):
    ws = tmp_path / "workspace"
    ms._data_dir = ws
    ms._store_instance = Store(ws)
    store = ms.get_store()
    with store.transaction() as c:
        pid = "project-mcp-001"
        c.execute("INSERT INTO projects(id, name, revision, created_at) VALUES (?, ?, ?, ?)",
                  (pid, "Synthetic MCP Test", 1, "2026-11-07T10:00:00Z"))
        # Add asset
        aid = "asset-mcp-001"
        rel_path = f"project_files/{pid}/raw/{aid}.ply"
        abs_path = ws / rel_path
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_bytes(PLY.read_bytes())
        import hashlib
        sha = hashlib.sha256(PLY.read_bytes()).hexdigest()
        c.execute("INSERT INTO assets(id, project_id, kind, relative_path, sha256, original_name, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (aid, pid, "ply", rel_path, sha, "fixture.ply", "2026-11-07T10:00:00Z"))
        c.execute("INSERT INTO calibrations(asset_id, project_id, scale, reference_id, created_at) VALUES (?, ?, ?, ?, ?)",
                  (aid, pid, 1.0, "cal-ref", "2026-11-07T10:00:00Z"))
    yield pid, aid, ws


def test_mcp_project_tools(mcp_env):
    pid, aid, ws = mcp_env
    ctx = ms.project_get_context(pid)
    assert ctx["status"] == "OK"
    assert ctx["project"]["id"] == pid
    assert len(ctx["assets"]) == 1

    obs = ms.project_list_observations(pid, aid)
    assert obs["status"] == "OK"
    assert any(o["type"] == "BOUNDING_BOX" for o in obs["observations"])
    assert any(o.get("family") in ("FOUR_HOLE_PLATE", "PLATE_FOUR_HOLES") for o in obs["observations"])

    constraints = ms.project_list_constraints(pid)
    assert constraints["status"] == "OK"
    assert len(constraints["constraints"]) >= 4


def test_mcp_geometry_tools(mcp_env):
    pid, aid, ws = mcp_env
    dist = ms.geometry_measure_distance([0, 0, 0], [10, 0, 0])
    assert dist["distance_mm"] == 10.0

    region = ms.geometry_inspect_region(pid, aid, x_min=-100, x_max=100)
    assert region["status"] == "OK"
    assert region["point_count"] > 100
    assert len(region["centroid"]) == 3

    plane = ms.geometry_fit_plane(pid, aid, distance_threshold_mm=0.5)
    assert plane["status"] == "OK"
    assert plane["inlier_count"] > 0
    assert len(plane["normal"]) == 3


def test_mcp_cad_tools(mcp_env):
    pid, aid, ws = mcp_env
    param_res = ms.cad_set_parameter(pid, "length", 90.0)
    assert param_res["status"] == "ACCEPTED"
    assert param_res["value"] == 90.0

    rej = ms.cad_set_parameter(pid, "length", -5.0)
    assert rej["status"] == "REJECTED"

    rebuilt_plate = ms.cad_rebuild(pid, "FOUR_HOLE_PLATE", {"length": 80, "width": 40, "thickness": 5, "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24})
    assert rebuilt_plate["status"] == "OK"
    assert rebuilt_plate["volume_mm3"] > 10000

    rebuilt_sleeve = ms.cad_rebuild(pid, "COAXIAL_THROUGH_BORE_SLEEVE", {"outer_radius": 15, "bore_radius": 6, "height": 16})
    assert rebuilt_sleeve["status"] == "OK"
    assert rebuilt_sleeve["volume_mm3"] > 9000

    val = ms.cad_validate(pid)
    assert val["status"] == "VALID"
    assert val["manifold"] is True


def test_mcp_workflow_and_questions(mcp_env):
    pid, aid, ws = mcp_env
    q = ms.question_get_pending(pid)
    assert q["status"] == "OK"

    resolved = ms.question_resolve(pid, "q-001", "CONFIRMED")
    assert resolved["status"] == "RESOLVED"

    wf = ms.workflow_get_status(pid)
    assert wf["status"] == "OK"
    assert ms.workflow_pause(pid)["status"] == "PAUSED"
    assert ms.workflow_resume(pid)["status"] == "RUNNING"
    assert ms.workflow_cancel(pid)["status"] == "CANCELLED"


def test_agent_registrations_antigravity_codex_opencode(tmp_path):
    from scan2cad_recovery.opencode_bridge import (
        ensure_antigravity_mcp_registered,
        ensure_codex_mcp_registered,
        verify_agent_integration,
    )
    ag = ensure_antigravity_mcp_registered(tmp_path)
    assert ag["status"] == "REGISTERED"
    assert ag["agent"] == "Antigravity"
    ag_cfg = json.loads(Path(ag["config_path"]).read_text(encoding="utf-8"))
    assert "scan2cad" in ag_cfg["mcpServers"]

    cdx = ensure_codex_mcp_registered(tmp_path)
    assert cdx["status"] == "REGISTERED"
    assert cdx["agent"] == "Codex"
    cdx_cfg = json.loads(Path(cdx["config_path"]).read_text(encoding="utf-8"))
    assert "scan2cad" in cdx_cfg["mcpServers"]

    rep = verify_agent_integration(tmp_path)
    assert rep["status"] == "READY"
    assert rep["tools_count"] == 16
    assert rep["antigravity"]["status"] == "REGISTERED"
    assert rep["codex"]["status"] == "REGISTERED"
