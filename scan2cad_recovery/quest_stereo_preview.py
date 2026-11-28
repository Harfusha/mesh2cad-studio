"""Conservative sparse stereo triangulation for live Quest previews only.

No CAD is changed. Pose accuracy, lens distortion, and segmentation remain
unverified until a real camera/device calibration is performed.
"""

from __future__ import annotations

from io import BytesIO
import numpy as np
from PIL import Image


def _camera_projection(
    frame: dict, object_to_stage: np.ndarray, scale_x: float, scale_y: float
) -> np.ndarray:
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
    return K @ np.column_stack((R, t))


def _epipolar_consistency(
    left: dict,
    right: dict,
    P1: np.ndarray,
    P2: np.ndarray,
    u1: np.ndarray,
    u2: np.ndarray,
    scale_x: float,
    scale_y: float,
) -> np.ndarray:
    """Symmetric pixel distance to the *known* two-camera epipolar geometry.

    A generic feature match or a successful triangulation alone is not proof
    of binocular correspondence. Use both submitted camera extrinsics and
    both per-eye intrinsic matrices (not a fronto-parallel assumption).
    """

    def intrinsic(frame: dict) -> np.ndarray:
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
    return np.isfinite(distance) & (distance <= 1.8)


def provisional_stereo_points(
    left: dict, right: dict, left_jpeg: bytes, right_jpeg: bytes
) -> dict:
    base = {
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

        def decode(data):
            with Image.open(BytesIO(data)) as im:
                return np.asarray(im.convert("L"))

        left_im, right_im = decode(left_jpeg), decode(right_jpeg)
        if left_im.shape != right_im.shape:
            return {**base, "reason": "STEREO_RESOLUTION_MISMATCH"}
        for frame, image in ((left, left_im), (right, right_im)):
            if (image.shape[1], image.shape[0]) != (
                frame["intrinsics"]["width"],
                frame["intrinsics"]["height"],
            ):
                return {**base, "reason": "STEREO_INTRINSICS_MISMATCH"}
        scale = min(1.0, 720 / max(left_im.shape))
        out_size = (
            max(160, round(left_im.shape[1] * scale)),
            max(120, round(left_im.shape[0] * scale)),
        )
        if scale < 1:
            left_im = cv2.resize(left_im, out_size, interpolation=cv2.INTER_AREA)
            right_im = cv2.resize(right_im, out_size, interpolation=cv2.INTER_AREA)
        sx = out_size[0] / left["intrinsics"]["width"]
        sy = out_size[1] / left["intrinsics"]["height"]
        P1 = _camera_projection(left, obj1, sx, sy)
        P2 = _camera_projection(right, obj1, sx, sy)
        orb = cv2.ORB_create(nfeatures=1600, fastThreshold=10)
        kp1, des1 = orb.detectAndCompute(left_im, None)
        kp2, des2 = orb.detectAndCompute(right_im, None)
        if des1 is None or des2 is None or len(kp1) < 12 or len(kp2) < 12:
            return {**base, "reason": "STEREO_INSUFFICIENT_TEXTURE"}
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        lr = matcher.knnMatch(des1, des2, k=2)
        rl = matcher.knnMatch(des2, des1, k=2)
        best_right = {
            m.queryIdx: m.trainIdx
            for ms in rl
            if len(ms) == 2
            for m, n in [ms]
            if m.distance < 0.78 * n.distance
        }
        matches = [
            m
            for ms in lr
            if len(ms) == 2
            for m, n in [ms]
            if m.distance < 0.78 * n.distance
            and best_right.get(m.trainIdx) == m.queryIdx
        ]
        if len(matches) < 12:
            return {**base, "reason": "STEREO_NOT_ENOUGH_MUTUAL_MATCHES"}
        u1 = np.array([kp1[m.queryIdx].pt for m in matches], np.float64)
        u2 = np.array([kp2[m.trainIdx].pt for m in matches], np.float64)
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
            & (np.max(np.abs(cloud), axis=1) < 0.4)
            & (angle > 1.0)
            & (error < 2.5)
        )
        candidate = cloud[valid]
        if len(candidate) < 10:
            return {**base, "reason": "STEREO_TRIANGULATION_UNCERTAIN"}
        quantized = np.floor(candidate / 0.002).astype(np.int64)
        _, indices = np.unique(quantized, axis=0, return_index=True)
        candidate = candidate[np.sort(indices)][:1200]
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
