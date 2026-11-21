"""Review-only PCVR geometry candidates, retention and provenance tests."""
from __future__ import annotations

import hashlib

import numpy as np
import pytest

from scan2cad_recovery.quest_observations import provisional_ply
from scan2cad_recovery.quest_capture import CaptureError, import_capture_bundle
from scan2cad_recovery.store import Store
from conftest import PLY
from test_quest_capture import _fixture, _bundle, _project

pytestmark = pytest.mark.integration


def test_preview_ply_is_right_handed_deduplicated_and_read_only():
    cloud, count = provisional_ply([10., 20., 30., 11., 20., 30., 14., 20., 34.])
    text = cloud.decode("ascii")
    assert count == 2
    assert "status REVIEW_ONLY_UNCALIBRATED_CAMERA_POSES" in text
    assert "10.000 20.000 -30.000" in text
    assert "14.000 20.000 -34.000" in text
    assert "element face 0" in text


def test_rejects_invalid_stereo_review_geometry():
    with pytest.raises(CaptureError):
        provisional_ply([1., 2.])
    with pytest.raises(CaptureError):
        provisional_ply([float("nan"), 0, 0])
    with pytest.raises(CaptureError):
        provisional_ply([10., -501., 0.])


def test_calibrated_capture_persists_separate_review_ply_and_keeps_source_immutable(
        fixture_client, tmp_path):
    client, workspace = fixture_client
    _, pid, aid = _project(fixture_client)
    # The original asset is an immutable physical scan; calibration allows a
    # separate, clearly unverified stereo preview only.
    calibration = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid,
              "scale_mm_per_source_unit": 1.0,
              "reference_id": "independent-caliper-measurement",
              "user_confirmed": True},
    )
    assert calibration.status_code == 200, calibration.text
    manifest, files = _fixture(aid)
    bundle = tmp_path / "capture.zip"
    bundle.write_bytes(_bundle(manifest, files))
    original_sha = hashlib.sha256(PLY.read_bytes()).hexdigest()
    points = [float(v) for i in range(50) for v in (float(i*3), 3., 1.)]
    store = Store(workspace)
    result = import_capture_bundle(
        store, pid, 2, bundle, observed_points_unity_mm=points)
    assert result["revision"] == 3
    assert result["geometry_changed"] is False
    assert result["cad_export_allowed"] is False
    observed = result["provisional_observations"]
    assert observed["status"] == "REVIEW_ONLY"
    assert observed["point_count"] >= 10
    assert observed["source"] == "UNVERIFIED_STEREO"
    downloaded = client.get(observed["url"])
    assert downloaded.status_code == 200, downloaded.text
    assert hashlib.sha256(downloaded.content).hexdigest() == observed["sha256"]
    assert downloaded.content.startswith(b"ply\nformat ascii 1.0")
    captured = client.get(
        f"/api/v1/projects/{pid}/quest/captures/{result['workflow_id']}"
    )
    assert captured.status_code == 200, captured.text
    assert captured.json()["provisional_observations"] == observed
    with store.connect() as connection:
        row = store.row(connection, "assets", aid, pid)
        assert row["sha256"] == original_sha
        asset_rows = connection.execute(
            "SELECT count(*) FROM assets WHERE project_id=?", (pid,)
        ).fetchone()[0]
        assert asset_rows == 1


def test_capture_without_calibration_refuses_to_emit_geometry(
        fixture_client, tmp_path):
    _, workspace = fixture_client
    pid, aid = _project(fixture_client)
    manifest, files = _fixture(aid)
    bundle = tmp_path / "capture-no-scale.zip"
    bundle.write_bytes(_bundle(manifest, files))
    response = import_capture_bundle(
        Store(workspace), pid, 1, bundle,
        observed_points_unity_mm=[0., 0., 0.] * 40)
    assert response["status"] == "REVIEW_REQUIRED"
    assert response["provisional_observations"] is None
    assert response["geometry_changed"] is False


def test_provisional_observation_acceptance_requires_hash_confirmation_and_new_calibration(
        fixture_client, tmp_path):
    client, workspace = fixture_client
    _, pid, aid = _project(fixture_client)
    calibration = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid,
              "scale_mm_per_source_unit": 1.0,
              "reference_id": "physical-caliper-measured", "user_confirmed": True},
    )
    assert calibration.status_code == 200, calibration.text
    manifest, files = _fixture(aid)
    path = tmp_path / "review.zip"
    path.write_bytes(_bundle(manifest, files))
    points = [float(v) for i in range(20) for v in (float(i*4), 1., 1.)]
    imported = import_capture_bundle(
        Store(workspace), pid, 2, path, observed_points_unity_mm=points)
    detail = imported["provisional_observations"]
    endpoint = f"/api/v1/projects/{pid}/quest/captures/{imported['workflow_id']}/observations/accept"
    body = {"expected_revision": 3, "artifact_sha256": detail["sha256"]}
    assert client.post(endpoint, json={
        **body, "user_confirmed": False, "risk_acknowledged": True
    }).status_code == 409
    assert client.post(endpoint, json={
        **body, "user_confirmed": True, "risk_acknowledged": False
    }).status_code == 409
    assert client.post(endpoint, json={
        **body, "artifact_sha256": "f" * 64,
        "user_confirmed": True, "risk_acknowledged": True
    }).status_code == 409
    accepted = client.post(endpoint, json={
        **body, "user_confirmed": True, "risk_acknowledged": True
    })
    assert accepted.status_code == 201, accepted.text
    result = accepted.json()
    assert result["source_asset_id"] == aid
    assert result["asset_id"] != aid
    assert result["revision"] == 4
    assert result["original_scan_preserved"] is True
    assert result["metrology_certified"] is False
    assert result["cad_export_allowed"] is False
    assert result["status"] == "UNCALIBRATED_REQUIRES_NEW_REGISTRATION"
    with Store(workspace).connect() as c:
        assert c.execute(
            "SELECT count(*) FROM assets WHERE project_id=?", (pid,)
        ).fetchone()[0] == 2
        assert c.execute(
            "SELECT count(*) FROM calibrations WHERE project_id=?",
            (pid,)
        ).fetchone()[0] == 1
    assert client.post(endpoint, json={
        **body, "expected_revision": 4,
        "user_confirmed": True, "risk_acknowledged": True,
    }).status_code == 409
