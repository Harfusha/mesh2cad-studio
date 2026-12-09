"""Deterministic stereo geometry and fiducial tests; independent of Quest hardware."""
from __future__ import annotations

from io import BytesIO
from typing import Any, NoReturn

import numpy as np
import numpy.typing as npt
import pytest
from PIL import Image

from scan2cad_recovery.quest_marker_tracking import (
    parse_marker_settings, track_stereo_marker,
)
from scan2cad_recovery.quest_stereo_preview import (
    provisional_stereo_points, _camera_projection, _epipolar_consistency,
)
from scan2cad_recovery.quest_capture import CaptureError
from scan2cad_recovery.quest_capture_region import CaptureRegion

pytestmark = pytest.mark.unit


def _matrix(x: float = 0., y: float = 0., z: float = 0.) -> list[list[float]]:
    return [[1, 0, 0, x], [0, 1, 0, y], [0, 0, 1, z], [0, 0, 0, 1]]


def _camera(
    eye: str,
    x: float,
    *,
    z: float = 0.,
    width: int = 640,
    height: int = 480,
    focal: float = 500.,
    object_z: float = .6,
) -> dict[str, Any]:
    return {
        "file": f"frames/test_{eye}.jpg",
        "eye": eye, "timestamp_us": 1_800_000_000_000_000,
        "camera_to_stage": _matrix(x, z=z),
        "object_to_stage": _matrix(z=object_z),
        "intrinsics": {
            "fx": focal, "fy": focal, "cx": width/2, "cy": height/2,
            "width": width, "height": height,
        },
    }


def _jpeg(img: npt.NDArray[Any]) -> bytes:
    memory = BytesIO()
    Image.fromarray(img).save(memory, format="JPEG", quality=95)
    return memory.getvalue()


def test_sparse_stereo_recovers_synthetic_planar_feature_geometry() -> None:
    pytest.importorskip("cv2")
    rng = np.random.default_rng(123)
    left = rng.integers(0, 256, (480, 640), dtype=np.uint8)
    # Left and right cameras 60 mm apart; focal=500, scene depth=600 mm.
    disparity = 50
    right = np.zeros_like(left)
    right[:, :-disparity] = left[:, disparity:]
    a = _camera("left", -.03)
    b = _camera("right", .03)
    result = provisional_stereo_points(a, b, _jpeg(left), _jpeg(right))
    assert result["status"] == "EXPERIMENTAL_STEREO_POINTS", result
    assert result["point_count"] >= 80
    assert result["epipolar_inlier_count"] >= 80
    assert result["certified"] is False
    assert result["geometry_changed"] is False
    points = np.asarray(result["xyz_mm"]).reshape(-1, 3)
    # Object coordinate origin is the 600mm-away textured plane.
    assert abs(float(np.median(points[:, 2]))) < 10
    assert max(np.max(abs(points), axis=0)) < 400


def test_sparse_region_restores_keypoint_offsets_and_rejects_points_behind_box() -> None:
    pytest.importorskip("cv2")
    rng = np.random.default_rng(42)
    left = rng.integers(0, 256, (480, 640), dtype=np.uint8)
    right = np.zeros_like(left)
    right[:, :-50] = left[:, 50:]
    parameters = _camera("left", -.03), _camera("right", .03), _jpeg(left), _jpeg(right)
    box = {"mode": "box", "box_to_stage": _matrix(x=.08, z=.6), "half_size_m": [.09, .07, .04]}
    observed = provisional_stereo_points(*parameters, region=CaptureRegion.parse(box))
    assert observed["point_count"] >= 12
    points = np.reshape(observed["xyz_mm"], (-1, 3))
    assert np.all(np.abs(points[:, 0] - 80) <= 90)
    assert np.all(np.abs(points[:, 1]) <= 70)
    assert abs(float(np.median(points[:, 2]))) < 2
    # One pixel of disparity at 600 mm is about 12 mm of depth.
    assert np.quantile(np.abs(points[:, 2]), .95) < 16
    far = {**box, "box_to_stage": _matrix(x=.08, z=.85)}
    assert provisional_stereo_points(*parameters, region=CaptureRegion.parse(far))["point_count"] == 0


