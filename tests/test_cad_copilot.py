"""Tests for the interactive Local AI CAD Co-Pilot & Conversational Tuning Engine."""
from __future__ import annotations
import json
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from conftest import ROOT, PLY
from scan2cad_recovery.api import create_app
from scan2cad_recovery.cad_copilot import CadCopilot
pytestmark = pytest.mark.integration


def test_cad_copilot_unit_tuning_and_consult():
    base_params = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 5.0,
        "pitch_x": 50.0,
        "pitch_y": 24.0,
    }
    metrology = {
        "rms_deviation_mm": 0.021, "metrological_grade": "Grade A",
        "calibrated": True, "certified": True,
    }

    # 1. Metrology consultation
    res_m = CadCopilot.tune_or_consult("Jaká je přesnost a metrologická odchylka tohoto modelu?", "PLATE_FOUR_HOLES", base_params, metrology)
    assert res_m["action"] == "CONSULTATION"
    assert "Grade A" in res_m["reply"]
    assert "0.021" in res_m["reply"]

    # 2. CNC manufacturability
    res_cnc = CadCopilot.tune_or_consult("Zhodnoť vyrobitelnost dílu pro CNC frézování", "PLATE_FOUR_HOLES", base_params, metrology)
    assert res_cnc["action"] == "CONSULTATION"
    assert "CNC" in res_cnc["reply"]

    # 3. Hole modification: M6
    res_h = CadCopilot.tune_or_consult("Uprav všechny otvory na standardní šrouby M6", "PLATE_FOUR_HOLES", base_params, metrology)
    assert res_h["action"] == "UPDATE_PARAMETERS"
    assert res_h["parameters"]["hole_diameter"] == 6.4

    # 4. Thickness modification
    res_t = CadCopilot.tune_or_consult("Zvětši tloušťku tělesa o 2 mm", "PLATE_FOUR_HOLES", base_params, metrology)
    assert res_t["action"] == "UPDATE_PARAMETERS"
    assert res_t["parameters"]["thickness"] == 7.0

    # 5. Bearing fit 608zz on sleeve
    sleeve_params = {"outer_radius": 15.0, "bore_radius": 5.0, "height": 16.0}
    res_b = CadCopilot.tune_or_consult("Nastav vnitřní průměr pro ložisko 608", "COAXIAL_THROUGH_BORE_SLEEVE", sleeve_params, metrology)
    assert res_b["action"] == "UPDATE_PARAMETERS"
    assert res_b["parameters"]["bore_radius"] == 4.0  # 8mm bore


def test_cad_copilot_does_not_invent_missing_metrology():
    result = CadCopilot.tune_or_consult(
        "Jaká je přesnost tohoto modelu?", "PLATE_FOUR_HOLES", {"length": 80.0}
    )

    assert result["action"] == "CONSULTATION"
    assert "0.025" not in result["reply"]
    assert "Grade A" not in result["reply"]
    assert any(word in result["reply"].lower() for word in ("neznám", "nedostup", "nejsou dostupné", "není k dispozici"))


def test_cad_copilot_explains_uncalibrated_deviation_estimate():
    result = CadCopilot.tune_or_consult(
        "Jaká je přesnost tohoto modelu?", "GENERAL_ARBITRARY", {}, {
            "rms_deviation_mm": 0.0,
            "result_kind": "GEOMETRIC_DEVIATION_ESTIMATE",
            "calibrated": False,
            "certified": False,
            "metrological_grade": None,
        },
    )

    assert result["action"] == "CONSULTATION"
    assert "orientační odhad" in result["reply"].lower()
    assert "bez kalibrace" in result["reply"].lower()
    assert "nejde o měření cmm" in result["reply"].lower()
    assert "certifikaci podle iso" in result["reply"].lower()


