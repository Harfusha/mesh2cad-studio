"""Bounded, explicitly unverified dense Quest stereo point sampling.

StereoSGBM on rectified, declared camera poses gives optional experimental
pixels, NOT surface reconstruction, metrology, segmentation or hole filling.
Zero-distortion assumption and app-provided poses must be calibrated on Quest.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

import numpy as np
from PIL import Image

from .quest_capture_region import CaptureRegion


def dense_review_points(
    left: dict[str, Any],
    right: dict[str, Any],
    left_jpeg: bytes,
    right_jpeg: bytes,
    *,
    max_points: int = 1400,
    optical_calibration: dict[str, Any] | None = None,
    environment_filter: dict[str, Any] | None = None,
    reference_points_mm: list[float] | np.ndarray | None = None,
    region: CaptureRegion | None = None,
) -> dict[str, Any]:
    base = {
        "status": "PREVIEW_UNAVAILABLE",
        "coordinate_frame": "UNITY_OBJECT_LOCAL_MM",
        "xyz_mm": [],
        "point_count": 0,
        "certified": False,
        "geometry_changed": False,
        "warnings": [
            "DENSE_STEREO_NOT_METROLOGY",
            "NO_LENS_DISTORTION_CALIBRATION",
            "NO_OBJECT_SEGMENTATION",
            "APP_PROVIDED_POSES_UNVERIFIED",
        ],
    }
    if type(max_points) is not int or not 100 <= max_points <= 2000:
        return {**base, "reason": "DENSE_POINT_BUDGET_INVALID"}
    try:
        import cv2
    except ImportError:
        return {**base, "reason": "OPENCV_NOT_INSTALLED"}
    try:
        if abs(left["timestamp_us"] - right["timestamp_us"]) > 40_000:
            return {**base, "reason": "DENSE_NOT_SYNCHRONIZED"}
        pose1 = np.asarray(left["camera_to_stage"], np.float64)
        pose2 = np.asarray(right["camera_to_stage"], np.float64)
        obj1 = np.asarray(left["object_to_stage"], np.float64)
        obj2 = np.asarray(right["object_to_stage"], np.float64)
        if any(
            m.shape != (4, 4) or not np.isfinite(m).all()
            for m in (pose1, pose2, obj1, obj2)
        ):
            return {**base, "reason": "DENSE_POSE_INVALID"}
        if not np.allclose(obj1, obj2, rtol=0, atol=0.006):
            return {**base, "reason": "DENSE_OBJECT_MOVED"}
        baseline = float(np.linalg.norm(pose1[:3, 3] - pose2[:3, 3]))
        if not 0.02 <= baseline <= 0.14:
            return {**base, "reason": "DENSE_CAMERA_BASELINE_INVALID"}
        if any(not 0 < len(jpeg) <= 1024 * 1024 for jpeg in (left_jpeg, right_jpeg)):
            return {**base, "reason": "DENSE_IMAGE_SIZE_INVALID"}
        with Image.open(BytesIO(left_jpeg)) as im:
            left_im = np.asarray(im.convert("L"))
        with Image.open(BytesIO(right_jpeg)) as im:
            right_im = np.asarray(im.convert("L"))
        if left_im.shape != right_im.shape or left_im.ndim != 2:
            return {**base, "reason": "DENSE_IMAGE_RESOLUTION_MISMATCH"}
        original_h, original_w = left_im.shape
        if original_w < 320 or original_h < 240:
            return {**base, "reason": "DENSE_RESOLUTION_TOO_SMALL"}
        for frame in (left, right):
            k = frame["intrinsics"]
            if (k["width"], k["height"]) != (original_w, original_h):
                return {**base, "reason": "DENSE_INTRINSICS_MISMATCH"}
        resize = min(1.0, 800 / max(original_w, original_h))
        width, height = (
            max(1, round(original_w * resize)),
            max(1, round(original_h * resize)),
        )
        if resize < 1:
            left_im = cv2.resize(left_im, (width, height), interpolation=cv2.INTER_AREA)
            right_im = cv2.resize(
                right_im, (width, height), interpolation=cv2.INTER_AREA
            )
        sx, sy = width / original_w, height / original_h

        def intrinsic(frame: dict[str, Any]) -> np.ndarray:
            k = frame["intrinsics"]
            return np.asarray(
                [
                    [k["fx"] * sx, 0.0, k["cx"] * sx],
                    [0.0, k["fy"] * sy, k["cy"] * sy],
                    [0.0, 0.0, 1.0],
                ],
                dtype=np.float64,
            )

        K1, K2 = intrinsic(left), intrinsic(right)
        if (
            not np.isfinite(K1).all()
            or not np.isfinite(K2).all()
            or min(K1[0, 0], K1[1, 1], K2[0, 0], K2[1, 1]) <= 0
        ):
            return {**base, "reason": "DENSE_INTRINSICS_INVALID"}
        # Unity camera Y-axis up, OpenCV image Y-axis down. Both cameras use
        # the SAME reflection; their relative rotation stays proper (det +1).
        cv_axes = np.diag([1.0, -1.0, 1.0])
        world_to_cv1 = cv_axes @ pose1[:3, :3].T
        world_to_cv2 = cv_axes @ pose2[:3, :3].T
        R21 = world_to_cv2 @ world_to_cv1.T
        t21 = world_to_cv2 @ (pose1[:3, 3] - pose2[:3, 3])
        relative_angle_deg = np.degrees(
            np.arccos(np.clip((np.trace(R21) - 1) / 2, -1, 1))
        )
        if relative_angle_deg > 15:
            return {**base, "reason": "DENSE_CAMERA_ORIENTATION_INVALID"}
        distortion1 = np.zeros(5, dtype=np.float64)
        distortion2 = np.zeros(5, dtype=np.float64)
        if optical_calibration:
            from .quest_calibration import OpticalCalibration

            calib = OpticalCalibration.from_dict(optical_calibration)
            distortion1 = np.asarray(calib.left_distortion, dtype=np.float64)
            distortion2 = np.asarray(calib.right_distortion, dtype=np.float64)
        else:
            left_dist = left.get("intrinsics", {}).get("distortion")
            right_dist = right.get("intrinsics", {}).get("distortion")
            if left_dist and len(left_dist) >= 5:
                distortion1 = np.asarray(left_dist[:5], dtype=np.float64)
            if right_dist and len(right_dist) >= 5:
                distortion2 = np.asarray(right_dist[:5], dtype=np.float64)

        rect1, rect2, P1, P2, Q, _, _ = cv2.stereoRectify(
            K1,
            distortion1,
            K2,
            distortion2,
            (width, height),
            R21,
            t21,
            flags=cv2.CALIB_ZERO_DISPARITY,
            alpha=0,
        )
        if not np.isfinite(Q).all() or abs(Q[3, 2]) < 1e-5:
            return {**base, "reason": "DENSE_RECTIFICATION_INVALID"}
        disparity_count = min(160, ((width // 4) // 16) * 16)
        if disparity_count < 48:
            return {**base, "reason": "DENSE_DISPARITY_RANGE_INVALID"}
        x0, y0, x1, y1 = 0, 0, width, height
        regions = None
        if region is not None:
            transform = np.eye(4)
            transform[:3, :3] = rect1 @ world_to_cv1
            transform[:3, 3] = -transform[:3, :3] @ pose1[:3, 3]
            first = region.project(cv2, P1 @ transform, width, height)
            second = region.project(cv2, P2 @ transform, width, height)
            if first is None or second is None:
                return {**base, "reason": "CAPTURE_REGION_OUT_OF_VIEW"}
            regions = (first, second)
            a, b = first.bounds, second.bounds
            # Use a common origin and retain the disparity search margin in both eyes.
            x0 = max(0, min(a[0], b[0]) - disparity_count - 8)
            x1 = min(width, max(a[2], b[2]) + disparity_count + 8)
            y0, y1 = max(0, min(a[1], b[1]) - 8), min(height, max(a[3], b[3]) + 8)
        ax, ay = cv2.initUndistortRectifyMap(
            K1, distortion1, rect1, P1, (width, height), cv2.CV_32FC1
        )
        bx, by = cv2.initUndistortRectifyMap(
            K2, distortion2, rect2, P2, (width, height), cv2.CV_32FC1
        )
        crop = np.s_[y0:y1, x0:x1]
        rectified_left = cv2.remap(left_im, ax[crop], ay[crop], cv2.INTER_LINEAR)
        rectified_right = cv2.remap(right_im, bx[crop], by[crop], cv2.INTER_LINEAR)
        height, width = rectified_left.shape
        common = dict(
            numDisparities=disparity_count,
            blockSize=5,
            P1=8 * 25,
            P2=32 * 25,
            uniquenessRatio=10,
            speckleWindowSize=50,
            speckleRange=1,
            disp12MaxDiff=2,
        )
        left_matcher = cv2.StereoSGBM_create(  # type: ignore[attr-defined]
            minDisparity=0, **common
        )
        right_matcher = cv2.StereoSGBM_create(  # type: ignore[attr-defined]
            minDisparity=-disparity_count, **common
        )
        disparity_left = (
            left_matcher.compute(rectified_left, rectified_right).astype(np.float32)
            / 16.0
        )
        disparity_right = (
            right_matcher.compute(rectified_right, rectified_left).astype(np.float32)
            / 16.0
        )
        pixel_x = np.broadcast_to(np.arange(width, dtype=np.float32), (height, width))
        pixel_y = np.broadcast_to(np.arange(height)[:, None], (height, width))
        shifted_x = np.rint(pixel_x - disparity_left).astype(np.int32)
        shifted_x = np.clip(shifted_x, 0, width - 1)
        reverse = disparity_right[pixel_y.astype(np.int32), shifted_x]
        valid = (
            (disparity_left > 2)
            & (disparity_left < disparity_count - 2)
            & (pixel_x - disparity_left >= 0)
            & (np.abs(disparity_left + reverse) < 1.5)
        )
        if regions is not None:
            left_mask, right_mask = (roi.mask(cv2, x0, y0, width, height) for roi in regions)
            valid &= (left_mask != 0) & (right_mask[pixel_y, shifted_x] != 0)
        # Reject ambiguous/flat regions with insufficient local texture.
        contrast = cv2.Laplacian(rectified_left, cv2.CV_32F)
        valid &= cv2.GaussianBlur(np.abs(contrast), (7, 7), 0) > 8.0
        # Sample a grid before reprojecting (avoids full-size 3D allocations).
        yy, xx = np.nonzero(valid[::3, ::3])
        if len(xx) < 24:
            return {**base, "reason": "DENSE_DEPTH_NOT_RELIABLE"}
        xx, yy = xx * 3, yy * 3
        disp = disparity_left[yy, xx].astype(np.float64)
        homogeneous = np.stack((xx + x0, yy + y0, disp, np.ones(len(xx))), axis=1)
        xyz4 = homogeneous @ Q.T
        valid_w = np.abs(xyz4[:, 3]) > 1e-8
        xyz_rect = np.zeros((len(xx), 3), dtype=np.float64)
        xyz_rect[valid_w] = xyz4[valid_w, :3] / xyz4[valid_w, 3, None]
        # Rectified camera1 CV => camera1 CV => Unity stage => object local.
        xyz_camera = xyz_rect @ rect1
        xyz_unity = xyz_camera @ cv_axes
        world = xyz_unity @ pose1[:3, :3].T + pose1[:3, 3]
        object_local = (world - obj1[:3, 3]) @ obj1[:3, :3]
        from .quest_calibration import EnvironmentFilter, compute_tolerance_heatmap

        env = EnvironmentFilter.from_dict(environment_filter)

        distance = np.linalg.norm(world - pose1[:3, 3], axis=1)
        accepted = (
            valid_w
            & np.isfinite(object_local).all(axis=1)
            & np.isfinite(distance)
            & (distance >= env.min_depth_m)
            & (distance <= env.max_depth_m)
            & (np.max(np.abs(object_local), axis=1) <= env.envelope_radius_m)
        )
        if env.clip_table_plane:
            accepted &= world[:, 1] >= (env.table_plane_y_m - 0.005)
        if region is not None:
            accepted &= region.contains(world)
        points = object_local[accepted]
        if len(points) < 20:
            return {**base, "reason": "DENSE_POINTS_OUTSIDE_OBJECT_ENVELOPE"}
        millimeters = points * 1000.0
        cells = np.floor(millimeters / 2).astype(np.int64)
        _, first_indices = np.unique(cells, axis=0, return_index=True)
        kept = millimeters[np.sort(first_indices)]
        if len(kept) > max_points:
            sample = np.linspace(0, len(kept) - 1, max_points, dtype=int)
            kept = kept[sample]

        heatmap = None
        if reference_points_mm is not None:
            heatmap = compute_tolerance_heatmap(kept, reference_points_mm)

        return {
            **base,
            "status": "EXPERIMENTAL_DENSE_STEREO_POINTS",
            "reason": "RECTIFIED_SGBM_LEFT_RIGHT_CHECKED_REVIEW_ONLY",
            "xyz_mm": kept.round(3).ravel().tolist(),
            "point_count": len(kept),
            "raw_eligible_pixels": int(np.count_nonzero(accepted)),
            "tolerance_heatmap": heatmap,
            "optical_calibrated": bool(
                optical_calibration and optical_calibration.get("calibrated")
            ),
            "environment_filter": env.to_dict(),
        }
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ZeroDivisionError,
        OverflowError,
        RuntimeError,
        OSError,
        cv2.error,
    ):
        return {**base, "reason": "DENSE_IMAGE_OR_GEOMETRY_FAILURE"}