def test_markerless_tracker_follows_a_rotating_texture_in_synthetic_stereo_images() -> None:
    cv2 = pytest.importorskip("cv2")
    from scan2cad_recovery.quest_object_tracking import QuestObjectTracker

    left = np.random.default_rng(42).integers(0, 256, (480, 640), dtype=np.uint8)
    left = cv2.GaussianBlur(left, (5, 5), 1.1)
    cameras = _camera("left", -.03), _camera("right", .03)

    def observe(image: npt.NDArray[np.uint8]) -> tuple[Any, Any]:
        right = np.zeros_like(image)
        right[:, :-50] = image[:, 50:]
        observation = provisional_stereo_points(*cameras, _jpeg(image), _jpeg(right), stage_features=True)
        assert observation["status"] == "STEREO_FEATURES_AVAILABLE", observation
        return observation["stage_points"], observation["descriptors"]

    initial = np.asarray(_matrix(z=.6))
    stage, descriptors = observe(left)
    tracker = QuestObjectTracker(stage - initial[:3, 3])
    assert tracker.observe(stage, descriptors, initial) == pytest.approx(initial)

    image_rotation = cv2.getRotationMatrix2D((345, 240), 14, 1)
    turned = cv2.warpAffine(left, image_rotation, (640, 480))
    recovered = tracker.observe(*observe(turned), initial)
    assert recovered is not None
    expected = np.deg2rad(14)
    assert recovered[1, 0] == pytest.approx(np.sin(expected), abs=.035)
    assert recovered[0, 0] == pytest.approx(np.cos(expected), abs=.035)
    assert recovered[:3, 3] == pytest.approx(initial[:3, 3], abs=.009)


def test_sparse_stereo_rejects_unsynchronized_or_degenerate_pairs() -> None:
    frame1, frame2 = _camera("left", -.03), _camera("right", .03)
    blank = _jpeg(np.full((480, 640), 255, dtype=np.uint8))
    frame2["timestamp_us"] += 100_000
    response = provisional_stereo_points(frame1, frame2, blank, blank)
    if response.get("reason") != "OPENCV_NOT_INSTALLED":
        assert response["reason"] == "STEREO_NOT_SYNCHRONIZED"
    frame2["timestamp_us"] = frame1["timestamp_us"]
    frame2["camera_to_stage"] = _matrix(-.03)
    response = provisional_stereo_points(frame1, frame2, blank, blank)
    if response.get("reason") != "OPENCV_NOT_INSTALLED":
        assert response["reason"] == "STEREO_BASELINE_OUT_OF_RANGE"


def test_marker_settings_fail_closed_on_unrigid_or_invalid_offsets() -> None:
    settings = {"id": 0, "size_mm": 60., "object_to_marker": _matrix()}
    parsed = parse_marker_settings(settings)
    assert parsed is not None
    assert parsed["id"] == 0
    for key, value in (("id", -1), ("size_mm", 0), ("size_mm", float("nan"))):
        with pytest.raises(CaptureError):
            parse_marker_settings({**settings, key: value})
    twisted = _matrix()
    twisted[0][0] = 0.5
    with pytest.raises(CaptureError):
        parse_marker_settings({**settings, "object_to_marker": twisted})