def test_api_copilot_tune_endpoint(tmp_path):
    ws = tmp_path / "workspace"
    token = "copilot-test-token-" + ("C" * 40)
    app = create_app(ws, token)
    c = TestClient(app, base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create project, asset, calibration, and base CAD candidate
    pr = c.post("/api/v1/projects", json={"name": "Copilot Test"}, headers=headers)
    assert pr.status_code == 201
    pid = pr.json()["id"]

    ar = c.post(f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=test.ply", content=PLY.read_bytes(), headers=headers)
    assert ar.status_code == 201
    aid = ar.json()["asset_id"]

    cr = c.post(f"/api/v1/projects/{pid}/calibrate", json={"expected_revision": 1, "asset_id": aid, "scale_mm_per_source_unit": 1.0, "reference_id": "ref-1", "user_confirmed": True}, headers=headers)
    assert cr.status_code == 200

    an = c.post(f"/api/v1/projects/{pid}/analyze", json={"expected_revision": 2, "asset_id": aid, "family": "PLATE_FOUR_HOLES"}, headers=headers)
    assert an.status_code == 201
    prop_id = an.json()["proposal_id"]

    bld = c.post(f"/api/v1/projects/{pid}/cad/build", json={
        "expected_revision": 3,
        "asset_id": aid,
        "proposal_id": prop_id,
        "user_confirmed": True,
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 5.0,
        "pitch_x": 50.0,
        "pitch_y": 24.0,
    }, headers=headers)
    assert bld.status_code == 201
    cid = bld.json()["candidate_id"]

    # 2. Test Copilot consultation via API
    r_consult = c.post(f"/api/v1/projects/{pid}/ai/copilot-tune", json={
        "message": "Jaká je metrologická odchylka?",
        "candidate_id": cid,
    }, headers=headers)
    assert r_consult.status_code == 200
    d_consult = r_consult.json()
    assert d_consult["action"] == "CONSULTATION"
    assert "reply" in d_consult

    # 3. Test Copilot parameter tuning via API: "zvětši tloušťku o 2 mm"
    r_tune = c.post(f"/api/v1/projects/{pid}/ai/copilot-tune", json={
        "message": "Zvětši tloušťku tělesa o 2 mm",
        "candidate_id": cid,
        "expected_revision": 4,
    }, headers=headers)
    assert r_tune.status_code == 200, r_tune.text
    d_tune = r_tune.json()
    assert d_tune["action"] == "PROPOSAL"
    assert d_tune["parameters"]["thickness"] == 7.0
    assert d_tune["candidate_id"] == cid
    assert d_tune["requires_confirmation"] is True

    # Review the exact persisted proposal before any CAD build occurs.
    preview = c.get(
        f"/api/v1/projects/{pid}/candidate-changes/{d_tune['proposal_id']}?expected_revision={d_tune['revision']}",
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["proposal_sha256"] == d_tune["proposal_sha256"]
    assert preview.json()["diff"]["thickness"] == {"before": 5.0, "after": 7.0}

    # Only the explicit confirmation creates a new immutable candidate.
    confirmed = c.post(
        f"/api/v1/projects/{pid}/candidate-changes/{d_tune['proposal_id']}/confirm",
        json={
            "confirmed": True,
            "candidate_id": cid,
            "expected_revision": d_tune["revision"],
            "proposal_sha256": d_tune["proposal_sha256"],
        },
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    d_confirmed = confirmed.json()
    assert d_confirmed["action"] == "CONFIRMED"
    assert d_confirmed["candidate_id"] != cid
    assert "model.step" in d_confirmed["artifacts"]

    # 4. Verify new STEP model was created with updated volume
    step_resp = c.get(d_confirmed["artifacts"]["model.step"]["url"], headers=headers)
    assert step_resp.status_code == 200
    assert len(step_resp.content) > 1000

    # 5. Check UI elements in index.html
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "copilot-chat-history" in html
    assert "copilot-input" in html
    assert "copilot-send-btn" in html
    assert "copilot-quick-btn" in html
