"""Unit and integration tests for Quest optical calibration, depth/background tuning and auto-snap."""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery.quest_calibration import (
    OpticalCalibration,
    EnvironmentFilter,
    compute_rigid_auto_snap,
    compute_tolerance_heatmap,
)

pytestmark = pytest.mark.unit


def test_optical_calibration_serialization_and_defaults() -> None:
    calib = OpticalCalibration()
    assert calib.baseline_mm == pytest.approx(63.5)
    assert len(calib.left_distortion) == 5
    assert not calib.calibrated

    custom = OpticalCalibration(
        left_fx=620.5, left_fy=621.0, baseline_mm=64.2,
        left_distortion=[-0.12, 0.05, 0.001, -0.001, 0.0],
        calibrated=True,
    )
    data = custom.to_dict()
    assert data["calibrated"] is True
    assert data["baseline_mm"] == pytest.approx(64.2)
    assert data["left"]["fx"] == pytest.approx(620.5)

    loaded = OpticalCalibration.from_dict(data)
    assert loaded.calibrated is True
    assert loaded.left_fx == pytest.approx(620.5)
    assert loaded.left_distortion[0] == pytest.approx(-0.12)


def test_optical_calibration_camera_matrix_and_undistort() -> None:
    calib = OpticalCalibration(
        left_fx=500.0, left_fy=500.0, left_cx=320.0, left_cy=240.0,
        left_distortion=[-0.1, 0.01, 0.0, 0.0, 0.0],
    )
    K = calib.get_camera_matrix("left")
    assert K.shape == (3, 3)
    assert K[0, 0] == 500.0
    dist = calib.get_distortion("left")
    assert len(dist) == 5
    assert dist[0] == pytest.approx(-0.1)

    img = np.zeros((480, 640, 3), dtype=np.uint8)
    undistorted = calib.undistort_image(img, "left")
    assert undistorted.shape == (480, 640, 3)


def test_environment_filter_depth_and_table_plane() -> None:
    env = EnvironmentFilter(
        min_depth_m=0.2, max_depth_m=1.0,
        envelope_radius_m=0.3, clip_table_plane=True,
        table_plane_y_m=0.0,
    )
    cam = np.array([0.0, 0.5, 0.0])
    obj = np.array([0.0, 0.05, 0.5])

    points = np.array([
        [0.0, 0.05, 0.5],    # In range, on table, near object -> keep
        [0.0, -0.02, 0.5],   # Below table plane (y < -0.005) -> clip
        [0.0, 0.05, 1.8],    # Far background (depth > 1.0m) -> clip
        [0.0, 0.45, 0.05],   # Too close to camera (depth < 0.2m) -> clip
        [0.8, 0.05, 0.5],    # Outside envelope radius (> 0.3m from obj) -> clip
    ])

    kept = env.filter_points(points, camera_center=cam, object_center=obj)
    assert len(kept) == 1
    assert np.allclose(kept[0], [0.0, 0.05, 0.5])


def test_compute_rigid_auto_snap_identity() -> None:
    # Synthetic cube vertices
    cube = np.array([
        [-10., -10., -10.],
        [10., -10., -10.],
        [10., 10., -10.],
        [-10., 10., -10.],
        [-10., -10., 10.],
        [10., -10., 10.],
        [10., 10., 10.],
        [-10., 10., 10.],
    ])
    result = compute_rigid_auto_snap(cube, cube)
    assert result["status"] == "AUTO_SNAP_CONVERGED"
    assert result["residual_rms_mm"] == pytest.approx(0.0, abs=1e-3)
    assert result["inlier_ratio"] == pytest.approx(1.0)
    T = np.array(result["transform_matrix"]).reshape(4, 4)
    assert np.allclose(T, np.eye(4), atol=1e-3)


def test_compute_rigid_auto_snap_known_transform() -> None:
    ref = np.array([
        [-20., -15., -10.],
        [20., -15., -10.],
        [25., 20., -10.],
        [-18., 18., -10.],
        [-20., -15., 10.],
        [20., -15., 10.],
        [25., 20., 10.],
        [-18., 18., 10.],
    ])
    # 90 degree rotation around Z + translation [15, -25, 5]
    theta = math.radians(90)
    R_true = np.array([
        [math.cos(theta), -math.sin(theta), 0.],
        [math.sin(theta), math.cos(theta), 0.],
        [0., 0., 1.],
    ])
    t_true = np.array([15.0, -25.0, 5.0])
    obs = (ref @ R_true.T) + t_true

    result = compute_rigid_auto_snap(obs, ref)
    assert result["status"] == "AUTO_SNAP_CONVERGED"
    assert result["residual_rms_mm"] < 0.05
    assert result["inlier_ratio"] >= 0.99
    T = np.array(result["transform_matrix"]).reshape(4, 4)
    assert np.allclose(T[:3, :3], R_true, atol=0.05)
    assert np.allclose(T[:3, 3], t_true, atol=0.05)


