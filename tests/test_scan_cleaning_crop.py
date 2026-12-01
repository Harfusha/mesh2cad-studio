"""Unit and integration tests for 3D spatial crop box scan cleaning."""
from __future__ import annotations

import numpy as np
import pytest

from conftest import PLY
from scan2cad_recovery.api import create_app
from scan2cad_recovery.scan_cleaning import propose_crop_box

pytestmark = [pytest.mark.unit, pytest.mark.integration]


def test_propose_crop_box_filters_points_correctly():
    # 8 points in cube [-10, 10]
    points = np.array([
        [0.0, 0.0, 0.0],
        [5.0, 5.0, 5.0],
        [-5.0, -5.0, -5.0],
        [15.0, 0.0, 0.0],  # outside
        [0.0, 20.0, 0.0],  # outside
        [0.0, 0.0, -15.0], # outside
    ])

    res = propose_crop_box(points, min_bounds=[-10.0, -10.0, -10.0], max_bounds=[10.0, 10.0, 10.0])

    assert res["status"] == "REVIEW_REQUIRED"
    assert res["total_points"] == 6
    assert res["kept_count"] == 3
    assert res["removed_count"] == 3
    assert res["bounds"]["min"] == [-10.0, -10.0, -10.0]
    assert res["bounds"]["max"] == [10.0, 10.0, 10.0]


def test_propose_crop_box_insufficient_when_all_points_outside():
    points = np.array([
        [20.0, 20.0, 20.0],
        [25.0, 25.0, 25.0],
        [30.0, 30.0, 30.0],
        [35.0, 35.0, 35.0],
    ])

    res = propose_crop_box(points, min_bounds=[-5.0, -5.0, -5.0], max_bounds=[5.0, 5.0, 5.0])
    assert res["status"] == "INSUFFICIENT_DATA"
    assert res["kept_count"] == 0
    assert res["removed_count"] == 4


def test_propose_crop_box_validates_dimension():
    with pytest.raises(ValueError, match="3D coordinates"):
        propose_crop_box(np.zeros((10, 3)), min_bounds=[0, 0], max_bounds=[1, 1])


def test_crop_box_api_endpoint(fixture_client):
    client, _ = fixture_client
    auth = {"Authorization": "Bearer " + "T" * 48}
    proj_resp = client.post("/api/v1/projects", json={"name": "Crop test"}, headers=auth)
    assert proj_resp.status_code == 201
    pid = proj_resp.json()["id"]

    upload_resp = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream", **auth},
    )
    assert upload_resp.status_code == 201
    asset_id = upload_resp.json()["asset_id"]

    calib_resp = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "measured_caliper_reference",
            "user_confirmed": True,
        },
        headers=auth,
    )
    assert calib_resp.status_code == 200, calib_resp.text
    calib_rev = calib_resp.json()["revision"]

    flat_bounds = client.post(
        f"/api/v1/projects/{pid}/scan-cleaning/crop/propose",
        json={"expected_revision": calib_rev, "asset_id": asset_id, "min": [-1, -1, -1], "max": [1, 1, 1]},
        headers=auth,
    )
    assert flat_bounds.status_code == 422

    crop_resp = client.post(
        f"/api/v1/projects/{pid}/scan-cleaning/crop/propose",
        json={
            "expected_revision": calib_rev,
            "asset_id": asset_id,
            "bounds": {
                "min": [-100.0, -100.0, -100.0],
                "max": [100.0, 100.0, 100.0],
            },
        },
        headers=auth,
    )
    assert crop_resp.status_code == 200, crop_resp.text
    body = crop_resp.json()
    assert body["kind"] == "SPATIAL_CROP_BOX"
    assert body["status"] == "REVIEW_REQUIRED"
    assert body["total_points"] > 0
    assert body["kept_count"] > 0
    assert body["status"] == "REVIEW_REQUIRED"
    assert body["total_points"] > 0
    assert body["kept_count"] > 0
