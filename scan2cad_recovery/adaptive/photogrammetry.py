"""Multi-view photogrammetry, visual hull, pose estimation, and depth completion (§4.1)."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)

_UNIT_TO_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0}
_CUDA_VISUAL_HULL_MIN_GRID_POINTS = 20_000
_AnyArray = NDArray[Any]


def _grouped_bundle_jacobian(
    fun: Callable[[_AnyArray], _AnyArray],
    x: _AnyArray,
    camera_slots: _AnyArray,
    landmarks: _AnyArray,
    n_free: int,
) -> NDArray[np.float64]:
    """Use independent camera and landmark columns for dense finite differences."""
    base = fun(x)
    step = np.sqrt(np.finfo(np.float64).eps) * np.where(x >= 0, 1.0, -1.0) * np.maximum(1.0, np.abs(x))
    jac = np.empty((len(base), len(x)), dtype=np.float64, order="F")
    jac[:] = np.copysign(0.0, step)
    observation_rows = np.arange(len(landmarks), dtype=np.int64)
    point_columns = n_free * 6 + landmarks * 3
    for k in range(9):
        if k < 6:
            indices = np.arange(n_free, dtype=np.int64) * 6 + k
            selected = camera_slots >= 0
            selected_rows = observation_rows[selected]
            selected_columns = camera_slots[selected] * 6 + k
        else:
            indices = n_free * 6 + np.arange((len(x) - n_free * 6) // 3) * 3 + (k - 6)
            selected_rows = observation_rows
            selected_columns = point_columns + (k - 6)
        if not len(indices):
            continue
        shifted = x.copy()
        shifted[indices] += step[indices]
        actual_step = shifted[indices] - x[indices]
        difference = fun(shifted) - base
        denominator = actual_step[camera_slots[selected]] if k < 6 else actual_step[landmarks]
        for component in (0, 1):
            rows = 2 * selected_rows + component
            jac[rows, selected_columns] = difference[rows] / denominator
    return jac


def _compute_visual_hull_cuda(
    grid_pts: np.ndarray,
    masks: list[np.ndarray],
    cameras: list[CameraParameters],
) -> np.ndarray | None:
    """Return an exact CUDA hull when projection model and pixel margins are safe."""
    if len(grid_pts) == 0 or len(masks) != len(cameras) or not cameras:
        return None
    normalized = [camera.normalized_to_mm() for camera in cameras]
    for mask, camera in zip(masks, normalized):
        intrinsics = np.asarray(camera.k_matrix, dtype=np.float64)
        distortion = np.asarray(camera.dist_coeffs, dtype=np.float64).reshape(-1)
        if (
            np.asarray(mask).ndim != 2
            or intrinsics.shape != (3, 3)
            or not np.isfinite(intrinsics).all()
            or intrinsics[0, 1] != 0.0
            or intrinsics[1, 0] != 0.0
            or not np.array_equal(intrinsics[2], [0.0, 0.0, 1.0])
            or distortion.size not in (4, 5, 8)
            or not np.isfinite(distortion).all()
            or np.asarray(camera.r_mat).shape != (3, 3)
            or not np.isfinite(camera.r_mat).all()
            or not np.isfinite(camera.t_vec).all()
        ):
            return None

    try:
        import torch

        from ..gpu_runtime import cuda_is_usable

        if not cuda_is_usable(torch):
            return None
        device = torch.device("cuda")
        mask_tensors = [
            torch.as_tensor(np.ascontiguousarray(mask), device=device) for mask in masks
        ]
        chunks = []
        chunk_size = 65_536
        for start in range(0, len(grid_pts), chunk_size):
            points = torch.as_tensor(
                grid_pts[start : start + chunk_size], dtype=torch.float64, device=device
            )
            in_view_count = torch.zeros(len(points), dtype=torch.int32, device=device)
            excluded = torch.zeros(len(points), dtype=torch.bool, device=device)
            for mask, camera, mask_device in zip(masks, normalized, mask_tensors):
                rotation = torch.as_tensor(camera.r_mat, dtype=torch.float64, device=device)
                translation = torch.as_tensor(
                    camera.t_vec.reshape(3), dtype=torch.float64, device=device
                )
                intrinsics_gpu = torch.as_tensor(
                    camera.k_matrix, dtype=torch.float64, device=device
                )
                camera_points = points @ rotation.T + translation
                depth = camera_points[:, 2]
                x = camera_points[:, 0] / depth
                y = camera_points[:, 1] / depth
                coefficients = np.asarray(camera.dist_coeffs, dtype=np.float64).reshape(-1)
                k1, k2, p1, p2 = coefficients[:4]
                k3 = coefficients[4] if len(coefficients) >= 5 else 0.0
                radius2 = x.square() + y.square()
                radial = 1 + k1 * radius2 + k2 * radius2.square() + k3 * radius2.pow(3)
                if len(coefficients) == 8:
                    k4, k5, k6 = coefficients[5:]
                    radial = radial / (
                        1 + k4 * radius2 + k5 * radius2.square() + k6 * radius2.pow(3)
                    )
                distorted_x = (
                    x * radial + 2 * p1 * x * y + p2 * (radius2 + 2 * x.square())
                )
                distorted_y = (
                    y * radial + p1 * (radius2 + 2 * y.square()) + 2 * p2 * x * y
                )
                u = intrinsics_gpu[0, 0] * distorted_x + intrinsics_gpu[0, 2]
                v = intrinsics_gpu[1, 1] * distorted_y + intrinsics_gpu[1, 2]
                height, width = mask.shape[:2]
                finite = torch.isfinite(u) & torch.isfinite(v)
                margin = 1e-9 + torch.maximum(u.abs(), v.abs()) * 1e-12
                near_half_pixel = (
                    ((u - torch.floor(u) - 0.5).abs() <= margin)
                    | ((v - torch.floor(v) - 0.5).abs() <= margin)
                )
                near_view_edge = (
                    (u.abs() <= margin)
                    | ((u - (width - 0.5)).abs() <= margin)
                    | (v.abs() <= margin)
                    | ((v - (height - 0.5)).abs() <= margin)
                    | ((depth - 10.0).abs() <= margin)
                )
                if torch.any(finite & (near_half_pixel | near_view_edge)).item():
                    return None
                in_view = (
                    (depth > 10.0)
                    & finite
                    & (u >= 0)
                    & (u < width - 0.5)
                    & (v >= 0)
                    & (v < height - 0.5)
                )
                indices = torch.nonzero(in_view).flatten()
                u_index = torch.round(u[indices]).to(torch.int64).clamp_(0, width - 1)
                v_index = torch.round(v[indices]).to(torch.int64).clamp_(0, height - 1)
                foreground = mask_device[v_index, u_index] > 127
                in_view_count[indices] += 1
                excluded[indices] |= ~foreground
            hull = (~excluded) & (in_view_count >= min(2, len(cameras)))
            chunks.append(points[hull].to(device="cpu", dtype=torch.float32).numpy())
        return np.concatenate(chunks, axis=0) if chunks else np.empty((0, 3), np.float32)
    except Exception as exc:
        logger.warning("CUDA visual-hull projection failed; using OpenCV CPU path: %s", exc)
        return None


def _require_cv2() -> Any:
    try:
        import cv2

        return cv2
    except ImportError as exc:
        raise RuntimeError("OPENCV_NOT_INSTALLED") from exc


_STEREO_CUDA_MIN_PIXELS = 307_200


def _stereo_lr_consistency_cuda(
    disp_left: np.ndarray,
    disp_right: np.ndarray,
    *,
    num_disparities: int,
    lr_tolerance: float,
    min_disp: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    from ..gpu_scheduler import GPUScheduler

    if GPUScheduler.task_backend() != "cuda":
        return None
    try:
        import torch

        left = np.ascontiguousarray(disp_left, dtype=np.float32)
        right = np.ascontiguousarray(disp_right, dtype=np.float32)
        height, width = left.shape
        device = torch.device("cuda")
        left_gpu = torch.as_tensor(left, device=device)
        right_gpu = torch.as_tensor(right, device=device)
        left_float64 = left_gpu.to(torch.float64)
        x = torch.arange(width, dtype=torch.float64, device=device)[None, :]
        rounded_x = torch.round(x - left_float64)
        int32_min = torch.iinfo(torch.int32).min
        representable = (
            torch.isfinite(rounded_x)
            & (rounded_x >= int32_min)
            & (rounded_x <= torch.iinfo(torch.int32).max)
        )
        xr = torch.where(representable, rounded_x, int32_min).to(torch.int32)
        in_bounds = (xr >= 0) & (xr < width)
        xr_clamped = xr.clamp(0, width - 1)
        yy = torch.arange(height, dtype=torch.int64, device=device)[:, None]
        matched = right_gpu[yy, xr_clamped.to(torch.int64)]
        lr_error = (left_gpu - matched).abs()
        valid = (
            torch.isfinite(left_gpu)
            & (left_float64 > min_disp)
            & (left_float64 < float(num_disparities))
            & in_bounds
            & (matched > 0.0)
            & (lr_error.to(torch.float64) <= lr_tolerance)
        )
        return (
            valid.cpu().numpy(),
            lr_error.cpu().numpy(),
            yy.expand(height, width).cpu().numpy().copy(),
            xr_clamped.cpu().numpy(),
        )
    except (ImportError, RuntimeError):
        return None


def compute_stereo_disparity_with_lr_check(
    gray1: np.ndarray,
    gray2: np.ndarray,
    *,
    num_disparities: int = 64,
    block_size: int = 5,
    lr_tolerance: float = 2.0,
    min_disp: float = 0.5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute StereoSGBM left disparity with horizontally flipped right-to-left consistency."""
    cv2 = _require_cv2()
    h, w = gray1.shape[:2]
    n_disp = max(16, (int(num_disparities) // 16) * 16)
    sgbm = cv2.StereoSGBM_create(
        minDisparity=0,
        numDisparities=n_disp,
        blockSize=int(block_size),
        P1=8 * int(block_size) ** 2,
        P2=32 * int(block_size) ** 2,
        disp12MaxDiff=1,
        uniquenessRatio=10,
        speckleWindowSize=100,
        speckleRange=32,
    )
    disp_l = sgbm.compute(gray1, gray2).astype(np.float32) / 16.0
    g2_flip = np.ascontiguousarray(gray2[:, ::-1])
    g1_flip = np.ascontiguousarray(gray1[:, ::-1])
    disp_r = sgbm.compute(g2_flip, g1_flip).astype(np.float32)[:, ::-1] / 16.0

    cuda_result = (
        _stereo_lr_consistency_cuda(
            disp_l,
            disp_r,
            num_disparities=n_disp,
            lr_tolerance=lr_tolerance,
            min_disp=min_disp,
        )
        if disp_l.size >= _STEREO_CUDA_MIN_PIXELS
        else None
    )
    if cuda_result is not None:
        valid_lr, lr_err, yy, xr_clamped = cuda_result
    else:
        from ..rust_geometry import stereo_lr_consistency_rust

        rust_result = stereo_lr_consistency_rust(
            disp_l,
            disp_r,
            num_disparities=n_disp,
            lr_tolerance=lr_tolerance,
            min_disp=min_disp,
        )
        if rust_result is not None:
            valid_lr, lr_err, yy, xr_clamped = rust_result
        else:
            yy = np.broadcast_to(np.arange(h)[:, None], (h, w)).copy()
            xr = np.round(np.arange(w)[None, :] - disp_l).astype(np.int32)
            in_x = (xr >= 0) & (xr < w)
            xr_clamped = np.clip(xr, 0, w - 1)
            disp_r_matched = disp_r[yy, xr_clamped]
            lr_err = np.abs(disp_l - disp_r_matched)
            valid_lr = (
                np.isfinite(disp_l)
                & (disp_l > min_disp)
                & (disp_l < float(n_disp))
                & in_x
                & (disp_r_matched > 0.0)
                & (lr_err <= lr_tolerance)
            )
    return disp_l, valid_lr, lr_err, yy, xr_clamped


@dataclass
class CameraParameters:
    """Intrinsic and extrinsic camera parameters in object-local mm coordinates (F-007)."""

    k_matrix: _AnyArray  # 3x3
    dist_coeffs: _AnyArray  # 4, 5, or 8
    r_mat: _AnyArray = field(
        default_factory=lambda: np.eye(3, dtype=np.float64)
    )  # World to Camera
    t_vec: _AnyArray = field(
        default_factory=lambda: np.zeros((3, 1), dtype=np.float64)
    )  # World to Camera
    image_size: tuple[int, int] = (1920, 1080)  # (width, height)
    units: str = "mm"  # Explicit metric units ("mm", "cm", "m")
    frame_id: str = "object_local_mm"
    calibration_id: str | None = None

    def normalized_to_mm(self) -> CameraParameters:
        """Return copy with translation scaled cleanly to canonical mm."""
        unit = str(self.units).lower().strip()
        if unit not in _UNIT_TO_MM:
            raise ValueError(f"UNSUPPORTED_CAMERA_UNITS: {self.units!r}")
        scale = _UNIT_TO_MM[unit]
        r_arr = np.asarray(self.r_mat, dtype=np.float64)
        t_arr = np.asarray(self.t_vec, dtype=np.float64).reshape(3, 1) * scale
        k_arr = np.asarray(self.k_matrix, dtype=np.float64)
        d_arr = np.asarray(self.dist_coeffs, dtype=np.float64)
        return CameraParameters(
            k_matrix=k_arr,
            dist_coeffs=d_arr,
            r_mat=r_arr,
            t_vec=t_arr,
            image_size=self.image_size,
            units="mm",
            frame_id="object_local_mm",
            calibration_id=self.calibration_id,
        )

    @property
    def projection_matrix(self) -> _AnyArray:
        """3x4 projection matrix P = K [R | t] in camera's unit space."""
        rt = np.hstack([self.r_mat, self.t_vec.reshape(3, 1)])
        return np.asarray(self.k_matrix @ rt)

    @property
    def camera_center(self) -> _AnyArray:
        """3D camera optical center in world coordinates C = -R^T * t."""
        return -self.r_mat.T @ self.t_vec.reshape(3)


@dataclass
class PhotogrammetryResult:
    """Output of photogrammetry and triangulation processing."""

    points_3d: np.ndarray  # (N, 3) in mm
    colors: np.ndarray | None = None  # (N, 3) uint8
    confidence: np.ndarray | None = None  # (N,) float [0, 1]
    reprojection_errors: np.ndarray | None = None  # (N,) float pixels
    camera_poses: list[CameraParameters] = field(default_factory=list)
    visual_hull_voxels: np.ndarray | None = None  # (M, 3) volumetric constraint points
    status: str = "SUCCESS"
    diagnostics: dict[str, Any] = field(default_factory=dict)


def _fundamental_from_cameras(
    cam1: CameraParameters, cam2: CameraParameters
) -> np.ndarray | None:
    """Compute ground-truth Fundamental matrix F from calibrated camera poses."""
    r_rel = cam2.r_mat @ cam1.r_mat.T
    t_rel = cam2.t_vec.reshape(3) - r_rel @ cam1.t_vec.reshape(3)
    t_norm = float(np.linalg.norm(t_rel))
    if t_norm < 1e-6:
        return None
    tx = np.array(
        [
            [0.0, -t_rel[2], t_rel[1]],
            [t_rel[2], 0.0, -t_rel[0]],
            [-t_rel[1], t_rel[0], 0.0],
        ],
        dtype=np.float64,
    )
    essential = tx @ r_rel
    k1_inv = np.linalg.inv(cam1.k_matrix)
    k2_inv_t = np.linalg.inv(cam2.k_matrix).T
    return np.asarray(k2_inv_t @ essential @ k1_inv)


class PhotogrammetryEngine:
    """Deterministic, local photogrammetry and multi-view geometry suite."""

    def __init__(self) -> None:
        self._sift = None
        self._orb = None

    def _ensure_detectors(self) -> None:
        cv2 = _require_cv2()
        if self._orb is None:
            try:
                self._sift = cv2.SIFT_create(nfeatures=2000)
            except Exception:
                self._sift = None
            self._orb = cv2.ORB_create(nfeatures=2000)

    def extract_features(self, image_bgr: np.ndarray) -> tuple[Any, np.ndarray]:
        """Extract keypoints and descriptors from an image."""
        cv2 = _require_cv2()
        self._ensure_detectors()
        gray = (
            cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
            if image_bgr.ndim == 3
            else image_bgr
        )
        if self._sift is not None:
            kp, desc = self._sift.detectAndCompute(gray, None)
            if desc is not None and len(desc) > 0:
                return kp, desc
        assert self._orb is not None
        return self._orb.detectAndCompute(gray, None)

    def match_features(
        self, desc1: np.ndarray, desc2: np.ndarray, ratio_thresh: float = 0.75
    ) -> list[Any]:
        """Match feature descriptors using bidirectional ratio test (B-01)."""
        cv2 = _require_cv2()
        if desc1 is None or desc2 is None or len(desc1) == 0 or len(desc2) == 0:
            return []

        norm_type = cv2.NORM_L2 if desc1.dtype == np.float32 else cv2.NORM_HAMMING
        bf = cv2.BFMatcher(norm_type)
        try:
            knn_12 = bf.knnMatch(desc1, desc2, k=2)
            knn_21 = bf.knnMatch(desc2, desc1, k=2)
        except Exception:
            return []

        reverse_best: dict[int, int] = {}
        for m_n in knn_21:
            if len(m_n) == 2 and m_n[0].distance < ratio_thresh * m_n[1].distance:
                reverse_best[m_n[0].queryIdx] = m_n[0].trainIdx

        good_matches: list[Any] = []
        for m_n in knn_12:
            if len(m_n) == 2:
                m, n = m_n
                if m.distance < ratio_thresh * n.distance:
                    if not reverse_best or reverse_best.get(m.trainIdx) == m.queryIdx:
                        good_matches.append(m)
        return good_matches

    def estimate_camera_pose_pnp(
        self,
        points_3d: np.ndarray,
        points_2d: np.ndarray,
        k_matrix: np.ndarray,
        dist_coeffs: np.ndarray | None = None,
    ) -> tuple[bool, np.ndarray, np.ndarray, float]:
        """Estimate camera pose from 3D-2D correspondences using PnP RANSAC (A-08)."""
        cv2 = _require_cv2()
        if len(points_3d) < 6 or len(points_3d) != len(points_2d):
            return False, np.eye(3), np.zeros((3, 1)), float("inf")

        if dist_coeffs is None:
            dist_coeffs = np.zeros(5, dtype=np.float64)

        pts_3d = np.ascontiguousarray(points_3d, dtype=np.float64)
        pts_2d = np.ascontiguousarray(points_2d, dtype=np.float64)
        k_mat = np.ascontiguousarray(k_matrix, dtype=np.float64)
        dist = np.ascontiguousarray(dist_coeffs, dtype=np.float64)
        if not (
            np.isfinite(pts_3d).all()
            and np.isfinite(pts_2d).all()
            and np.isfinite(k_mat).all()
        ):
            return False, np.eye(3), np.zeros((3, 1)), float("inf")

        success, rvec, tvec, inliers = cv2.solvePnPRansac(
            pts_3d,
            pts_2d,
            k_mat,
            dist,
            reprojectionError=3.0,
            iterationsCount=1000,
            confidence=0.99,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )

        if not success or inliers is None or len(inliers) < 6:
            return False, np.eye(3), np.zeros((3, 1)), float("inf")

        r_mat, _ = cv2.Rodrigues(rvec)
        proj_2d, _ = cv2.projectPoints(
            pts_3d[inliers.flatten()], rvec, tvec, k_mat, dist
        )
        errors = np.linalg.norm(
            pts_2d[inliers.flatten()] - proj_2d.reshape(-1, 2), axis=1
        )
        mean_error = float(np.mean(errors))

        return True, r_mat, tvec, mean_error

    def reconstruct_unposed_multiview(
        self,
        images_bgr: list[np.ndarray],
        k_matrix: np.ndarray,
        dist_coeffs: np.ndarray | None = None,
        min_inliers: int = 12,
    ) -> PhotogrammetryResult:
        """Automatic SfM (E-matrix pose recovery + PnP chaining + scipy Bundle Adjustment) on unposed images (F-047, A-08..A-11)."""
        cv2 = _require_cv2()
        import scipy.optimize

        if len(images_bgr) < 2:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "AT_LEAST_TWO_IMAGES_REQUIRED"},
            )
        k_mat = np.asarray(k_matrix, dtype=np.float64)
        dist = (
            np.zeros(5, dtype=np.float64)
            if dist_coeffs is None
            else np.asarray(dist_coeffs, dtype=np.float64)
        )
        if not (
            k_mat.shape == (3, 3)
            and np.isfinite(k_mat).all()
            and k_mat[0, 0] > 0
            and k_mat[1, 1] > 0
        ):
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "INVALID_K_MATRIX"},
            )

        # 1. Extract keypoints & descriptors for all views
        feats = [self.extract_features(img) for img in images_bgr]
        n_views = len(images_bgr)

        # 2. Find best initial view pair with sufficient Essential matrix inliers
        best_pair: tuple[int, int] | None = None
        best_score = -1
        best_init: (
            tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[Any]] | None
        ) = None
        for i in range(n_views):
            for j in range(i + 1, n_views):
                matches = self.match_features(feats[i][1], feats[j][1])
                if len(matches) < max(8, min_inliers):
                    continue
                pts1 = np.array(
                    [feats[i][0][m.queryIdx].pt for m in matches], dtype=np.float64
                )
                pts2 = np.array(
                    [feats[j][0][m.trainIdx].pt for m in matches], dtype=np.float64
                )
                u1 = cv2.undistortPoints(
                    pts1.reshape(-1, 1, 2), k_mat, dist, P=k_mat
                ).reshape(-1, 2)
                u2 = cv2.undistortPoints(
                    pts2.reshape(-1, 1, 2), k_mat, dist, P=k_mat
                ).reshape(-1, 2)
                e_mat, mask_e = cv2.findEssentialMat(
                    u1, u2, k_mat, method=cv2.RANSAC, prob=0.999, threshold=2.0
                )
                if e_mat is None or mask_e is None:
                    continue
                n_in, r_rel, t_rel, pose_mask = cv2.recoverPose(
                    e_mat, u1, u2, k_mat, mask=mask_e
                )
                if int(n_in) >= min_inliers and int(n_in) > best_score:
                    best_score = int(n_in)
                    best_pair = (i, j)
                    best_init = (
                        r_rel,
                        t_rel,
                        u1,
                        u2,
                        [
                            m
                            for k, m in enumerate(matches)
                            if int(pose_mask.ravel()[k]) > 0
                        ],
                    )

        if best_pair is None or best_init is None:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "SFM_NO_VALID_INITIAL_PAIR"},
            )

        i0, i1 = best_pair
        r_rel, t_rel, _u1_all, _u2_all, inlier_matches = best_init
        # Set camera i0 as reference world gauge (R=I, t=0), camera i1 at recovered pose
        cam_poses: dict[int, tuple[np.ndarray, np.ndarray]] = {
            i0: (np.eye(3, dtype=np.float64), np.zeros((3, 1), dtype=np.float64)),
            i1: (
                np.asarray(r_rel, dtype=np.float64),
                np.asarray(t_rel, dtype=np.float64).reshape(3, 1),
            ),
        }

        # Triangulate initial landmarks & track keypoint -> landmark_id map: {(view_idx, kp_idx): pt_id}
        p0 = k_mat @ np.hstack(cam_poses[i0])
        p1 = k_mat @ np.hstack(cam_poses[i1])
        pts_i0 = np.array(
            [feats[i0][0][m.queryIdx].pt for m in inlier_matches], dtype=np.float64
        )
        pts_i1 = np.array(
            [feats[i1][0][m.trainIdx].pt for m in inlier_matches], dtype=np.float64
        )
        ui0 = cv2.undistortPoints(
            pts_i0.reshape(-1, 1, 2), k_mat, dist, P=k_mat
        ).reshape(-1, 2)
        ui1 = cv2.undistortPoints(
            pts_i1.reshape(-1, 1, 2), k_mat, dist, P=k_mat
        ).reshape(-1, 2)
        hom4 = cv2.triangulatePoints(p0, p1, ui0.T, ui1.T)
        valid_h = np.isfinite(hom4[3]) & (np.abs(hom4[3]) > 1e-6)
        landmarks: list[np.ndarray] = []
        kp_to_lm: dict[tuple[int, int], int] = {}
        observations_ba: list[
            tuple[int, int, np.ndarray]
        ] = []  # (view_idx, lm_id, uv_px)

        for idx_m, m in enumerate(inlier_matches):
            if not valid_h[idx_m]:
                continue
            xyz = (hom4[:3, idx_m] / hom4[3, idx_m]).astype(np.float64)
            z0 = float((cam_poses[i0][0] @ xyz + cam_poses[i0][1].ravel())[2])
            z1 = float((cam_poses[i1][0] @ xyz + cam_poses[i1][1].ravel())[2])
            if z0 <= 0.1 or z1 <= 0.1 or float(np.linalg.norm(xyz)) > 1e4:
                continue
            lm_id = len(landmarks)
            landmarks.append(xyz)
            kp_to_lm[(i0, m.queryIdx)] = lm_id
            kp_to_lm[(i1, m.trainIdx)] = lm_id
            observations_ba.append((i0, lm_id, ui0[idx_m]))
            observations_ba.append((i1, lm_id, ui1[idx_m]))

        if len(landmarks) < 8:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "SFM_INSUFFICIENT_LANDMARKS"},
            )

        # 3. Incremental PnP + triangulation for all remaining views
        unregistered = [v for v in range(n_views) if v not in cam_poses]
        for v in unregistered:
            pts3d_pnp: list[np.ndarray] = []
            pts2d_pnp: list[np.ndarray] = []
            kp_indices_v: list[int] = []
            seen_lm_for_v: set[int] = set()
            for reg_v in list(cam_poses.keys()):
                ms = self.match_features(feats[reg_v][1], feats[v][1])
                for m in ms:
                    mapped_lm_id = kp_to_lm.get((reg_v, m.queryIdx))
                    if mapped_lm_id is not None and mapped_lm_id not in seen_lm_for_v:
                        uv_raw = np.array(
                            [feats[v][0][m.trainIdx].pt], dtype=np.float64
                        )
                        uv_u = cv2.undistortPoints(
                            uv_raw.reshape(-1, 1, 2), k_mat, dist, P=k_mat
                        ).reshape(2)
                        pts3d_pnp.append(landmarks[mapped_lm_id])
                        pts2d_pnp.append(uv_u)
                        kp_indices_v.append(m.trainIdx)
                        seen_lm_for_v.add(mapped_lm_id)
            if len(pts3d_pnp) < 6:
                continue
            ok_pnp, r_v, t_v, err_v = self.estimate_camera_pose_pnp(
                np.array(pts3d_pnp, dtype=np.float64),
                np.array(pts2d_pnp, dtype=np.float64),
                k_mat,
                np.zeros(5, dtype=np.float64),
            )
            if not ok_pnp or err_v > 6.0:
                continue
            cam_poses[v] = (r_v, t_v.reshape(3, 1))
            for k_idx, uv_pt, p3_ref in zip(kp_indices_v, pts2d_pnp, pts3d_pnp):
                existing_lm_id = kp_to_lm.get((v, k_idx))
                if existing_lm_id is None:
                    dists_lm = np.linalg.norm(np.array(landmarks) - p3_ref, axis=1)
                    existing_lm_id = int(np.argmin(dists_lm))
                    kp_to_lm[(v, k_idx)] = existing_lm_id
                observations_ba.append((v, existing_lm_id, uv_pt))

        # 4. Joint scipy Bundle Adjustment over non-anchor cameras + 3D landmarks (F-047)
        ordered_views = sorted(cam_poses.keys())
        free_views = [v for v in ordered_views if v != i0]
        v_to_slot = {v: idx for idx, v in enumerate(free_views)}
        n_free = len(free_views)
        n_pts = len(landmarks)

        cam_params0 = np.zeros((n_free, 6), dtype=np.float64)
        for v, slot in v_to_slot.items():
            rv, _ = cv2.Rodrigues(cam_poses[v][0])
            cam_params0[slot, :3] = rv.ravel()
            cam_params0[slot, 3:] = cam_poses[v][1].ravel()
        pts0 = np.array(landmarks, dtype=np.float64)
        x0 = np.concatenate([cam_params0.ravel(), pts0.ravel()])

        obs_v = np.array([v for v, _, _ in observations_ba], dtype=np.int32)
        obs_l = np.array([l for _, l, _ in observations_ba], dtype=np.int32)
        obs_uv = np.array([uv for _, _, uv in observations_ba], dtype=np.float64)
        obs_camera_slots = np.array([v_to_slot.get(int(v), -1) for v in obs_v], dtype=np.int64)
        fx, fy, cx, cy = k_mat[0, 0], k_mat[1, 1], k_mat[0, 2], k_mat[1, 2]
        r_anchor, t_anchor = cam_poses[i0][0], cam_poses[i0][1].ravel()

        def _rodrigues_batch(rvecs: np.ndarray) -> np.ndarray:
            theta = np.linalg.norm(rvecs, axis=1, keepdims=True)
            small = theta[:, 0] < 1e-8
            k_vec = np.divide(rvecs, np.where(theta < 1e-12, 1.0, theta))
            kx, ky, kz = k_vec[:, 0], k_vec[:, 1], k_vec[:, 2]
            zero = np.zeros_like(kx)
            K = np.stack(
                [
                    np.stack([zero, -kz, ky], axis=1),
                    np.stack([kz, zero, -kx], axis=1),
                    np.stack([-ky, kx, zero], axis=1),
                ],
                axis=1,
            )
            cos_t = np.cos(theta)[:, :, None]
            sin_t = np.sin(theta)[:, :, None]
            eye = np.broadcast_to(np.eye(3, dtype=np.float64), (len(rvecs), 3, 3))
            R = eye + sin_t * K + (1.0 - cos_t) * (K @ K)
            if np.any(small):
                R[small] = eye[small]
            return np.asarray(R, dtype=np.float64)

        def _ba_residuals(vec: np.ndarray) -> np.ndarray:
            cp = (
                vec[: n_free * 6].reshape(n_free, 6) if n_free > 0 else np.zeros((0, 6))
            )
            p3 = vec[n_free * 6 :].reshape(n_pts, 3)
            r_all = {i0: r_anchor}
            t_all = {i0: t_anchor}
            if n_free > 0:
                r_mats = _rodrigues_batch(cp[:, :3])
                for v, sl in v_to_slot.items():
                    r_all[v] = r_mats[sl]
                    t_all[v] = cp[sl, 3:]
            res = np.empty((len(obs_uv), 2), dtype=np.float64)
            for v in ordered_views:
                mask = obs_v == v
                if not np.any(mask):
                    continue
                xyz_v = p3[obs_l[mask]]
                cam_xyz = (r_all[v] @ xyz_v.T).T + t_all[v]
                zc = np.where(np.abs(cam_xyz[:, 2]) > 1e-4, cam_xyz[:, 2], 1e-4)
                u_p = fx * (cam_xyz[:, 0] / zc) + cx
                v_p = fy * (cam_xyz[:, 1] / zc) + cy
                res[mask, 0] = u_p - obs_uv[mask, 0]
                res[mask, 1] = v_p - obs_uv[mask, 1]
            return res.ravel()

        err_before = float(np.sqrt(np.mean(_ba_residuals(x0) ** 2)))
        opt = scipy.optimize.least_squares(
            _ba_residuals, x0,
            jac=lambda x: _grouped_bundle_jacobian(_ba_residuals, x, obs_camera_slots, obs_l, n_free),
            method="trf", loss="huber", f_scale=2.0, max_nfev=60
        )
        err_after = float(np.sqrt(np.mean(opt.fun**2)))

        cp_opt = (
            opt.x[: n_free * 6].reshape(n_free, 6) if n_free > 0 else np.zeros((0, 6))
        )
        pts_opt = opt.x[n_free * 6 :].reshape(n_pts, 3).astype(np.float32)

        recovered_cams: list[CameraParameters] = []
        h_img, w_img = images_bgr[0].shape[:2]
        for v in ordered_views:
            if v == i0:
                rm, tv = r_anchor, t_anchor.reshape(3, 1)
            else:
                sl = v_to_slot[v]
                rm, _ = cv2.Rodrigues(cp_opt[sl, :3])
                tv = cp_opt[sl, 3:].reshape(3, 1)
            recovered_cams.append(
                CameraParameters(
                    k_matrix=k_mat,
                    dist_coeffs=dist,
                    r_mat=rm,
                    t_vec=tv,
                    image_size=(w_img, h_img),
                    units="mm",
                    frame_id="sfm_up_to_scale",
                )
            )

        return PhotogrammetryResult(
            points_3d=pts_opt,
            confidence=np.full(
                len(pts_opt),
                float(np.clip(1.0 - err_after / 5.0, 0.2, 0.95)),
                dtype=np.float32,
            ),
            camera_poses=recovered_cams,
            status="SUCCESS" if err_after < 5.0 else "PARTIAL",
            diagnostics={
                "algorithm": "AUTO_SFM_PNP_SCIPY_BA",
                "bundle_adjusted": True,
                "recovered_camera_count": len(recovered_cams),
                "landmark_count": len(pts_opt),
                "reprojection_error_before_px": err_before,
                "reprojection_error_after_px": err_after,
                "scale_status": "UP_TO_SCALE",
            },
        )

    def triangulate_stereo_views(
        self,
        img1: np.ndarray,
        img2: np.ndarray,
        cam1: CameraParameters,
        cam2: CameraParameters,
        mask1: np.ndarray | None = None,
        mask2: np.ndarray | None = None,
        max_reprojection_px: float = 3.0,
        min_parallax_deg: float = 0.5,
    ) -> PhotogrammetryResult:
        """Triangulate 3D points with undistortion, known epipolar check, parallax & reprojection filter (A-09, F-048)."""
        cv2 = _require_cv2()
        c1 = cam1.normalized_to_mm()
        c2 = cam2.normalized_to_mm()

        baseline_mm = float(np.linalg.norm(c2.camera_center - c1.camera_center))
        if baseline_mm < 1.0:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={
                    "reason": "ZERO_OR_DEGENERATE_BASELINE",
                    "baseline_mm": baseline_mm,
                },
            )

        kp1, desc1 = self.extract_features(img1)
        kp2, desc2 = self.extract_features(img2)

        matches = self.match_features(desc1, desc2)
        if len(matches) < 8:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={
                    "reason": "INSUFFICIENT_CORRESPONDENCES",
                    "matches_found": len(matches),
                },
            )

        raw_pts1 = np.asarray([kp1[m.queryIdx].pt for m in matches], dtype=np.float64)
        raw_pts2 = np.asarray([kp2[m.trainIdx].pt for m in matches], dtype=np.float64)

        # Filter by optional foreground masks BEFORE triangulation
        if mask1 is not None or mask2 is not None:
            keep_mask = np.ones(len(raw_pts1), dtype=bool)
            if mask1 is not None:
                h1, w1 = mask1.shape[:2]
                u1 = np.clip(np.round(raw_pts1[:, 0]).astype(int), 0, w1 - 1)
                v1 = np.clip(np.round(raw_pts1[:, 1]).astype(int), 0, h1 - 1)
                keep_mask &= mask1[v1, u1] > 127
            if mask2 is not None:
                h2, w2 = mask2.shape[:2]
                u2 = np.clip(np.round(raw_pts2[:, 0]).astype(int), 0, w2 - 1)
                v2 = np.clip(np.round(raw_pts2[:, 1]).astype(int), 0, h2 - 1)
                keep_mask &= mask2[v2, u2] > 127
            raw_pts1 = raw_pts1[keep_mask]
            raw_pts2 = raw_pts2[keep_mask]
            if len(raw_pts1) < 8:
                return PhotogrammetryResult(
                    points_3d=np.zeros((0, 3), dtype=np.float32),
                    status="FAILED",
                    diagnostics={"reason": "INSUFFICIENT_MASKED_CORRESPONDENCES"},
                )

        # Undistort pixels before epipolar test and triangulation (F-048)
        und1 = cv2.undistortPoints(
            raw_pts1.reshape(-1, 1, 2), c1.k_matrix, c1.dist_coeffs, P=c1.k_matrix
        ).reshape(-1, 2)
        und2 = cv2.undistortPoints(
            raw_pts2.reshape(-1, 1, 2), c2.k_matrix, c2.dist_coeffs, P=c2.k_matrix
        ).reshape(-1, 2)

        # Epipolar consistency check against known calibrated F matrix if poses differ
        f_known = _fundamental_from_cameras(c1, c2)
        if f_known is not None:
            pts1_h = np.hstack([und1, np.ones((len(und1), 1))])
            pts2_h = np.hstack([und2, np.ones((len(und2), 1))])
            epiline2 = (f_known @ pts1_h.T).T
            denom2 = np.sqrt(epiline2[:, 0] ** 2 + epiline2[:, 1] ** 2) + 1e-9
            sampson_dist = np.abs(np.sum(pts2_h * epiline2, axis=1)) / denom2
            epi_ok = sampson_dist <= max_reprojection_px * 2.0
            und1 = und1[epi_ok]
            und2 = und2[epi_ok]
            raw_pts1 = raw_pts1[epi_ok]
            if len(und1) < 8:
                return PhotogrammetryResult(
                    points_3d=np.zeros((0, 3), dtype=np.float32),
                    status="FAILED",
                    diagnostics={"reason": "KNOWN_EPIPOLAR_CHECK_FAILED"},
                )

        f_mat, inliers = cv2.findFundamentalMat(und1, und2, cv2.FM_RANSAC, 2.0, 0.99)
        if inliers is None or inliers.sum() < 8:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "RANSAC_EPIPOLAR_FAILED"},
            )

        inlier_mask = inliers.ravel() == 1
        und1 = und1[inlier_mask]
        und2 = und2[inlier_mask]
        raw_pts1 = raw_pts1[inlier_mask]

        p1 = c1.projection_matrix
        p2 = c2.projection_matrix
        pts4d_hom = cv2.triangulatePoints(p1, p2, und1.T, und2.T)
        w_hom = pts4d_hom[3]
        valid_w = np.isfinite(w_hom) & (np.abs(w_hom) > 1e-6)
        if not np.any(valid_w):
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "DEGENERATE_HOMOGENEOUS_POINTS"},
            )

        pts3d = (pts4d_hom[:3, valid_w] / w_hom[valid_w]).T
        und1 = und1[valid_w]
        und2 = und2[valid_w]
        raw_pts1 = raw_pts1[valid_w]

        # Cheirality & minimum depth check (in mm)
        c1_cam = c1.r_mat @ pts3d.T + c1.t_vec.reshape(3, 1)
        c2_cam = c2.r_mat @ pts3d.T + c2.t_vec.reshape(3, 1)
        valid_depth = (
            (c1_cam[2, :] > 10.0)
            & (c2_cam[2, :] > 10.0)
            & np.isfinite(pts3d).all(axis=1)
        )

        # Parallax angle check
        center1 = c1.camera_center
        center2 = c2.camera_center
        ray1 = pts3d - center1
        ray2 = pts3d - center2
        n1 = np.linalg.norm(ray1, axis=1, keepdims=True) + 1e-9
        n2 = np.linalg.norm(ray2, axis=1, keepdims=True) + 1e-9
        cos_par = np.clip(np.sum((ray1 / n1) * (ray2 / n2), axis=1), -1.0, 1.0)
        parallax_deg = np.degrees(np.arccos(cos_par))
        valid_par = valid_depth & (parallax_deg >= min_parallax_deg)

        # Reprojection error on BOTH cameras against undistorted points
        rvec1, _ = cv2.Rodrigues(c1.r_mat)
        rvec2, _ = cv2.Rodrigues(c2.r_mat)
        zero_dist = np.zeros(5, dtype=np.float64)
        proj1, _ = cv2.projectPoints(pts3d, rvec1, c1.t_vec, c1.k_matrix, zero_dist)
        proj2, _ = cv2.projectPoints(pts3d, rvec2, c2.t_vec, c2.k_matrix, zero_dist)
        err1 = np.linalg.norm(und1 - proj1.reshape(-1, 2), axis=1)
        err2 = np.linalg.norm(und2 - proj2.reshape(-1, 2), axis=1)
        mean_err_pt = 0.5 * (err1 + err2)
        valid_final = (
            valid_par & (err1 <= max_reprojection_px) & (err2 <= max_reprojection_px)
        )

        pts3d_ok = pts3d[valid_final].astype(np.float32)
        raw1_ok = raw_pts1[valid_final]
        errs_ok = mean_err_pt[valid_final].astype(np.float32)
        par_ok = parallax_deg[valid_final]

        if len(pts3d_ok) == 0:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "REPROJECTION_OR_PARALLAX_FILTER_EMPTY"},
            )

        h, w = img1.shape[:2]
        colors: list[np.ndarray | list[int]] = []
        is_color = img1.ndim == 3 and img1.shape[2] >= 3
        for x, y in raw1_ok:
            ix, iy = int(round(x)), int(round(y))
            if 0 <= ix < w and 0 <= iy < h:
                if is_color:
                    colors.append(img1[iy, ix, :3][::-1])
                else:
                    g_val = int(img1[iy, ix])
                    colors.append([g_val, g_val, g_val])
            else:
                colors.append([128, 128, 128])
        colors_arr = np.array(colors, dtype=np.uint8)

        # Calibrated per-point confidence from reprojection error & parallax
        err_score = np.exp(-errs_ok / max(max_reprojection_px, 0.5))
        par_score = np.clip(par_ok / 15.0, 0.1, 1.0)
        confidence = np.clip(err_score * par_score, 0.05, 0.99).astype(np.float32)

        return PhotogrammetryResult(
            points_3d=pts3d_ok,
            colors=colors_arr,
            confidence=confidence,
            reprojection_errors=errs_ok,
            camera_poses=[c1, c2],
            status="SUCCESS",
            diagnostics={
                "triangulated_count": len(pts3d_ok),
                "mean_reprojection_px": float(np.mean(errs_ok)),
                "baseline_mm": baseline_mm,
            },
        )

    def triangulate_dense_stereo_views(
        self,
        img1: np.ndarray,
        img2: np.ndarray,
        cam1: CameraParameters,
        cam2: CameraParameters,
        num_disparities: int = 64,
        block_size: int = 7,
        mask1: np.ndarray | None = None,
        mask2: np.ndarray | None = None,
        max_points: int = 50_000,
    ) -> PhotogrammetryResult:
        """Compute dense 3D cloud via StereoSGBM with rectified masks, LR check, and ceil cap (F-049)."""
        cv2 = _require_cv2()
        c1 = cam1.normalized_to_mm()
        c2 = cam2.normalized_to_mm()

        h, w = img1.shape[:2]
        img_size = (w, h)
        r_rel = c2.r_mat @ c1.r_mat.T
        t_rel = c2.t_vec.reshape(3, 1) - r_rel @ c1.t_vec.reshape(3, 1)
        baseline_mm = float(np.linalg.norm(t_rel))
        if baseline_mm < 1.0:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "ZERO_OR_DEGENERATE_BASELINE"},
            )

        try:
            r1, r2, p1, p2, q_mat, _, _ = cv2.stereoRectify(
                c1.k_matrix,
                c1.dist_coeffs,
                c2.k_matrix,
                c2.dist_coeffs,
                img_size,
                r_rel,
                t_rel,
                flags=cv2.CALIB_ZERO_DISPARITY,
                alpha=0.0,
            )

            map1x, map1y = cv2.initUndistortRectifyMap(
                c1.k_matrix, c1.dist_coeffs, r1, p1, img_size, cv2.CV_32FC1
            )
            map2x, map2y = cv2.initUndistortRectifyMap(
                c2.k_matrix, c2.dist_coeffs, r2, p2, img_size, cv2.CV_32FC1
            )

            rect1 = cv2.remap(img1, map1x, map1y, cv2.INTER_LINEAR)
            rect2 = cv2.remap(img2, map2x, map2y, cv2.INTER_LINEAR)

            gray1 = (
                cv2.cvtColor(rect1, cv2.COLOR_BGR2GRAY) if rect1.ndim == 3 else rect1
            )
            gray2 = (
                cv2.cvtColor(rect2, cv2.COLOR_BGR2GRAY) if rect2.ndim == 3 else rect2
            )

            rect_mask1 = (
                cv2.remap(mask1, map1x, map1y, cv2.INTER_NEAREST) > 127
                if mask1 is not None
                else None
            )
            rect_mask2 = (
                cv2.remap(mask2, map2x, map2y, cv2.INTER_NEAREST) > 127
                if mask2 is not None
                else None
            )

            disp_l, valid_disp_mask, lr_err, yy, xr_clamped = (
                compute_stereo_disparity_with_lr_check(
                    gray1,
                    gray2,
                    num_disparities=num_disparities,
                    block_size=block_size,
                    lr_tolerance=2.0,
                    min_disp=1.0,
                )
            )
            if rect_mask1 is not None:
                valid_disp_mask &= rect_mask1
            if rect_mask2 is not None:
                valid_disp_mask &= rect_mask2[yy, xr_clamped]

            if not valid_disp_mask.any():
                return self.triangulate_stereo_views(
                    img1, img2, c1, c2, mask1=mask1, mask2=mask2
                )

            pts_3d_cam = cv2.reprojectImageTo3D(disp_l, q_mat)
            z_cam = pts_3d_cam[:, :, 2]
            valid_mask = (
                valid_disp_mask
                & np.isfinite(pts_3d_cam).all(axis=2)
                & (z_cam > 50.0)
                & (z_cam < 5000.0)
            )

            valid_cam_pts = pts_3d_cam[valid_mask]
            if len(valid_cam_pts) == 0:
                return self.triangulate_stereo_views(
                    img1, img2, c1, c2, mask1=mask1, mask2=mask2
                )

            # Strict ceil cap so point count never exceeds max_points (F-049)
            cap = max(1, int(max_points))
            valid_flat = np.where(valid_mask.ravel())[0]
            if len(valid_cam_pts) > cap:
                stride = int(math.ceil(len(valid_cam_pts) / float(cap)))
                valid_cam_pts = valid_cam_pts[::stride][:cap]
                sampled_mask_indices = valid_flat[::stride][:cap]
            else:
                sampled_mask_indices = valid_flat

            pts_cam1 = (r1.T @ valid_cam_pts.T).T
            pts_world = (c1.r_mat.T @ (pts_cam1.T - c1.t_vec.reshape(3, 1))).T.astype(
                np.float32
            )

            if rect1.ndim == 3:
                colors = rect1.reshape(-1, 3)[sampled_mask_indices][:, ::-1]
            else:
                g = rect1.reshape(-1)[sampled_mask_indices]
                colors = np.column_stack([g, g, g])

            # Per-point confidence from LR consistency & disparity SNR
            grad_x = np.abs(cv2.Sobel(gray1, cv2.CV_32F, 1, 0, ksize=3)).ravel()[
                sampled_mask_indices
            ]
            lr_sampled = lr_err.ravel()[sampled_mask_indices]
            tex_conf = np.clip(grad_x / 40.0, 0.15, 1.0)
            lr_conf = np.clip(1.0 - lr_sampled / 2.5, 0.1, 1.0)
            confidence = np.clip(tex_conf * lr_conf, 0.05, 0.99).astype(np.float32)

            return PhotogrammetryResult(
                points_3d=pts_world,
                colors=colors.astype(np.uint8),
                confidence=confidence,
                camera_poses=[c1, c2],
                status="SUCCESS",
                diagnostics={
                    "dense": True,
                    "dense_point_count": len(pts_world),
                    "baseline_mm": baseline_mm,
                    "mean_lr_error_px": float(np.mean(lr_sampled)),
                },
            )
        except Exception as e:
            logger.warning(
                "Dense stereoscopy failed (%s), trying sparse triangulation", e
            )
            return self.triangulate_stereo_views(
                img1, img2, c1, c2, mask1=mask1, mask2=mask2
            )

    def extract_foreground_mask(
        self, image_bgr: np.ndarray, rect: tuple[int, int, int, int] | None = None
    ) -> np.ndarray:
        """Segment foreground object mask using GrabCut and contour analysis (A-10)."""
        cv2 = _require_cv2()
        h, w = image_bgr.shape[:2]
        mask = np.zeros((h, w), dtype=np.uint8)

        if rect is None:
            margin_x = max(1, int(w * 0.05))
            margin_y = max(1, int(h * 0.05))
            rect = (
                margin_x,
                margin_y,
                max(2, w - 2 * margin_x),
                max(2, h - 2 * margin_y),
            )

        bgd_model = np.zeros((1, 65), dtype=np.float64)
        fgd_model = np.zeros((1, 65), dtype=np.float64)

        try:
            if image_bgr.ndim == 2:
                img_use = cv2.cvtColor(image_bgr, cv2.COLOR_GRAY2BGR)
            else:
                img_use = image_bgr
            cv2.grabCut(
                img_use, mask, rect, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_RECT
            )
            binary_mask = np.where(
                (mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0
            ).astype(np.uint8)
        except Exception:
            gray = (
                cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
                if image_bgr.ndim == 3
                else image_bgr
            )
            _, binary_mask = cv2.threshold(
                gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
            )

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_OPEN, kernel)
        binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_CLOSE, kernel)
        return np.asarray(binary_mask)

    def compute_visual_hull(
        self,
        masks: list[np.ndarray],
        cameras: list[CameraParameters],
        bounds: tuple[tuple[float, float, float], tuple[float, float, float]],
        voxel_resolution_mm: float = 3.0,
        max_grid_voxels: int = 400_000,
    ) -> np.ndarray:
        """Compute strict volumetric visual hull constraint with bounded grid & distortion (F-050)."""
        cv2 = _require_cv2()
        if not masks or len(masks) != len(cameras) or voxel_resolution_mm <= 0:
            return np.zeros((0, 3), dtype=np.float32)

        min_b = np.asarray(bounds[0], dtype=np.float64)
        max_b = np.asarray(bounds[1], dtype=np.float64)
        if not (np.isfinite(min_b).all() and np.isfinite(max_b).all()):
            return np.zeros((0, 3), dtype=np.float32)
        ext = np.maximum(max_b - min_b, voxel_resolution_mm)

        # Compute bounded step BEFORE allocating any meshgrid (F-050)
        est_nx = max(1.0, ext[0] / voxel_resolution_mm)
        est_ny = max(1.0, ext[1] / voxel_resolution_mm)
        est_nz = max(1.0, ext[2] / voxel_resolution_mm)
        est_total = est_nx * est_ny * est_nz
        scale_up = max(1.0, (est_total / float(max(1, max_grid_voxels))) ** (1.0 / 3.0))
        step = float(voxel_resolution_mm * scale_up)

        xs = np.arange(min_b[0], max_b[0] + step * 0.5, step, dtype=np.float32)
        ys = np.arange(min_b[1], max_b[1] + step * 0.5, step, dtype=np.float32)
        zs = np.arange(min_b[2], max_b[2] + step * 0.5, step, dtype=np.float32)

        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        grid_pts = np.vstack([gx.ravel(), gy.ravel(), gz.ravel()]).T  # (N, 3) in mm
        if len(grid_pts) == 0:
            return np.zeros((0, 3), dtype=np.float32)

        cams_mm = [c.normalized_to_mm() for c in cameras]
        if len(grid_pts) >= _CUDA_VISUAL_HULL_MIN_GRID_POINTS and len(cams_mm) >= 2:
            cuda_hull = _compute_visual_hull_cuda(grid_pts, masks, cams_mm)
            if cuda_hull is not None:
                return cuda_hull

        in_view_count = np.zeros(len(grid_pts), dtype=np.int32)
        excluded = np.zeros(len(grid_pts), dtype=bool)
        for mask, cam in zip(masks, cams_mm):
            cam_pts = (cam.r_mat @ grid_pts.T + cam.t_vec.reshape(3, 1)).T
            in_front = cam_pts[:, 2] > 10.0
            if not in_front.any():
                continue

            rvec, _ = cv2.Rodrigues(cam.r_mat)
            subset = np.count_nonzero(in_front) * 4 < len(grid_pts) * 3
            points = grid_pts[in_front] if subset else grid_pts
            proj, _ = cv2.projectPoints(
                points.astype(np.float64),
                rvec,
                cam.t_vec,
                cam.k_matrix,
                cam.dist_coeffs,
            )
            if subset:
                proj_2d = np.full((len(grid_pts), 2), np.nan)
                proj_2d[in_front] = proj.reshape(-1, 2)
            else:
                proj_2d = proj.reshape(-1, 2)

            h, w = mask.shape[:2]
            in_view = (
                in_front
                & np.isfinite(proj_2d).all(axis=1)
                & (proj_2d[:, 0] >= 0)
                & (proj_2d[:, 0] < w - 0.5)
                & (proj_2d[:, 1] >= 0)
                & (proj_2d[:, 1] < h - 0.5)
            )
            if not in_view.any():
                continue

            iu = np.clip(np.round(proj_2d[in_view, 0]).astype(np.int32), 0, w - 1)
            iv = np.clip(np.round(proj_2d[in_view, 1]).astype(np.int32), 0, h - 1)
            fg = mask[iv, iu] > 127

            in_view_count[in_view] += 1
            # Strict known-free rule: ANY valid camera seeing background excludes the voxel!
            excluded_indices = np.where(in_view)[0][~fg]
            excluded[excluded_indices] = True

        required_views = min(2, len(cams_mm))
        hull_mask = (~excluded) & (in_view_count >= required_views)
        return grid_pts[hull_mask]

    def guided_depth_completion(
        self,
        image_rgb: np.ndarray,
        sparse_points_3d: np.ndarray,
        camera: CameraParameters,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Edge-aware joint bilateral depth completion preserving exact measured anchors (F-051)."""
        cv2 = _require_cv2()
        cam_mm = camera.normalized_to_mm()
        h, w = image_rgb.shape[:2]
        depth_map = np.zeros((h, w), dtype=np.float32)
        confidence_map = np.zeros((h, w), dtype=np.float32)

        if len(sparse_points_3d) == 0:
            return depth_map, confidence_map

        pts_cam = (cam_mm.r_mat @ sparse_points_3d.T + cam_mm.t_vec.reshape(3, 1)).T
        valid_z = pts_cam[:, 2] > 1.0
        pts_cam = pts_cam[valid_z]
        if len(pts_cam) == 0:
            return depth_map, confidence_map

        rvec, _ = cv2.Rodrigues(cam_mm.r_mat)
        pts_world_valid = sparse_points_3d[valid_z]
        proj, _ = cv2.projectPoints(
            pts_world_valid.astype(np.float64),
            rvec,
            cam_mm.t_vec,
            cam_mm.k_matrix,
            cam_mm.dist_coeffs,
        )
        uv = np.round(proj.reshape(-1, 2)).astype(np.int32)
        u, v = uv[:, 0], uv[:, 1]
        z = pts_cam[:, 2].astype(np.float32)

        in_bounds = (u >= 0) & (u < w) & (v >= 0) & (v < h)
        u, v, z = u[in_bounds], v[in_bounds], z[in_bounds]

        for px, py, pz in zip(u, v, z):
            if depth_map[py, px] == 0.0 or pz < depth_map[py, px]:
                depth_map[py, px] = pz

        anchor_mask = depth_map > 0.0
        if not anchor_mask.any():
            return depth_map, confidence_map

        gray = (
            cv2.cvtColor(image_rgb, cv2.COLOR_BGR2GRAY)
            if image_rgb.ndim == 3
            else image_rgb
        )
        gray_f = gray.astype(np.float32)

        # True RGB-guided joint bilateral inpainting within local window
        radius = 6
        sigma_s2 = 2.0 * (4.0**2)
        sigma_i2 = 2.0 * (12.0**2)
        num = np.zeros((h, w), dtype=np.float32)
        den = np.zeros((h, w), dtype=np.float32)

        anchor_depth = np.where(anchor_mask, depth_map, 0.0)
        anchor_float = anchor_mask.astype(np.float32)

        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                spatial_w = math.exp(-(dx * dx + dy * dy) / sigma_s2)
                shifted_d = np.roll(np.roll(anchor_depth, dy, axis=0), dx, axis=1)
                shifted_a = np.roll(np.roll(anchor_float, dy, axis=0), dx, axis=1)
                shifted_g = np.roll(np.roll(gray_f, dy, axis=0), dx, axis=1)
                # Zero out wrapped border effects
                if dy > 0:
                    shifted_a[:dy, :] = 0.0
                elif dy < 0:
                    shifted_a[dy:, :] = 0.0
                if dx > 0:
                    shifted_a[:, :dx] = 0.0
                elif dx < 0:
                    shifted_a[:, dx:] = 0.0

                range_w = np.exp(-((gray_f - shifted_g) ** 2) / sigma_i2)
                w_total = spatial_w * range_w * shifted_a
                num += w_total * shifted_d
                den += w_total

        completed_depth = np.where(den > 1e-6, num / np.maximum(den, 1e-6), 0.0).astype(
            np.float32
        )
        # Strictly restore exact measured anchor depths (F-051 anchor invariance!)
        completed_depth[anchor_mask] = depth_map[anchor_mask]

        # Confidence strictly 0 wherever completed depth is missing/invalid
        dist_transform = cv2.distanceTransform(
            (~anchor_mask).astype(np.uint8), cv2.DIST_L2, 5
        )
        max_valid_dist = float(radius * 2)
        raw_conf = np.clip(1.0 - (dist_transform / max_valid_dist), 0.0, 1.0).astype(
            np.float32
        )
        confidence_map = np.where(completed_depth > 0.0, raw_conf, 0.0).astype(
            np.float32
        )
        confidence_map[anchor_mask] = 1.0

        return completed_depth, confidence_map