def _draw_apriltag(
    eye_x: float, *, yaw_deg: float = 0., stage_marker_x: float = 0.
) -> bytes:
    import cv2
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    bitmap = cv2.aruco.generateImageMarker(dictionary, 0, 320)
    size, depth, focal = .08, .6, 1000.
    K = np.array([[focal, 0, 640], [0, focal, 480], [0, 0, 1]], float)
    real_corners = np.array([
        [-size/2, size/2, 0], [size/2, size/2, 0],
        [size/2, -size/2, 0], [-size/2, -size/2, 0]], float)
    # Build image corners from a REAL rotated marker in Unity stage space.
    # Tag frame convention is the same mapping used by the production solver.
    a = np.deg2rad(yaw_deg)
    stage_rotation = np.array([
        [np.cos(a), 0, np.sin(a)],
        [0, 1, 0],
        [-np.sin(a), 0, np.cos(a)],
    ], dtype=float)
    cv_to_unity = np.diag([1., -1., 1.])
    marker_handedness = np.diag([1., 1., -1.])
    physical_rotation, _ = cv2.Rodrigues(
        cv_to_unity @ stage_rotation @ marker_handedness)
    projected, _ = cv2.projectPoints(
        real_corners, physical_rotation,
        np.array([stage_marker_x - eye_x, 0, depth]),
        K, np.zeros(5))
    uv = projected.reshape(4, 2).astype(np.float32)
    src = np.array([[0, 0], [319, 0], [319, 319], [0, 319]], np.float32)
    image = cv2.warpPerspective(
        bitmap, cv2.getPerspectiveTransform(src, uv),
        (1280, 960), borderValue=255)
    return _jpeg(image)


def test_marker_tracker_resolves_a_moving_part_relative_to_stereo_cameras() -> None:
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV aruco module not installed")
    settings = parse_marker_settings(
        {"id": 0, "size_mm": 80., "object_to_marker": _matrix()})
    assert settings is not None
    frames = [
        _camera("left", -.03, width=1280, height=960, focal=1000., object_z=.6),
        _camera("right", .03, width=1280, height=960, focal=1000., object_z=.6),
    ]
    # Deliberately wrong incoming object poses; tracker must replace them.
    for frame in frames:
        frame["object_to_stage"] = _matrix(z=0.)
    images = {frame["file"]: _draw_apriltag(
        -.03 if frame["eye"] == "left" else .03) for frame in frames}
    updated, status = track_stereo_marker(frames, images, settings)
    assert status["status"] == "STEREO_MARKER_TRACKED_REVIEW", status
    assert status["geometry_verified"] is False
    assert status["translation_disagreement_mm"] < 12
    assert np.allclose(
        updated[0]["object_to_stage"],
        updated[1]["object_to_stage"], atol=1e-8)
    assert abs(updated[0]["object_to_stage"][2][3] - .6) < .02


def test_marker_tracking_rejects_marker_missing_in_second_camera() -> None:
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV aruco module not installed")
    settings = parse_marker_settings(
        {"id": 0, "size_mm": 80., "object_to_marker": _matrix()})
    assert settings is not None
    frames = [
        _camera("left", -.03, width=1280, height=960, focal=1000.),
        _camera("right", .03, width=1280, height=960, focal=1000.),
    ]
    images = {
        frames[0]["file"]: _draw_apriltag(-.03),
        frames[1]["file"]: _jpeg(np.full((960, 1280), 255, dtype=np.uint8))
    }
    result, status = track_stereo_marker(frames, images, settings)
    assert status["status"] == "TRACKING_LOST"
    assert result is frames


@pytest.mark.parametrize("yaw_deg", (15., 30., 45., 60.))
def test_stereo_tracker_recovers_rotated_marker_pose(yaw_deg: float) -> None:
    """Rotating the physical object must rotate its recovered local frame."""
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV contrib ArUco unavailable")
    settings = parse_marker_settings(
        {"id": 0, "size_mm": 80., "object_to_marker": _matrix()})
    assert settings is not None
    frames = [
        _camera("left", -.03, width=1280, height=960, focal=1000.),
        _camera("right", .03, width=1280, height=960, focal=1000.),
    ]
    images = {
        frame["file"]: _draw_apriltag(
            -.03 if frame["eye"] == "left" else .03, yaw_deg=yaw_deg
        ) for frame in frames
    }
    observed, status = track_stereo_marker(frames, images, settings)
    assert status["status"] == "STEREO_MARKER_TRACKED_REVIEW", status
    pose = np.asarray(observed[0]["object_to_stage"], dtype=float)
    theta = np.deg2rad(yaw_deg)
    expected = np.array([
        [np.cos(theta), 0, np.sin(theta)],
        [0, 1, 0],
        [-np.sin(theta), 0, np.cos(theta)],
    ])
    error_r = pose[:3, :3].T @ expected
    error_deg = np.degrees(np.arccos(np.clip((np.trace(error_r) - 1) / 2, -1, 1)))
    assert error_deg < 5, (yaw_deg, error_deg, status)
    assert abs(pose[2, 3] - .6) < .01
    assert np.linalg.det(pose[:3, :3]) == pytest.approx(1, abs=1e-3)
    assert status["geometry_verified"] is False


