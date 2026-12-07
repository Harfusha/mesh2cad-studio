"""Fail-closed stereo fiducial tracking for rotating Quest scan targets.

Marker pose is observed using two RGB cameras, not inferred from headset motion.
A calibrated rigid object_to_marker offset is needed to align a scanned part.
The result remains REVIEW_ONLY pending real-world camera calibration.
"""

from __future__ import annotations

from io import BytesIO
import math
from typing import Any

import numpy as np
from PIL import Image

from .quest_capture import CaptureError, _matrix
from .quest_capture_region import CaptureRegion
from .quest_stereo_preview import _camera_projection


def _validate_single_marker(value: dict[str, Any]) -> dict[str, Any]:
    if set(value) != {"id", "size_mm", "object_to_marker"}:
        raise CaptureError("INVALID_MARKER_SETTINGS")
    marker_id = value["id"]
    size_mm = value["size_mm"]
    if type(marker_id) is not int or not 0 <= marker_id <= 586:
        raise CaptureError("INVALID_APRILTAG_ID")
    if (
        type(size_mm) not in (float, int)
        or not math.isfinite(size_mm)
        or not 15 <= size_mm <= 200
    ):
        raise CaptureError("INVALID_APRILTAG_SIZE_MM")
    offset = _matrix(value["object_to_marker"], "OBJECT_MARKER_OFFSET")
    if max(abs(offset[:3, 3])) > 2:
        raise CaptureError("INVALID_OBJECT_MARKER_OFFSET")
    return {
        "id": marker_id,
        "size_mm": float(size_mm),
        "object_to_marker": offset.tolist(),
    }


