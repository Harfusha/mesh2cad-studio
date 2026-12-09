"""Review-only PCVR geometry candidates, retention and provenance tests."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.quest_observations import provisional_ply
from scan2cad_recovery.quest_capture import CaptureError, import_capture_bundle
from scan2cad_recovery.store import Store
from conftest import PLY
from test_quest_capture import _fixture, _bundle, _project

pytestmark = pytest.mark.integration


def test_preview_ply_is_right_handed_deduplicated_and_read_only() -> None:
    cloud, count = provisional_ply([10., 20., 30., 11., 20., 30., 14., 20., 34.])
    text = cloud.decode("ascii")
    assert count == 2
    assert "status REVIEW_ONLY_UNCALIBRATED_CAMERA_POSES" in text
    assert "10.000 20.000 -30.000" in text
    assert "14.000 20.000 -34.000" in text
    assert "element face 0" in text


def test_rejects_invalid_stereo_review_geometry() -> None:
    with pytest.raises(CaptureError):
        provisional_ply([1., 2.])
    with pytest.raises(CaptureError):
        provisional_ply([float("nan"), 0, 0])
    with pytest.raises(CaptureError):
        provisional_ply([10., -501., 0.])


def test_calibrated_capture_persists_separate_review_ply_and_keeps_source_immutable(
    fixture_client: tuple[TestClient, Path], tmp_path: Path
) -> None:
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
    fixture_client: tuple[TestClient, Path], tmp_path: Path
) -> None:
    _, workspace = fixture_client
    _, pid, aid = _project(fixture_client)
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
    fixture_client: tuple[TestClient, Path], tmp_path: Path
) -> None:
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


def test_quest_observations_visible_in_vr_before_explicit_review_import(
    fixture_client: tuple[TestClient, Path], tmp_path: Path
) -> None:
    from scan2cad_recovery.quest_observations import parse_provisional_ply
    client, workspace = fixture_client
    _, pid, aid = _project(fixture_client)
    calibration = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid,
              "scale_mm_per_source_unit": 1.0,
              "reference_id": "measured-caliper-source-scale",
              "user_confirmed": True},
    )
    assert calibration.status_code == 200, calibration.text
    manifest, photos = _fixture(aid)
    archive = tmp_path / "vr-observed.zip"
    archive.write_bytes(_bundle(manifest, photos))
    result = import_capture_bundle(
        Store(workspace), pid, 2, archive,
        observed_points_unity_mm=[
            float(v) for i in range(28) for v in (i * 3., 1., 2.)
        ],
    )
    observed = result["provisional_observations"]
    workflow_id = result["workflow_id"]
    catalog_resp = client.get(f"/api/v1/projects/{pid}/quest/workspace/catalog")
    assert catalog_resp.status_code == 200, catalog_resp.text
    choices = catalog_resp.json()["observations"]
    assert len(choices) == 1
    assert choices[0]["workflow_id"] == workflow_id
    assert choices[0]["point_count"] == observed["point_count"]
    assert choices[0]["sha256"] == observed["sha256"]
    assert choices[0]["accepted"] is False

    model = client.get(
        f"/api/v1/projects/{pid}/quest/workspace/models/quest/{workflow_id}"
    )
    assert model.status_code == 200, model.text
    preview = model.json()
    assert preview["model_type"] == "QUEST_OBSERVATION"
    assert preview["status"] == "PREVIEW_ONLY"
    assert preview["frame_id"] == "QUEST_OBJECT_LOCAL_REVIEW_ONLY"
    assert preview["units"] == "mm"
    assert preview["triangle_count"] == 0
    assert preview["point_count"] == observed["point_count"]
    assert preview["xyz_points"][2] == -2.
    assert preview["accepted"] is False
    assert preview["metrology_certified"] is False
    assert "QUEST_UNVERIFIED_OBSERVATIONS_REQUIRE_EXPLICIT_REVIEW" in preview["warnings"]
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 3
    points = parse_provisional_ply(client.get(observed["url"]).content)
    assert points.shape == (observed["point_count"], 3)

    accepted = client.post(
        f"/api/v1/projects/{pid}/quest/captures/{workflow_id}/observations/accept",
        json={"expected_revision": 3,
              "artifact_sha256": observed["sha256"],
              "user_confirmed": True, "risk_acknowledged": True},
    )
    assert accepted.status_code == 201, accepted.text
    updated = client.get(f"/api/v1/projects/{pid}/quest/workspace/catalog").json()
    assert updated["observations"][0]["accepted"] is True
    assert updated["revision"] == 4
    # The original scanned source remains separate from accepted evidence.
    assert len(updated["assets"]) == 2


def test_provisional_ply_parser_rejects_invented_faces_and_bad_provenance() -> None:
    from scan2cad_recovery.quest_observations import parse_provisional_ply
    valid, count = provisional_ply([
        float(v) for i in range(12) for v in (i * 3., 1., 2.)
    ])
    assert parse_provisional_ply(valid).shape == (count, 3)
    with pytest.raises(CaptureError):
        parse_provisional_ply(valid.replace(b"element face 0", b"element face 1"))
    with pytest.raises(CaptureError):
        parse_provisional_ply(valid.replace(b"REVIEW_ONLY_UNCALIBRATED_CAMERA_POSES", b"VERIFIED"))
    with pytest.raises(CaptureError):
        parse_provisional_ply(valid + b"1 2 3\\n")