def test_stereo_tracker_rejects_inconsistent_rotating_object_pose() -> None:
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV contrib ArUco unavailable")
    settings = parse_marker_settings(
        {"id": 0, "size_mm": 80., "object_to_marker": _matrix()})
    assert settings is not None
    frames = [
        _camera("left", -.03, width=1280, height=960, focal=1000.),
        _camera("right", .03, width=1280, height=960, focal=1000.),
    ]
    # Physically inconsistent position between the eyes (e.g. a moved tag).
    images = {
        frames[0]["file"]: _draw_apriltag(-.03, yaw_deg=30.),
        frames[1]["file"]: _draw_apriltag(
            .03, yaw_deg=30., stage_marker_x=.06),
    }
    observed, status = track_stereo_marker(frames, images, settings)
    assert observed is frames
    assert status["status"] == "TRACKING_LOST", status
    assert status["reason"] == "STEREO_MARKER_POSES_DISAGREE"
    assert status["translation_disagreement_mm"] > 40


def test_rotating_textured_target_end_to_end_marker_and_stereo_reconstruction() -> None:
    """Synthetic Quest pair exercises both tracking and camera projection.

    An 80mm AprilTag occupies the centre of a 240mm textured plane, physically
    rotated 30 degrees. No external calibrated object is needed for this unit
    test. A successful test is NOT real-headset metrology certification.
    """
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV contrib ArUco unavailable")
    size = 720
    rng = np.random.default_rng(120)
    target = rng.integers(0, 256, (size, size), dtype=np.uint8)
    tag = cv2.aruco.generateImageMarker(
        cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11),
        0, 240,
    )
    # Physical board 240mm across; tag 240/720 * 240mm = exactly 80mm.
    offset = (size - 240) // 2
    target[offset - 10:offset + 250, offset - 10:offset + 250] = 255
    target[offset:offset + 240, offset:offset + 240] = tag
    yaw = np.deg2rad(30.)
    rotation = np.array([
        [np.cos(yaw), 0., np.sin(yaw)],
        [0., 1., 0.],
        [-np.sin(yaw), 0., np.cos(yaw)],
    ])
    board_corners = np.asarray([
        [-.12, .12, 0], [.12, .12, 0],
        [.12, -.12, 0], [-.12, -.12, 0],
    ], dtype=float)
    source_corners = np.asarray([
        [0, 0], [size - 1, 0],
        [size - 1, size - 1], [0, size - 1]
    ], dtype=np.float32)
    settings = parse_marker_settings(
        {"id": 0, "size_mm": 80., "object_to_marker": _matrix()}
    )
    assert settings is not None
    frames, images = [], {}
    for eye, eye_x in (("left", -.03), ("right", .03)):
        frame = _camera(
            eye, eye_x, width=1280, height=960, focal=1000., object_z=.0
        )
        # Incoming pose deliberately wrong; stereo tag detector must correct.
        frames.append(frame)
        world_corners = board_corners @ rotation.T + [0., 0., .6]
        camera_xyz = world_corners - [eye_x, 0., 0.]
        target_pixels = np.column_stack((
            1000. * camera_xyz[:, 0] / camera_xyz[:, 2] + 640.,
            -1000. * camera_xyz[:, 1] / camera_xyz[:, 2] + 480.,
        )).astype(np.float32)
        rendered = cv2.warpPerspective(
            target, cv2.getPerspectiveTransform(source_corners, target_pixels),
            (1280, 960), borderValue=255,
        )
        images[frame["file"]] = _jpeg(rendered)

    tracked, status = track_stereo_marker(frames, images, settings)
    assert status["status"] == "STEREO_MARKER_TRACKED_REVIEW", status
    assert status["geometry_verified"] is False
    observed_pose = np.asarray(tracked[0]["object_to_stage"])
    assert np.linalg.norm(observed_pose[:3, 3] - [0., 0., .6]) < .02

    preview = provisional_stereo_points(
        tracked[0], tracked[1],
        images[tracked[0]["file"]], images[tracked[1]["file"]],
    )
    assert preview["status"] == "EXPERIMENTAL_STEREO_POINTS", preview
    assert preview["point_count"] >= 60
    assert preview["certified"] is False
    assert preview["geometry_changed"] is False
    local_points = np.asarray(preview["xyz_mm"]).reshape(-1, 3)
    assert np.median(np.abs(local_points[:, 2])) < 25.
    assert np.max(np.abs(local_points)) < 400


