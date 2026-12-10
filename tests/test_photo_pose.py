from __future__ import annotations

import numpy as np

from scan2cad_recovery.photo_pose import estimate_camera_pose
import pytest
pytestmark = pytest.mark.unit


def _synthetic_correspondences() -> tuple[list[dict[str, list[float]]], int, int]:
    width, height = 1280, 960
    fx, fy, cx, cy = 850.0, 830.0, 640.0, 480.0
    world_points = np.asarray(
        [
            [-80, -60, -20], [-25, -55, 15], [35, -45, -10], [75, -30, 25],
            [-65, 10, 35], [-15, 20, -25], [45, 15, 10], [85, 35, -15],
            [-50, 65, -5], [5, 70, 30], [55, 60, -30], [95, 75, 20],
        ],
        dtype=np.float64,
    )
    camera_points = world_points + np.asarray([0.0, 0.0, 1200.0])
    image_x = (fx * camera_points[:, 0] / camera_points[:, 2] + cx) / width
    image_y = (fy * camera_points[:, 1] / camera_points[:, 2] + cy) / height
    correspondences = [
        {"image_point": [float(u), float(v)], "scan_point_mm": point.tolist()}
        for (u, v), point in zip(np.column_stack((image_x, image_y)), world_points)
    ]
    return correspondences, width, height


def test_camera_pose_recovers_nonplanar_photo_scan_projection_with_review_metrics() -> None:
    correspondences, width, height = _synthetic_correspondences()

    result = estimate_camera_pose(correspondences, image_width=width, image_height=height)

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["correspondence_count"] == len(correspondences)
    assert result["confidence"] >= 0.7
    assert result["reprojection_error_px"]["rms"] < 1e-5
    assert np.allclose(result["camera_center_mm"], [0.0, 0.0, -1200.0], atol=1e-3)


def test_camera_pose_recovers_rotated_camera_without_changing_world_frame() -> None:
    correspondences, width, height = _synthetic_correspondences()
    points = np.asarray([item["scan_point_mm"] for item in correspondences])
    angle_y, angle_x = np.deg2rad([17.0, -11.0])
    rotation_y = np.asarray([
        [np.cos(angle_y), 0.0, np.sin(angle_y)],
        [0.0, 1.0, 0.0],
        [-np.sin(angle_y), 0.0, np.cos(angle_y)],
    ])
    rotation_x = np.asarray([
        [1.0, 0.0, 0.0],
        [0.0, np.cos(angle_x), -np.sin(angle_x)],
        [0.0, np.sin(angle_x), np.cos(angle_x)],
    ])
    rotation = rotation_y @ rotation_x
    center = np.asarray([60.0, -30.0, -1100.0])
    camera_points = (rotation @ (points - center).T).T
    fx, fy, cx, cy = 850.0, 830.0, 640.0, 480.0
    for item, camera_point in zip(correspondences, camera_points):
        item["image_point"] = [
            float((fx * camera_point[0] / camera_point[2] + cx) / width),
            float((fy * camera_point[1] / camera_point[2] + cy) / height),
        ]

    result = estimate_camera_pose(correspondences, image_width=width, image_height=height)

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["reprojection_error_px"]["rms"] < 1e-5
    assert np.allclose(result["camera_center_mm"], center, atol=1e-3)
    assert np.allclose(result["rotation_world_to_camera"], rotation, atol=1e-6)


def test_camera_pose_requires_more_than_six_exact_fit_points_for_high_confidence() -> None:
    correspondences, width, height = _synthetic_correspondences()

    result = estimate_camera_pose(correspondences[:6], image_width=width, image_height=height)

    assert result["status"] == "LOW_CONFIDENCE"
    assert result["confidence"] < 0.7
    assert any("více nezávislých bodů" in reason for reason in result["review_reasons"])
    assert "MORE_CORRESPONDENCES" in result["review_reason_codes"]
    assert len(result["review_reason_codes"]) == len(result["review_reasons"])


def test_camera_pose_bounds_correspondence_work_before_fitting() -> None:
    correspondences = [
        {"image_point": [0.5, 0.5], "scan_point_mm": [0.0, 0.0, 0.0]}
        for _ in range(257)
    ]

    result = estimate_camera_pose(correspondences, image_width=1280, image_height=960)

    assert result["status"] == "TOO_MANY_CORRESPONDENCES"
    assert result["projection_matrix"] is None


def test_camera_pose_refuses_planar_ties_as_ambiguous() -> None:
    correspondences, width, height = _synthetic_correspondences()
    for item in correspondences:
        item["scan_point_mm"][2] = 0.0

    result = estimate_camera_pose(correspondences, image_width=width, image_height=height)

    assert result["status"] == "NEEDS_NONPLANAR_POINTS"
    assert result["projection_matrix"] is None


def test_camera_pose_marks_correspondence_outliers_for_review() -> None:
    correspondences, width, height = _synthetic_correspondences()
    correspondences[-1]["image_point"][0] += 0.08

    result = estimate_camera_pose(correspondences, image_width=width, image_height=height)

    assert result["status"] == "LOW_CONFIDENCE"
    assert len(result["residual_outlier_indices"]) >= 1
    assert result["reprojection_error_px"]["max"] > 10.0
