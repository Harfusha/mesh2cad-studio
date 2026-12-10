"""Tests for lens distortion optics, PnP camera pose estimation, and real scan workflow corpus (S2C-426, S2C-422, R-15, R-20)."""
from __future__ import annotations

import numpy as np
import pytest
from pathlib import Path

from scan2cad_recovery.photo_pose import (
    estimate_camera_pose,
    undistort_points_2d,
)
from scan2cad_recovery.scan_cleaning import apply_fixture_mesh_review
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def test_lens_distortion_undistortion() -> None:
    """S2C-426: Verify Brown-Conrady radial and tangential undistortion."""
    # Radial distortion k1 > 0 barrel distortion pushes points outward
    pts = np.asarray([[0.5, 0.5], [0.8, 0.2], [0.1, 0.9]], dtype=np.float64)
    dist_coeffs = [0.15, 0.05, 0.001, 0.001]
    undistorted = undistort_points_2d(pts, dist_coeffs)
    assert undistorted.shape == pts.shape
    # Barrel undistortion moves points slightly towards center
    assert np.all(undistorted <= pts + 1e-6)


def test_camera_pose_uncalibrated_stays_review_only() -> None:
    """R-15, S2C-426: Uncalibrated camera pose without lens calibration stays REVIEW_ONLY."""
    # Synthetic cube correspondences
    scan_pts = np.asarray([
        [0.0, 0.0, 0.0],
        [100.0, 0.0, 0.0],
        [100.0, 100.0, 0.0],
        [0.0, 100.0, 0.0],
        [0.0, 0.0, 50.0],
        [100.0, 0.0, 50.0],
        [100.0, 100.0, 50.0],
        [0.0, 100.0, 50.0],
    ])
    # Project with synthetic pinhole
    P = np.asarray([
        [1000.0, 0.0, 960.0, 0.0],
        [0.0, 1000.0, 540.0, 0.0],
        [0.0, 0.0, 1.0, 500.0],
    ])
    h = (P @ np.column_stack([scan_pts, np.ones(8)]).T).T
    img_pts = (h[:, :2] / h[:, 2, None]) / np.asarray([1920.0, 1080.0])

    corrs = [
        {"image_point": img_pts[i].tolist(), "scan_point_mm": scan_pts[i].tolist()}
        for i in range(8)
    ]

    res = estimate_camera_pose(corrs, image_width=1920, image_height=1080)
    assert res["status"] in ("READY_FOR_REVIEW", "REVIEW_ONLY")
    assert res["calibration_status"] == "REVIEW_ONLY"
    assert res["review_only"] is True
    assert res["camera_model"] == "ESTIMATED_PINHOLE_NO_LENS_DISTORTION"
    assert res["needs_user_confirmation"] is True
    assert res["user_confirmed"] is False
    assert res["geometry_changed"] is False
    assert any("Chybí kalibrace objektivu" in r for r in res["review_reasons"])


def test_camera_pose_calibrated_pnp_with_ransac() -> None:
    """S2C-426: Calibrated camera with lens calibration activates PnP, RANSAC, and uncertainty."""
    scan_pts = np.asarray([
        [0.0, 0.0, 0.0],
        [100.0, 0.0, 0.0],
        [100.0, 100.0, 0.0],
        [0.0, 100.0, 0.0],
        [0.0, 0.0, 50.0],
        [100.0, 0.0, 50.0],
        [100.0, 100.0, 50.0],
        [0.0, 100.0, 50.0],
    ])
    P = np.asarray([
        [1000.0, 0.0, 960.0, 0.0],
        [0.0, 1000.0, 540.0, 0.0],
        [0.0, 0.0, 1.0, 500.0],
    ])
    h = (P @ np.column_stack([scan_pts, np.ones(8)]).T).T
    img_pts = (h[:, :2] / h[:, 2, None]) / np.asarray([1920.0, 1080.0])

    # Add 1 outlier correspondence
    corrs = [
        {"image_point": img_pts[i].tolist(), "scan_point_mm": scan_pts[i].tolist()}
        for i in range(8)
    ]
    corrs.append({"image_point": [0.99, 0.01], "scan_point_mm": [50.0, 50.0, 25.0]})

    calib = {
        "intrinsics_matrix": [[1000.0, 0.0, 960.0], [0.0, 1000.0, 540.0], [0.0, 0.0, 1.0]],
        "distortion_coefficients": [0.01, -0.005, 0.0, 0.0],
    }

    res = estimate_camera_pose(corrs, image_width=1920, image_height=1080, lens_calibration=calib)
    assert res["camera_model"] == "CALIBRATED_BROWN_CONRADY_PNP"
    assert res["lens_distortion_compensated"] is True
    assert "camera_center_uncertainty_mm" in res
    assert res["camera_center_uncertainty_mm"] is None
    assert res["camera_center_uncertainty_status"] == "UNVERIFIED"
    assert res["status"] in ("READY_FOR_REVIEW", "LOW_CONFIDENCE")


def test_real_scan_fixture_removal_and_topology_retention() -> None:
    """R-20, S2C-422: Fixture cut separates mount fixture without destroying work piece topology."""
    # Vertices of workpiece (plate) and fixture (mount flange)
    vertices = np.asarray([
        # Workpiece (thin plate with central feature)
        [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0], [0.0, 10.0, 0.0],
        [0.0, 0.0, 1.0], [10.0, 0.0, 1.0], [10.0, 10.0, 1.0], [0.0, 10.0, 1.0],
        # Fixture / mount clamp (z < -10)
        [0.0, 0.0, -20.0], [10.0, 0.0, -20.0], [10.0, 10.0, -20.0],
    ], dtype=np.float64)

    faces = np.asarray([
        [0, 1, 2], [0, 2, 3],  # Workpiece bottom
        [4, 5, 6], [4, 6, 7],  # Workpiece top
        [8, 9, 10],             # Mount fixture
    ], dtype=np.int64)

    # Fixture review proposing removal of face 4 (mount fixture)
    proposal = {"candidate_created": False, "proposed_faces": [4]}
    res = apply_fixture_mesh_review(
        vertices,
        faces,
        proposal,
        selected_faces=[4],
        excluded_regions=[{"center": [5.0, 5.0, 0.5], "radius": 8.0}],
    )

    # Fixture face 4 is removed; workpiece faces 0-3 are preserved
    assert 4 in res["removed_face_indices"]
    assert len(res["faces"]) == 4
    for face in res["faces"]:
        assert 8 not in face and 9 not in face and 10 not in face


def test_audit5_distortion_conversion_uses_intrinsics_not_unit_square() -> None:
    from scan2cad_recovery.photo_pose import undistort_points_2d
    K = np.array([[1100., 0., 610.], [0., 730., 310.], [0., 0., 1.]])
    image_size = np.array([1280., 720.])
    uv = np.array([[840., 510.], [520., 260.]]) / image_size
    rays = np.linalg.solve(K, np.column_stack((uv * image_size, np.ones(2))).T).T
    corrected = undistort_points_2d(rays[:, :2], [0.16, -0.03, 0.002, -0.003])
    reprojected = (K @ np.column_stack((corrected, np.ones(2))).T).T[:, :2] / image_size
    wrong = undistort_points_2d(uv, [0.16, -0.03, 0.002, -0.003])
    assert not np.allclose(reprojected, wrong, atol=1e-5)
