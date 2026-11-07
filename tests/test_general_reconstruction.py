"""Tests for General Arbitrary B-Rep Scan-to-CAD Reconstruction Engine."""
from __future__ import annotations
import json
from pathlib import Path
import pytest
from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan, HAS_OCP
from scan2cad_recovery.cli import main as cli_main

FANDISK = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / "fandisk.ply"


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_reconstruct_arbitrary_fandisk(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    out = tmp_path / "fandisk_out"
    res = reconstruct_arbitrary_scan(FANDISK, out)

    assert res["status"] == "SUCCESS"
    assert res["is_valid"] is True
    assert res["volume_mm3"] > 0
    assert (out / "model.step").is_file()
    assert (out / "model.step").stat().st_size > 1000
    assert (out / "model.stl").is_file()
    assert (out / "model.cad.json").is_file()
    assert (out / "model.py").is_file()
    assert (out / "validation.json").is_file()

    val_data = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert val_data["status"] == "VALID"
    assert val_data["solid_count"] == 1


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_cli_general_arbitrary_scan(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    out = tmp_path / "cli_out"
    ret = cli_main([
        str(FANDISK),
        "--output", str(out),
        "--family", "GENERAL_ARBITRARY",
        "--confirm-scale",
        "--confirm-cad",
    ])
    assert ret == 0
    assert (out / "model.step").is_file()
    assert (out / "model.cad.json").is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_api_arbitrary_object_e2e(fixture_client):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    client, root = fixture_client
    # 1. Create project
    proj_resp = client.post("/api/v1/projects", json={"name": "Fandisk Arbitrary Test"})
    assert proj_resp.status_code == 201, proj_resp.text
    pid = proj_resp.json()["id"]

    # 2. Upload real fandisk PLY
    upload_resp = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=fandisk.ply",
        content=FANDISK.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload_resp.status_code == 201, upload_resp.text
    aid = upload_resp.json()["asset_id"]

    # 3. Calibrate
    cal_resp = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "fandisk-mm-direct",
            "user_confirmed": True,
        },
    )
    assert cal_resp.status_code == 200, cal_resp.text

    # 4. Propose automatic PCA frame
    prop_frame = client.post(f"/api/v1/projects/{pid}/frame/{aid}/propose")
    assert prop_frame.status_code == 200, prop_frame.text
    frame_data = prop_frame.json()
    assert frame_data["status"] == "PROPOSED_PENDING_CONFIRMATION"

    # 5. Analyze as GENERAL_ARBITRARY
    analyze_resp = client.post(
        f"/api/v1/projects/{pid}/analyze",
        json={
            "expected_revision": 2,
            "asset_id": aid,
            "family": "GENERAL_ARBITRARY",
        },
    )
    assert analyze_resp.status_code == 201, analyze_resp.text
    proposal = analyze_resp.json()
    assert proposal["family"] == "GENERAL_ARBITRARY"
    assert "bbox_x" in proposal["parameters"]
    assert "bbox_y" in proposal["parameters"]
    assert "bbox_z" in proposal["parameters"]
    assert "point_count" in proposal["parameters"]

    # 6. Build General CAD B-Rep Solid Candidate
    build_resp = client.post(
        f"/api/v1/projects/{pid}/cad/build/general",
        json={
            "expected_revision": 3,
            "asset_id": aid,
            "proposal_id": proposal["proposal_id"],
            "user_confirmed": True,
            **proposal["parameters"],
        },
    )
    assert build_resp.status_code == 201, build_resp.text
    cand = build_resp.json()
    assert "model.step" in cand["artifacts"]
    assert "model.stl" in cand["artifacts"]
    assert cand["validation"]["status"] in ("VALID", "INSUFFICIENT_DATA")

    # 7. Verify step download
    dl_resp = client.get(cand["artifacts"]["model.step"]["url"])
    assert dl_resp.status_code == 200
    assert len(dl_resp.content) > 10_000

