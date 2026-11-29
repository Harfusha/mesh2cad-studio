"""Integration tests for L-bracket geometry, CAD build, API and CLI (§RE-002)."""
from __future__ import annotations
import hashlib, json, os, subprocess, sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from conftest import ROOT
from scan2cad_recovery.api import create_app
from scan2cad_recovery.importers import load_scan
from scan2cad_recovery.bracket_geometry import bracket_proposal
from scan2cad_recovery.cad_worker import build_bracket, BuildError
pytestmark = pytest.mark.integration


BRACKET_PLY = ROOT / "fixtures" / "synthetic_angle_bracket.ply"


def test_bracket_points_and_proposal():
    assert BRACKET_PLY.is_file()
    scan = load_scan(BRACKET_PLY, "ply")
    proposal = bracket_proposal(scan)
    assert proposal["family"] == "ANGLE_BRACKET_L"
    p = proposal["parameters"]
    assert 48.0 <= p["arm_length_x"] <= 52.0
    assert 38.0 <= p["arm_length_z"] <= 42.0
    assert 28.0 <= p["width"] <= 32.0
    assert 3.5 <= p["thickness"] <= 6.5
    assert p["hole_diameter"] == 4.0


def test_native_bracket_cad_build(tmp_path):
    target = tmp_path / "bracket_cad"
    params = {
        "arm_length_x": 50.0,
        "arm_length_z": 40.0,
        "width": 30.0,
        "thickness": 5.0,
        "hole_diameter": 4.0,
    }
    report = build_bracket(params, target)
    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True
    assert (target / "model.step").is_file()
    assert (target / "model.stl").is_file()
    assert (target / "model.py").is_file()
    assert (target / "model.cad.json").is_file()

    # Re-running build with invalid parameters fails
    with pytest.raises(BuildError):
        build_bracket({**params, "thickness": 60.0}, tmp_path / "bad_thick")


def test_api_bracket_flow_and_rebuild(tmp_path):
    ws = tmp_path / "workspace"
    token = "bracket-tok-" + ("B" * 40)
    app = create_app(ws, token)
    c = TestClient(app, base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create project & upload
    pr = c.post("/api/v1/projects", json={"name": "L-Bracket Project"}, headers=headers)
    pid = pr.json()["id"]

    ar = c.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=bracket.ply",
        content=BRACKET_PLY.read_bytes(),
        headers=headers,
    )
    assert ar.status_code == 201
    aid = ar.json()["asset_id"]

    # 2. Calibrate
    c.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid, "scale_mm_per_source_unit": 1.0, "reference_id": "cal-bracket", "user_confirmed": True},
        headers=headers,
    )

    # 3. Analyze as ANGLE_BRACKET_L
    prop = c.post(
        f"/api/v1/projects/{pid}/analyze",
        json={"expected_revision": 2, "asset_id": aid, "family": "ANGLE_BRACKET_L"},
        headers=headers,
    )
    assert prop.status_code == 201, prop.text
    pdata = prop.json()
    assert pdata["family"] == "ANGLE_BRACKET_L"
    proposal_id = pdata["proposal_id"]

    # 4. Build CAD candidate
    build_resp = c.post(
        f"/api/v1/projects/{pid}/cad/build/bracket",
        json={"expected_revision": 3, "asset_id": aid, "proposal_id": proposal_id, "user_confirmed": True, **pdata["parameters"]},
        headers=headers,
    )
    assert build_resp.status_code == 201, build_resp.text
    cand = build_resp.json()
    cid = cand["candidate_id"]
    assert cand["validation"]["status"] == "INSUFFICIENT_DATA"
    assert "model.step" in cand["artifacts"]

    # 5. Rebuild with parameter modification
    rebuild_resp = c.post(
        f"/api/v1/projects/{pid}/cad/candidates/{cid}/rebuild",
        json={"expected_revision": 4, "changes": {"arm_length_x": 55.0}, "unlock_parameters": ["arm_length_x"], "user_confirmed": True},
        headers=headers,
    )
    assert rebuild_resp.status_code == 201, rebuild_resp.text
    reb_cand = rebuild_resp.json()
    new_cid = reb_cand["candidate_id"]
    assert new_cid != cid

    # 6. Retrieve candidate detail & verify updated CadIR
    detail_resp = c.get(f"/api/v1/projects/{pid}/cad/candidates/{new_cid}", headers=headers)
    assert detail_resp.status_code == 200
    reb_detail = detail_resp.json()
    assert reb_detail["cad_ir"]["parameters"]["arm_length_x"]["value"] == 55.0
    assert reb_detail["lineage"]["parent_candidate_id"] == cid
    assert reb_detail["lineage"]["changed_parameters"] == {"arm_length_x": 55.0}


def test_cli_reconstruct_bracket_family(tmp_path):
    target = tmp_path / "cli_bracket_out"
    cmd = [
        sys.executable,
        "-m",
        "scan2cad_recovery.cli",
        str(BRACKET_PLY),
        "--output",
        str(target),
        "--scale-mm-per-source-unit",
        "1",
        "--reference-id",
        "cli-bracket-scale",
        "--family",
        "ANGLE_BRACKET_L",
        "--confirm-scale",
        "--confirm-cad",
    ]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=70)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["status"] == "INSUFFICIENT_DATA"
    assert (target / "model.step").is_file()
    cad_ir = json.loads((target / "model.cad.json").read_text())
    assert cad_ir["family"] == "ANGLE_BRACKET_L"