def test_compute_rigid_auto_snap_insufficient_points() -> None:
    res = compute_rigid_auto_snap([[1., 2., 3.]], [[1., 2., 3.]])
    assert "INSUFFICIENT" in res["status"]


def test_auto_snap_local_refinement_uses_visible_subset_without_flipping_the_part() -> None:
    rng = np.random.default_rng(42)
    model = rng.uniform(-50, 50, (600, 3))
    visible = model[model[:, 0] > 22]
    shift = np.array([1.3, -1.6, .7])
    clutter = rng.uniform(80, 120, (45, 3))
    result = compute_rigid_auto_snap(np.vstack((visible + shift, clutter)), model, local_only=True)
    assert result["status"] == "AUTO_SNAP_CONVERGED"
    assert result["inlier_ratio"] > .7
    pose = np.asarray(result["transform_matrix"]).reshape(4, 4)
    np.testing.assert_allclose(pose[:3, :3], np.eye(3), atol=1e-4)
    np.testing.assert_allclose(pose[:3, 3], shift, atol=.005)


def test_compute_tolerance_heatmap_colors() -> None:
    ref = np.array([[0., 0., 0.]])
    obs = np.array([
        [0.05, 0.0, 0.0],   # dist 0.05 <= 0.20 -> Green
        [0.35, 0.0, 0.0],   # dist 0.35 in (0.20, 0.50] -> Yellow
        [0.90, 0.0, 0.0],   # dist 0.90 > 0.50 -> Red
    ])
    heat = compute_tolerance_heatmap(obs, ref, tolerance_green_mm=0.2, tolerance_yellow_mm=0.5)
    assert heat["deviations_mm"] == [0.05, 0.35, 0.9]
    colors = np.array(heat["colors_rgb"]).reshape(3, 3)

    # First point: Greenish (G > R and G > B)
    assert colors[0, 1] > colors[0, 0] and colors[0, 1] > colors[0, 2]
    # Second point: Yellowish (R high, G high, B low)
    assert colors[1, 0] > 0.8 and colors[1, 1] > 0.7 and colors[1, 2] < 0.2
    # Third point: Reddish (R > G and R > B)
    assert colors[2, 0] > colors[2, 1] and colors[2, 0] > colors[2, 2]


def test_auto_snap_and_calibration_endpoints(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, _ = fixture_client
    token = "Bearer " + "T" * 48
    headers = {"Authorization": token}

    p = client.post("/api/v1/projects", json={"name": "AutoSnap Test"}).json()
    pid = p["id"]

    # Upload source scan
    uploaded = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    ).json()
    aid = uploaded["asset_id"]

    # 1. Optical calibration endpoints
    calib = client.get(f"/api/v1/projects/{pid}/quest/workspace/calibration/optical", headers=headers).json()
    assert calib["schema"] == "scan2cad.quest.optical_calibration.v1"
    assert calib["calibrated"] is False

    updated_calib = client.post(
        f"/api/v1/projects/{pid}/quest/workspace/calibration/optical",
        headers=headers,
        json={"left": {"fx": 640.0, "distortion": [-0.1, 0.02, 0, 0, 0]}},
    ).json()
    assert updated_calib["calibrated"] is True
    assert updated_calib["left"]["fx"] == 640.0

    # 2. Environment filter endpoints
    env = client.get(f"/api/v1/projects/{pid}/quest/workspace/calibration/environment", headers=headers).json()
    assert "min_depth_m" in env

    updated_env = client.post(
        f"/api/v1/projects/{pid}/quest/workspace/calibration/environment",
        headers=headers,
        json={"min_depth_m": 0.25, "max_depth_m": 0.85, "clip_table_plane": True},
    ).json()
    assert updated_env["min_depth_m"] == 0.25
    assert updated_env["max_depth_m"] == 0.85

    # 3. Auto-Snap endpoint
    # Send 8 valid 3D points
    points = [0.0, 0.0, 0.0,  10.0, 0.0, 0.0,  0.0, 10.0, 0.0,  0.0, 0.0, 10.0]
    snap_resp = client.post(
        f"/api/v1/projects/{pid}/quest/workspace/auto-snap",
        headers=headers,
        json={"observed_points_mm": points, "asset_id": aid},
    )
    assert snap_resp.status_code == 200, snap_resp.text
    data = snap_resp.json()
    assert data["schema"] == "scan2cad.quest.auto_snap.v1"
    assert "transform_matrix" in data["auto_snap"]
    assert "tolerance_heatmap" in data
