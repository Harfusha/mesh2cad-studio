"""Experimental, non-metrological stereo point preview for PCVR.

Requires optional OpenCV (cv2). A live preview is never merged into source scans
or passed as certified geometry. No photogrammetry/SLAM is claimed here.
"""
from __future__ import annotations

from io import BytesIO

import numpy as np
from PIL import Image


def _intrinsics(frame: dict, factor: float) -> np.ndarray:
    i = frame["intrinsics"]
    return np.array([[i["fx"] * factor, 0, i["cx"] * factor],
                     [0, i["fy"] * factor, i["cy"] * factor],
                     [0, 0, 1]], dtype=np.float64)


def provisional_stereo_points(left: dict, right: dict, left_jpeg: bytes, right_jpeg: bytes) -> dict:
    """Rectify stereo images using supplied intrinsics/poses and triangulate.

    Coordinates: stage and object are Unity left-handed metres; the explicit
    flip maps image-space OpenCV (+Y down) to Unity (+Y up). Returns local mm
    relative to *reported* object pose, not registered scan/CAD coordinates.
    """
    base = {"status": "PREVIEW_UNAVAILABLE", "geometry_changed": False,
            "certified": False, "registration_status": "UNVERIFIED",
            "coordinate_frame": "UNITY_OBJECT_LOCAL_MM", "xyz_mm": [],
            "point_count": 0, "warnings": ["NOT_METROLOGY", "NOT_CAD", "UNVERIFIED_CAMERA_AND_OBJECT_POSE"]}
    try:
        import cv2
    except ImportError:
        return {**base, "reason": "OPENCV_NOT_INSTALLED"}
    try:
        li, ri = left["intrinsics"], right["intrinsics"]
        if (li["width"], li["height"]) != (ri["width"], ri["height"]):
            return {**base, "reason": "STEREO_RESOLUTION_MISMATCH"}
        if li["width"] < 160 or li["height"] < 120:
            return {**base, "reason": "STEREO_RESOLUTION_TOO_SMALL"}
        if abs(left["timestamp_us"] - right["timestamp_us"]) > 40000:
            return {**base, "reason": "STEREO_NOT_SYNCHRONIZED"}
        lpose = np.asarray(left["camera_to_stage"], dtype=float)
        rpose = np.asarray(right["camera_to_stage"], dtype=float)
        obj1 = np.asarray(left["object_to_stage"], dtype=float)
        obj2 = np.asarray(right["object_to_stage"], dtype=float)
        if np.linalg.norm(obj1[:3, 3] - obj2[:3, 3]) > 0.005:
            return {**base, "reason": "STEREO_OBJECT_MOVED"}
        baseline = float(np.linalg.norm(lpose[:3, 3] - rpose[:3, 3]))
        if not 0.01 <= baseline <= 0.25:
            return {**base, "reason": "STEREO_BASELINE_OUT_OF_RANGE"}
        # Decode and resize to cap interactive CPU cost; use same scaling for K.
        width, height = li["width"], li["height"]
        factor = min(1.0, 320 / max(width, height))
        size = (max(160, int(width * factor)), max(120, int(height * factor)))
        scale_x, scale_y = size[0] / width, size[1] / height
        if abs(scale_x - scale_y) > 0.04:
            return {**base, "reason": "STEREO_RESIZE_ANISOTROPY"}
        with Image.open(BytesIO(left_jpeg)) as im:
            lrgb = np.asarray(im.convert("RGB").resize(size), dtype=np.uint8)
        with Image.open(BytesIO(right_jpeg)) as im:
            rrgb = np.asarray(im.convert("RGB").resize(size), dtype=np.uint8)
        left_gray = cv2.cvtColor(lrgb, cv2.COLOR_RGB2GRAY)
        right_gray = cv2.cvtColor(rrgb, cv2.COLOR_RGB2GRAY)
        K1, K2 = _intrinsics(left, scale_x), _intrinsics(right, scale_x)
        flip = np.diag([1., -1., 1.])
        R = flip @ rpose[:3, :3].T @ lpose[:3, :3] @ flip
        T = flip @ rpose[:3, :3].T @ (lpose[:3, 3] - rpose[:3, 3])
        rot1, rot2, p1, p2, Q, _, _ = cv2.stereoRectify(
            K1, np.zeros(5), K2, np.zeros(5), size, R, T,
            flags=cv2.CALIB_ZERO_DISPARITY, alpha=0.0
        )
        lmap1, lmap2 = cv2.initUndistortRectifyMap(K1, np.zeros(5), rot1, p1, size, cv2.CV_32FC1)
        rmap1, rmap2 = cv2.initUndistortRectifyMap(K2, np.zeros(5), rot2, p2, size, cv2.CV_32FC1)
        lrect = cv2.remap(left_gray, lmap1, lmap2, cv2.INTER_LINEAR)
        rrect = cv2.remap(right_gray, rmap1, rmap2, cv2.INTER_LINEAR)
        # Do not use disparity signs blindly; rectification can reverse baseline.
        tx = float(p2[0, 3])
        if tx == 0:
            return {**base, "reason": "STEREO_DEGENERATE_BASELINE"}
        # OpenCV disparity search defaults to positive left-right disparity.
        if tx > 0:
            lrect, rrect = rrect, lrect
            Q = cv2.stereoRectify(
                K2, np.zeros(5), K1, np.zeros(5), size, R.T, -R.T @ T,
                flags=cv2.CALIB_ZERO_DISPARITY, alpha=0.0
            )[4]
            # The swap is solely for preview; avoid incorrectly transformed 3D points.
            return {**base, "reason": "STEREO_REVERSED_BASELINE_NEEDS_RECALIBRATION"}
        disparity_range = 16 * max(1, min(8, (size[0] // 8) // 16))
        matcher = cv2.StereoSGBM_create(
            minDisparity=0, numDisparities=disparity_range, blockSize=5,
            P1=8 * 5 * 5, P2=32 * 5 * 5, disp12MaxDiff=1,
            uniquenessRatio=12, speckleWindowSize=50, speckleRange=1
        )
        d = matcher.compute(lrect, rrect).astype(np.float32) / 16.0
        xyz = cv2.reprojectImageTo3D(d, Q, handleMissingValues=False)
        yy, xx = np.mgrid[0:size[1]:4, 0:size[0]:4]
        valid = (d[::4, ::4] > 1.0) & np.isfinite(xyz[::4, ::4]).all(axis=2)
        rect = xyz[::4, ::4][valid]
        if len(rect) < 20:
            return {**base, "reason": "STEREO_INSUFFICIENT_TEXTURE"}
        left_cv = rect @ rot1
        left_unity = left_cv * np.array([1., -1., 1.])
        world = left_unity @ lpose[:3, :3].T + lpose[:3, 3]
        local = (world - obj1[:3, 3]) @ obj1[:3, :3]
        norm = np.linalg.norm(local, axis=1)
        mask = np.isfinite(local).all(axis=1) & (norm > 0.03) & (norm < 3.)
        local = local[mask]
        if len(local) < 20:
            return {**base, "reason": "STEREO_INVALID_DEPTH"}
        local = local[::max(1, int(np.ceil(len(local) / 1500)))]
        return {**base, "status": "EXPERIMENTAL_STEREO_POINTS",
                "reason": "NEEDS_REAL_DEVICE_CALIBRATION_AND_GEOMETRY_VALIDATION",
                "point_count": int(len(local)), "xyz_mm": (1000.0 * local).astype(np.float32).reshape(-1).round(2).tolist(),
                "warnings": base["warnings"] + ["LENS_DISTORTION_NOT_CORRECTED", "STEREO_OCCLUSIONS_NOT_VALIDATED"]}
    except (ValueError, TypeError, OverflowError, RuntimeError, OSError) as exc:
        return {**base, "reason": "STEREO_NUMERIC_OR_IMAGE_FAILURE"}
