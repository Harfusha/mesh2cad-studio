"""Conservative sparse stereo triangulation for live Quest previews only.

No CAD is changed. Pose accuracy, lens distortion, and segmentation remain
unverified until a real camera/device calibration is performed.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

import numpy as np
import numpy.typing as npt
from PIL import Image

from .quest_capture_region import CaptureRegion


def _camera_projection(
    frame: dict[str, Any],
    object_to_stage: npt.NDArray[np.float64],
    scale_x: float,
    scale_y: float,
) -> npt.NDArray[np.float64]:
    """Unity left-handed camera/local -> OpenCV image (y down). Units: metres."""
    pose = np.asarray(frame["camera_to_stage"], dtype=np.float64)
    k = frame["intrinsics"]
    K = np.array(
        [
            [k["fx"] * scale_x, 0.0, k["cx"] * scale_x],
            [0.0, k["fy"] * scale_y, k["cy"] * scale_y],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    world_to_camera = pose[:3, :3].T
    cv_axes = np.diag([1.0, -1.0, 1.0])
    R = cv_axes @ world_to_camera @ object_to_stage[:3, :3]
    t = cv_axes @ world_to_camera @ (object_to_stage[:3, 3] - pose[:3, 3])
    return np.asarray(K @ np.column_stack((R, t)), dtype=np.float64)


def _epipolar_consistency(
    left: dict[str, Any],
    right: dict[str, Any],
    P1: npt.NDArray[np.float64],
    P2: npt.NDArray[np.float64],
    u1: npt.NDArray[np.float64],
    u2: npt.NDArray[np.float64],
    scale_x: float,
    scale_y: float,
) -> npt.NDArray[np.bool_]:
    """Symmetric pixel distance to the *known* two-camera epipolar geometry.

    A generic feature match or a successful triangulation alone is not proof
    of binocular correspondence. Use both submitted camera extrinsics and
    both per-eye intrinsic matrices (not a fronto-parallel assumption).
    """

    def intrinsic(frame: dict[str, Any]) -> npt.NDArray[np.float64]:
        k = frame["intrinsics"]
        return np.array(
            [
                [k["fx"] * scale_x, 0.0, k["cx"] * scale_x],
                [0.0, k["fy"] * scale_y, k["cy"] * scale_y],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    K1, K2 = intrinsic(left), intrinsic(right)
    extr1 = np.linalg.solve(K1, P1)
    extr2 = np.linalg.solve(K2, P2)
    R21 = extr2[:, :3] @ extr1[:, :3].T
    t21 = extr2[:, 3] - R21 @ extr1[:, 3]
    tx, ty, tz = t21
    skew = np.array(
        [
            [0.0, -tz, ty],
            [tz, 0.0, -tx],
            [-ty, tx, 0.0],
        ]
    )
    F = np.linalg.solve(K2.T, skew @ R21) @ np.linalg.inv(K1)
    x1 = np.column_stack((u1, np.ones(len(u1))))
    x2 = np.column_stack((u2, np.ones(len(u2))))
    lines2 = x1 @ F.T
    lines1 = x2 @ F
    numerator = np.abs(np.einsum("ij,ij->i", x2, lines2))
    denominator = np.sqrt(
        np.sum(lines1[:, :2] ** 2, axis=1) + np.sum(lines2[:, :2] ** 2, axis=1)
    )
    distance = numerator / np.maximum(denominator, 1e-12)
    return np.asarray(np.isfinite(distance) & (distance <= 1.8), dtype=np.bool_)


def _mutual_orb_matches(
    cv2: Any, first: npt.NDArray[np.uint8], second: npt.NDArray[np.uint8]
) -> list[Any]:
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    lr = matcher.knnMatch(first, second, k=2)
    rl = matcher.knnMatch(second, first, k=2)
    best_right = {
        m.queryIdx: m.trainIdx
        for ms in rl if len(ms) == 2
        for m, n in [ms] if m.distance < 0.78 * n.distance
    }
    return [
        m for ms in lr if len(ms) == 2
        for m, n in [ms]
        if m.distance < 0.78 * n.distance and best_right.get(m.trainIdx) == m.queryIdx
    ]


def provisional_stereo_points(
    left: dict[str, Any],
    right: dict[str, Any],
    left_jpeg: bytes,
    right_jpeg: bytes,
    *,
    stage_features: bool = False, region: CaptureRegion | None = None,
) -> dict[str, Any]:
    base: dict[str, Any] = {
        "status": "PREVIEW_UNAVAILABLE",
        "geometry_changed": False,
        "certified": False,
        "registration_status": "UNVERIFIED",
        "coordinate_frame": "UNITY_OBJECT_LOCAL_MM",
        "xyz_mm": [],
        "point_count": 0,
        "warnings": [
            "NOT_METROLOGY",
            "NOT_CAD",
            "NO_LENS_DISTORTION_CALIBRATION",
            "NO_OBJECT_SEGMENTATION",
        ],
    }
    try:
        import cv2
    except ImportError:
        return {**base, "reason": "OPENCV_NOT_INSTALLED"}
    try:
        if abs(left["timestamp_us"] - right["timestamp_us"]) > 40_000:
            return {**base, "reason": "STEREO_NOT_SYNCHRONIZED"}
        pose1 = np.asarray(left["camera_to_stage"], np.float64)
        pose2 = np.asarray(right["camera_to_stage"], np.float64)
        obj1 = np.asarray(left["object_to_stage"], np.float64)
        obj2 = np.asarray(right["object_to_stage"], np.float64)
        if not np.allclose(obj1, obj2, atol=0.006, rtol=0):
            return {**base, "reason": "STEREO_OBJECT_MOVED"}
        baseline = float(np.linalg.norm(pose1[:3, 3] - pose2[:3, 3]))
        if not 0.01 <= baseline <= 0.25:
            return {**base, "reason": "STEREO_BASELINE_OUT_OF_RANGE"}
        if any(
            frame["intrinsics"]["width"] < 160 or frame["intrinsics"]["height"] < 120
            for frame in (left, right)
        ):
            return {**base, "reason": "STEREO_RESOLUTION_TOO_SMALL"}

        def decode(data: bytes) -> npt.NDArray[np.uint8]:
            with Image.open(BytesIO(data)) as im:
                return np.asarray(
                    im.convert("RGB" if stage_features else "L"), dtype=np.uint8
                )

        left_im, right_im = decode(left_jpeg), decode(right_jpeg)
        if left_im.shape != right_im.shape:
            return {**base, "reason": "STEREO_RESOLUTION_MISMATCH"}
        for frame, image in ((left, left_im), (right, right_im)):
            if (image.shape[1], image.shape[0]) != (
                frame["intrinsics"]["width"],
                frame["intrinsics"]["height"],
            ):
                return {**base, "reason": "STEREO_INTRINSICS_MISMATCH"}
        scale = min(1.0, (512 if stage_features else 720) / max(left_im.shape[:2]))
        out_size = (
            max(160, round(left_im.shape[1] * scale)),
            max(120, round(left_im.shape[0] * scale)),
        )
        if scale < 1:
            left_im = np.asarray(
                cv2.resize(left_im, out_size, interpolation=cv2.INTER_AREA),
                dtype=np.uint8,
            )
            right_im = np.asarray(
                cv2.resize(right_im, out_size, interpolation=cv2.INTER_AREA),
                dtype=np.uint8,
            )
        sx = out_size[0] / left["intrinsics"]["width"]
        sy = out_size[1] / left["intrinsics"]["height"]
        P1 = _camera_projection(left, obj1, sx, sy)
        P2 = _camera_projection(right, obj1, sx, sy)
        orb = cv2.ORB_create(nfeatures=1600, fastThreshold=10)  # type: ignore[attr-defined]
        observations: list[
            tuple[Any, npt.NDArray[np.uint8] | None, npt.NDArray[np.float64]]
        ] = []
        for image, frame in ((left_im, left), (right_im, right)):
            mask: npt.NDArray[np.uint8] | None = None
            offset = np.zeros(2)
            if region is not None:
                height, width = image.shape[:2]
                roi = region.project(cv2, _camera_projection(frame, np.eye(4), sx, sy), width, height)
                if roi is None:
                    return {**base, "reason": "CAPTURE_REGION_OUT_OF_VIEW"}
                x0, y0, x1, y1 = roi.bounds
                # ORB needs context around a keypoint for its descriptor pyramid.
                x0, y0 = max(0, x0 - 44), max(0, y0 - 44)
                x1, y1 = min(width, x1 + 44), min(height, y1 + 44)
                image = image[y0:y1, x0:x1]
                mask = roi.mask(cv2, x0, y0, x1 - x0, y1 - y0)
                offset = np.array([x0, y0])
            if stage_features:
                from .hand_segmentation import create_skin_mask

                skin = cv2.bitwise_not(create_skin_mask(cv2.cvtColor(image, cv2.COLOR_RGB2BGR)))
                mask = np.asarray(
                    skin if mask is None else cv2.bitwise_and(mask, skin),
                    dtype=np.uint8,
                )
                image = np.asarray(
                    cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), dtype=np.uint8
                )
            keypoints, descriptors = orb.detectAndCompute(image, mask)
            observations.append((keypoints, descriptors, offset))
        (kp1, des1, offset1), (kp2, des2, offset2) = observations
        if des1 is None or des2 is None or len(kp1) < 12 or len(kp2) < 12:
            return {**base, "reason": "STEREO_INSUFFICIENT_TEXTURE"}
        matches = _mutual_orb_matches(cv2, des1, des2)
        if len(matches) < 12:
            return {**base, "reason": "STEREO_NOT_ENOUGH_MUTUAL_MATCHES"}
        u1 = np.array([kp1[m.queryIdx].pt for m in matches], np.float64) + offset1
        u2 = np.array([kp2[m.trainIdx].pt for m in matches], np.float64) + offset2
        epipolar = _epipolar_consistency(left, right, P1, P2, u1, u2, sx, sy)
        if np.count_nonzero(epipolar) < 12:
            return {**base, "reason": "STEREO_EPIPOLAR_INCONSISTENT"}
        u1, u2 = u1[epipolar], u2[epipolar]
        homogeneous = cv2.triangulatePoints(P1, P2, u1.T, u2.T).T
        w = homogeneous[:, 3]
        finite = np.abs(w) > 1e-10
        cloud = np.zeros((len(w), 3), dtype=np.float64)
        cloud[finite] = homogeneous[finite, :3] / w[finite, None]
        world = cloud @ obj1[:3, :3].T + obj1[:3, 3]
        cam1 = (world - pose1[:3, 3]) @ pose1[:3, :3]
        cam2 = (world - pose2[:3, 3]) @ pose2[:3, :3]
        r1 = np.linalg.norm(world - pose1[:3, 3], axis=1)
        r2 = np.linalg.norm(world - pose2[:3, 3], axis=1)
        v1 = (world - pose1[:3, 3]) / np.maximum(r1[:, None], 1e-9)
        v2 = (world - pose2[:3, 3]) / np.maximum(r2[:, None], 1e-9)
        angle = np.degrees(np.arccos(np.clip(np.sum(v1 * v2, axis=1), -1, 1)))
        hom = np.column_stack((cloud, np.ones(len(cloud))))
        r1p, r2p = hom @ P1.T, hom @ P2.T
        uv1 = r1p[:, :2] / np.maximum(r1p[:, 2:3], 1e-9)
        uv2 = r2p[:, :2] / np.maximum(r2p[:, 2:3], 1e-9)
        error = np.maximum(
            np.linalg.norm(uv1 - u1, axis=1), np.linalg.norm(uv2 - u2, axis=1)
        )
        valid = (
            finite
            & np.isfinite(cloud).all(axis=1)
            & (cam1[:, 2] > 0.06)
            & (cam2[:, 2] > 0.06)
            & (r1 < 2.5)
            & (r2 < 2.5)
            & (angle > 1.0)
            & (error < 2.5)
        )
        if not stage_features:
            valid &= np.max(np.abs(cloud), axis=1) < 0.4
        if region is not None:
            valid &= region.contains(world)
        candidate = cloud[valid]
        if len(candidate) < 10:
            return {**base, "reason": "STEREO_TRIANGULATION_UNCERTAIN"}
        quantized = np.floor(candidate / 0.002).astype(np.int64)
        _, indices = np.unique(quantized, axis=0, return_index=True)
        indices = np.sort(indices)[:1200]
        if stage_features:
            descriptor_ids = np.asarray([m.queryIdx for m in matches])[epipolar][valid][indices]
            return {
                **base,
                "status": "STEREO_FEATURES_AVAILABLE",
                "stage_points": world[valid][indices],
                "descriptors": des1[descriptor_ids],
                "pixels": u1[valid][indices].astype(np.float32),
                "gray": cv2.cvtColor(left_im, cv2.COLOR_RGB2GRAY),
            }
        candidate = candidate[indices]
        return {
            **base,
            "status": "EXPERIMENTAL_STEREO_POINTS",
            "reason": "SPARSE_FEATURE_TRIANGULATION_REVIEW_ONLY",
            "xyz_mm": (candidate.astype(np.float32) * 1000)
            .round(2)
            .reshape(-1)
            .tolist(),
            "point_count": int(len(candidate)),
            "reprojection_median_px": round(float(np.median(error[valid])), 3),
            "epipolar_inlier_count": int(np.count_nonzero(epipolar)),
            "warnings": base["warnings"] + ["POSES_NOT_METROLOGY_VALIDATED"],
        }
    except (
        ValueError,
        TypeError,
        OverflowError,
        RuntimeError,
        OSError,
        AttributeError,
        KeyError,
        cv2.error,
    ):
        return {**base, "reason": "STEREO_NUMERIC_OR_IMAGE_FAILURE"}