def test_epipolar_rejects_wrong_vertical_correspondence_before_triangulation() -> None:
    """Badly offset stereo images cannot produce a plausible surface cloud."""
    pytest.importorskip("cv2")
    rng = np.random.default_rng(123)
    left = rng.integers(0, 256, (480, 640), dtype=np.uint8)
    right = np.zeros_like(left)
    # Correct 50px horizontal disparity but an impossible +25px vertical
    # offset for a parallel, horizontally spaced stereo camera pair.
    right[25:, :-50] = left[:-25, 50:]
    frame1, frame2 = _camera("left", -.03), _camera("right", .03)
    result = provisional_stereo_points(
        frame1, frame2, _jpeg(left), _jpeg(right)
    )
    assert result["status"] == "PREVIEW_UNAVAILABLE", result
    assert result["reason"] == "STEREO_EPIPOLAR_INCONSISTENT", result
    assert result["xyz_mm"] == []
    assert result["geometry_changed"] is False


def test_known_camera_epipolar_geometry_handles_toed_in_stereo_rig() -> None:
    """Pure NumPy regression: real rig orientation + unequal lens intrinsics."""
    left, right = _camera("left", -.03), _camera("right", .03)
    angle = np.deg2rad(8.)
    right["camera_to_stage"] = [
        [np.cos(angle), 0., np.sin(angle), .03],
        [0., 1., 0., 0.],
        [-np.sin(angle), 0., np.cos(angle), 0.],
        [0., 0., 0., 1.],
    ]
    right["intrinsics"].update({
        "fx": 530., "fy": 515., "cx": 300., "cy": 250.,
    })
    object_to_stage = np.asarray(left["object_to_stage"], dtype=float)
    P1 = _camera_projection(left, object_to_stage, 1., 1.)
    P2 = _camera_projection(right, object_to_stage, 1., 1.)
    xyz = np.asarray([
        [-.09, -.06, 0.], [.08, -.04, .02],
        [.02, .08, -.01], [.07, .04, .06],
        [-.02, -.08, .03], [.06, -.02, .01],
        [-.08, .04, .02], [.04, .07, .03],
        [.01, -.01, 0.], [-.06, .01, -.03],
        [.06, .03, -.04], [-.03, .04, .01],
    ])
    hom = np.column_stack((xyz, np.ones(len(xyz))))
    left_h, right_h = hom @ P1.T, hom @ P2.T
    u1 = left_h[:, :2] / left_h[:, 2:3]
    u2 = right_h[:, :2] / right_h[:, 2:3]
    assert _epipolar_consistency(
        left, right, P1, P2, u1, u2, 1., 1.,
    ).all()
    # Wrong camera vertical image orientation, skew or stale metadata is not
    # a plausible known-rig correspondence.
    inverted = u2.copy()
    inverted[:, 1] += 25.
    assert not _epipolar_consistency(
        left, right, P1, P2, u1, inverted, 1., 1.,
    ).any()


