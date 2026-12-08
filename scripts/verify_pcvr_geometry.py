"""Synthetic Quest PCVR rotating-target smoke test; no Unity or device required.

Validates *production* marker pose and stereo triangulation functions with
a known 240 mm textured plane and 80 mm AprilTag at 600 mm distance.
This is NOT camera/physical-object metrology qualification.
Run after installing optional OpenCV contrib, NumPy and Pillow:
    python scripts/verify_pcvr_geometry.py
"""
from __future__ import annotations

import math
import sys
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scan2cad_recovery.quest_marker_tracking import parse_marker_settings, track_stereo_marker
from scan2cad_recovery.quest_stereo_preview import provisional_stereo_points
from scan2cad_recovery.quest_dense_preview import dense_review_points


def matrix(*, x: float = 0, z: float = 0) -> list[list[float]]:
    return [
        [1, 0, 0, x], [0, 1, 0, 0],
        [0, 0, 1, z], [0, 0, 0, 1],
    ]


def jpeg(array: np.ndarray) -> bytes:
    f = BytesIO()
    Image.fromarray(array).save(f, format="JPEG", quality=95)
    return f.getvalue()


def run() -> int:
    try:
        import cv2
        if not hasattr(cv2, "aruco") or not hasattr(cv2.aruco, "ArucoDetector"):
            raise RuntimeError("OpenCV contrib with cv2.aruco is required")
        for yaw_deg in (15.0, 30.0, 45.0):
            size = 720
            random = np.random.default_rng(120)
            target = random.integers(0, 256, (size, size), dtype=np.uint8)
            tag = cv2.aruco.generateImageMarker(
                cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11),
                0, 240,
            )
            offset = (size - 240) // 2
            target[offset - 10:offset + 250, offset - 10:offset + 250] = 255
            target[offset:offset + 240, offset:offset + 240] = tag
            yaw = math.radians(yaw_deg)
            rotation = np.array([
                [math.cos(yaw), 0, math.sin(yaw)],
                [0, 1, 0],
                [-math.sin(yaw), 0, math.cos(yaw)],
            ])
            board = np.array([
                [-.12, .12, 0], [.12, .12, 0],
                [.12, -.12, 0], [-.12, -.12, 0],
            ])
            board_uv = np.array([
                [0, 0], [size-1, 0],
                [size-1, size-1], [0, size-1],
            ], np.float32)
            frames: list[dict[str, Any]] = []
            images: dict[str, bytes] = {}
            for eye, eye_x in (("left", -.03), ("right", .03)):
                camera_file = f"frames/pcvr_{eye}.jpg"
                camera = {
                    "file": camera_file,
                    "eye": eye,
                    "timestamp_us": 1_800_000_000_000_000,
                    "camera_to_stage": matrix(x=eye_x),
                    "object_to_stage": matrix(z=0.),
                    "intrinsics": {
                        "fx": 1000., "fy": 1000.,
                        "cx": 640., "cy": 480.,
                        "width": 1280, "height": 960,
                    },
                }
                stage = board @ rotation.T + [0., 0., .6]
                camera_xyz = stage - [eye_x, 0., 0.]
                pixel = np.column_stack((
                    1000 * camera_xyz[:, 0]/camera_xyz[:, 2] + 640,
                    -1000 * camera_xyz[:, 1]/camera_xyz[:, 2] + 480,
                )).astype(np.float32)
                rendered = cv2.warpPerspective(
                    target,
                    cv2.getPerspectiveTransform(board_uv, pixel),
                    (1280, 960),
                    borderValue=255,
                )
                frames.append(camera)
                images[camera_file] = jpeg(rendered)
            settings = parse_marker_settings({
                "id": 0,
                "size_mm": 80.,
                "object_to_marker": matrix(),
            })
            if settings is None:
                raise RuntimeError("Valid synthetic marker settings were rejected")
            tracked, status = track_stereo_marker(frames, images, settings)
            if status.get("status") != "STEREO_MARKER_TRACKED_REVIEW":
                raise AssertionError(f"Yaw {yaw_deg}: tracking failed: {status}")
            pose = np.asarray(tracked[0]["object_to_stage"], dtype=float)
            position_error_mm = float(
                np.linalg.norm(pose[:3, 3] - [0., 0., .6]) * 1000
            )
            if position_error_mm > 20:
                raise AssertionError(f"Yaw {yaw_deg}: marker pose error {position_error_mm} mm")
            observation = provisional_stereo_points(
                tracked[0], tracked[1],
                images[tracked[0]["file"]],
                images[tracked[1]["file"]],
            )
            if observation.get("status") != "EXPERIMENTAL_STEREO_POINTS":
                raise AssertionError(f"Yaw {yaw_deg}: stereo failed: {observation}")
            cloud = np.asarray(observation["xyz_mm"], dtype=float).reshape(-1, 3)
            median_plane_error_mm = float(np.median(np.abs(cloud[:, 2])))
            if len(cloud) < 60 or median_plane_error_mm > 25:
                raise AssertionError(
                    f"Yaw {yaw_deg}: {len(cloud)} points, "
                    f"plane error {median_plane_error_mm:.2f} mm"
                )
            dense = dense_review_points(
                tracked[0], tracked[1],
                images[tracked[0]["file"]], images[tracked[1]["file"]],
            )
            if dense.get("status") != "EXPERIMENTAL_DENSE_STEREO_POINTS":
                raise AssertionError(f"Yaw {yaw_deg}: dense stereo failed: {dense}")
            dense_cloud = np.asarray(dense["xyz_mm"]).reshape((-1, 3))
            dense_median_error = float(np.median(np.abs(dense_cloud[:, 2])))
            if len(dense_cloud) < 200 or dense_median_error > 20:
                raise AssertionError(
                    f"Yaw {yaw_deg}: {len(dense_cloud)} dense review points; "
                    f"plane median error {dense_median_error:.2f} mm"
                )
            print(
                f"PASS dense yaw={yaw_deg:.0f} deg  points={len(dense_cloud)}  "
                f"plane_median_error={dense_median_error:.2f} mm (SYNTHETIC ONLY)"
            )
            print(
                f"PASS yaw={yaw_deg:.0f} deg  points={len(cloud)}  "
                f"marker_error={position_error_mm:.2f} mm  "
                f"plane_median_error={median_plane_error_mm:.2f} mm "
                "(SYNTHETIC ONLY)"
            )
        print("PASS: synthetic Quest PCVR pose and stereo preview smoke test.")
        print("NOT VERIFIED: real headset calibration, image orientation, dense mesh, CAD accuracy.")
        return 0
    except Exception as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