def parse_marker_settings(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise CaptureError("INVALID_MARKER_SETTINGS")
    if "markers" in value:
        markers = value.get("markers")
        if not isinstance(markers, list) or len(markers) == 0 or len(markers) > 16:
            raise CaptureError("INVALID_MARKER_SETTINGS")
        parsed_markers = [_validate_single_marker(m) for m in markers]
        return {"markers": parsed_markers}
    return _validate_single_marker(value)


def _find_marker(
    frame: dict[str, Any],
    jpeg: bytes,
    settings: dict[str, Any],
    region: CaptureRegion | None = None,
) -> tuple[np.ndarray, float] | None:
    """Tag origin and axes in the left-handed Unity stage frame (metres)."""
    import cv2

    with Image.open(BytesIO(jpeg)) as im:
        image = np.asarray(im.convert("L"))
    h, w = image.shape
    if (w, h) != (frame["intrinsics"]["width"], frame["intrinsics"]["height"]):
        return None
    # Preserve enough pixels for the tag corners, but avoid an unbounded CV job.
    scale = min(1.0, 960 / max(w, h))
    if scale < 1:
        image = cv2.resize(
            image,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_AREA,
        )
    offset = np.zeros(2)
    roi = None
    if region is not None:
        height, width = image.shape
        roi = region.project(cv2, _camera_projection(frame, np.eye(4), scale, scale), width, height)
        if roi is None:
            return None
        x0, y0, x1, y1 = roi.bounds
        x0, y0 = max(0, x0 - 8), max(0, y0 - 8)
        image = image[y0:y1 + 8, x0:x1 + 8]
        offset = np.array([x0, y0])
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    params = cv2.aruco.DetectorParameters()
    detector = cv2.aruco.ArucoDetector(dictionary, params)
    corners, ids, _ = detector.detectMarkers(image)
    if ids is None:
        return None
    matches = [
        i
        for i, observed in enumerate(ids.reshape(-1))
        if int(observed) == settings["id"]
    ]
    if len(matches) != 1:
        return None
    pixels = np.asarray(corners[matches[0]], dtype=np.float64).reshape(4, 2) + offset
    if roi is not None and cv2.pointPolygonTest(roi.polygon, tuple(pixels.mean(axis=0)), False) < 0:
        return None
    edges = np.linalg.norm(pixels - np.roll(pixels, -1, axis=0), axis=1)
    if np.min(edges) < 18:
        return None
    size = settings["size_mm"] / 1000
    half = size / 2
    # OpenCV planar marker model: x right, y up, z out of the marker.
    world_marker = np.array(
        [[-half, half, 0], [half, half, 0], [half, -half, 0], [-half, -half, 0]],
        np.float64,
    )
    k = frame["intrinsics"]
    camera = np.array(
        [
            [k["fx"] * scale, 0, k["cx"] * scale],
            [0, k["fy"] * scale, k["cy"] * scale],
            [0, 0, 1],
        ],
        np.float64,
    )
    ok, rvec, tvec = cv2.solvePnP(
        world_marker, pixels, camera, np.zeros(5), flags=cv2.SOLVEPNP_ITERATIVE
    )
    if not ok or not np.isfinite(tvec).all() or not 0.08 < tvec[2, 0] < 3:
        return None
    predicted, _ = cv2.projectPoints(world_marker, rvec, tvec, camera, np.zeros(5))
    error = float(
        np.sqrt(np.mean(np.sum((predicted.reshape(4, 2) - pixels) ** 2, axis=1)))
    )
    if not np.isfinite(error) or error > 2.5:
        return None
    r_tag_cv, _ = cv2.Rodrigues(rvec)
    # Both flips have negative determinant; composed Unity transform is rigid.
    cv_to_unity = np.diag([1.0, -1.0, 1.0])
    tag_handedness = np.diag([1.0, 1.0, -1.0])
    world = np.asarray(frame["camera_to_stage"], np.float64)
    stage = np.eye(4, dtype=np.float64)
    stage[:3, :3] = world[:3, :3] @ cv_to_unity @ r_tag_cv @ tag_handedness
    stage[:3, 3] = world[:3, :3] @ cv_to_unity @ tvec.reshape(3) + world[:3, 3]
    if region is not None and not region.contains(stage[None, :3, 3])[0]:
        return None
    return stage, error


def track_stereo_marker(
    frames: list[dict[str, Any]],
    blobs: dict[str, bytes],
    settings: dict[str, Any],
    *,
    region: CaptureRegion | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Require TWO consistent marker observations to update object pose."""
    try:
        import cv2  # noqa: F401
    except ImportError:
        return frames, {
            "status": "TRACKER_UNAVAILABLE",
            "reason": "OPENCV_CONTRIB_REQUIRED",
        }

    if "markers" in settings:
        marker_list = settings.get("markers", [])
        candidates = []
        for single in marker_list:
            res_frames, res_tracking = track_stereo_marker(frames, blobs, single, region=region)
            if res_tracking.get("status") == "STEREO_MARKER_TRACKED_REVIEW":
                candidates.append((res_frames, res_tracking))
        if candidates:
            # Pick candidate with lowest reprojection error
            candidates.sort(key=lambda c: c[1].get("reprojection_error_px", 999.0))
            return candidates[0]
        return frames, {
            "status": "TRACKING_LOST",
            "reason": "MARKER_NOT_VISIBLE_IN_BOTH_CAMERAS",
        }

    detections = []
    for frame in frames:
        try:
            detection = _find_marker(frame, blobs[frame["file"]], settings, region)
        except (
            ValueError,
            RuntimeError,
            OverflowError,
            AttributeError,
            OSError,
            cv2.error,
        ):
            detection = None
        if detection is None:
            return frames, {
                "status": "TRACKING_LOST",
                "reason": "MARKER_NOT_VISIBLE_IN_BOTH_CAMERAS",
            }
        detections.append(detection)
    (a, error_a), (b, error_b) = detections
    delta = float(np.linalg.norm(a[:3, 3] - b[:3, 3]))
    relative = a[:3, :3].T @ b[:3, :3]
    angle = float(np.degrees(np.arccos(np.clip((np.trace(relative) - 1) / 2, -1, 1))))
    if delta > 0.012 or angle > 10:
        return frames, {
            "status": "TRACKING_LOST",
            "reason": "STEREO_MARKER_POSES_DISAGREE",
            "translation_disagreement_mm": round(delta * 1000, 2),
            "angle_disagreement_deg": round(angle, 2),
        }
    # Keep conservative left detection after stereo consistency validation;
    # no unsubstantiated metrology certification or multi-view smoothing.
    object_to_marker = np.asarray(settings["object_to_marker"], dtype=float)
    object_to_stage = a @ object_to_marker
    if not np.isfinite(object_to_stage).all():
        return frames, {"status": "TRACKING_LOST", "reason": "MARKER_POSE_INVALID"}
    corrected = [
        {**frame, "object_to_stage": object_to_stage.tolist()} for frame in frames
    ]
    return corrected, {
        "status": "STEREO_MARKER_TRACKED_REVIEW",
        "marker_id": settings["id"],
        "object_to_stage": object_to_stage.reshape(16).round(8).tolist(),
        "translation_disagreement_mm": round(delta * 1000, 2),
        "angle_disagreement_deg": round(angle, 2),
        "reprojection_error_px": round(max(error_a, error_b), 2),
        "geometry_verified": False,
    }