def test_opencv_native_exception_fails_closed_in_stereo_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cv2 = pytest.importorskip("cv2")
    original = cv2.ORB_create
    def raise_native_error(*args: Any, **kwargs: Any) -> NoReturn:
        raise cv2.error("TEST_NATIVE_OPENCV_ERROR")
    monkeypatch.setattr(cv2, "ORB_create", raise_native_error)
    try:
        left, right = _camera("left", -.03), _camera("right", .03)
        rng = np.random.default_rng(2)
        image = _jpeg(rng.integers(0, 256, (480, 640), dtype=np.uint8))
        result = provisional_stereo_points(left, right, image, image)
        assert result["status"] == "PREVIEW_UNAVAILABLE"
        assert result["reason"] == "STEREO_NUMERIC_OR_IMAGE_FAILURE"
        assert result["xyz_mm"] == []
        assert result["geometry_changed"] is False
    finally:
        monkeypatch.setattr(cv2, "ORB_create", original)


def test_opencv_native_exception_fails_closed_in_tag_detection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV contrib ArUco unavailable")
    original = cv2.solvePnP
    def raise_native_error(*args: Any, **kwargs: Any) -> NoReturn:
        raise cv2.error("TEST_NATIVE_OPENCV_ERROR")
    monkeypatch.setattr(cv2, "solvePnP", raise_native_error)
    try:
        frames = [
            _camera("left", -.03, width=1280, height=960, focal=1000.),
            _camera("right", .03, width=1280, height=960, focal=1000.),
        ]
        blobs = {frames[0]["file"]: _draw_apriltag(-.03),
                 frames[1]["file"]: _draw_apriltag(.03)}
        settings = parse_marker_settings({
            "id": 0, "size_mm": 80., "object_to_marker": _matrix(),
        })
        assert settings is not None
        unchanged, tracking = track_stereo_marker(frames, blobs, settings)
        assert unchanged is frames
        assert tracking["status"] == "TRACKING_LOST"
        assert tracking["reason"] == "MARKER_NOT_VISIBLE_IN_BOTH_CAMERAS"
    finally:
        monkeypatch.setattr(cv2, "solvePnP", original)


def test_multi_marker_tracking_selects_visible_tag() -> None:
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2, "aruco"):
        pytest.skip("OpenCV contrib ArUco unavailable")
    multi_cfg = {
        "markers": [
            {"id": 99, "size_mm": 80.0, "object_to_marker": _matrix()},
            {"id": 0, "size_mm": 80.0, "object_to_marker": _matrix()},
        ]
    }
    parsed = parse_marker_settings(multi_cfg)
    assert parsed is not None
    assert "markers" in parsed
    assert len(parsed["markers"]) == 2

    # Draw tag 0 in both cameras
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    tag_img = cv2.aruco.generateImageMarker(dictionary, 0, 200)
    frames = [
        _camera("left", -.03, width=1280, height=960, focal=1000., object_z=0.0),
        _camera("right", .03, width=1280, height=960, focal=1000., object_z=0.0),
    ]
    # Place tag centered at z=0.6m
    source_corners = np.asarray([[0, 0], [199, 0], [199, 199], [0, 199]], dtype=np.float32)
    board_corners = np.asarray([[-.04, .04, 0], [.04, .04, 0], [.04, -.04, 0], [-.04, -.04, 0]], dtype=float)
    images = {}
    for frame in frames:
        eye_x = frame["camera_to_stage"][0][3]
        camera_xyz = board_corners + [0., 0., .6] - [eye_x, 0., 0.]
        target_pixels = np.column_stack((
            1000. * camera_xyz[:, 0] / camera_xyz[:, 2] + 640.,
            -1000. * camera_xyz[:, 1] / camera_xyz[:, 2] + 480.,
        )).astype(np.float32)
        rendered = cv2.warpPerspective(
            tag_img, cv2.getPerspectiveTransform(source_corners, target_pixels),
            (1280, 960), borderValue=255,
        )
        images[frame["file"]] = _jpeg(rendered)

    tracked, tracking = track_stereo_marker(frames, images, parsed)
    assert tracking["status"] == "STEREO_MARKER_TRACKED_REVIEW"
    assert tracking["marker_id"] == 0


