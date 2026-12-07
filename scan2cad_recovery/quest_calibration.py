"""Quest PCVR optical calibration, depth/background tuning, and ICP auto-snap.

Supports:
1. Lens distortion calibration (k1, k2, p1, p2, k3) and stereo baseline refinement.
2. Distance & background clipping (min/max depth, workspace envelope, desk plane cutoff).
3. Rigid Auto-Snap: closed-form PCA + Kabsch ICP alignment of CAD model to observed points.
4. Live Metrology Tolerance Heatmap (green-yellow-red deviation mapping).
"""

from __future__ import annotations

import json
import math
from typing import Any, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

DEFAULT_MIN_DEPTH_M: float = 0.15
DEFAULT_MAX_DEPTH_M: float = 1.20
DEFAULT_ENVELOPE_RADIUS_M: float = 0.35
DEFAULT_TOLERANCE_GREEN_MM: float = 0.20
DEFAULT_TOLERANCE_YELLOW_MM: float = 0.50


class EnvironmentFilter:
    """Configurable background and working distance envelope for Quest stereo."""

    def __init__(
        self,
        *,
        min_depth_m: float = DEFAULT_MIN_DEPTH_M,
        max_depth_m: float = DEFAULT_MAX_DEPTH_M,
        envelope_radius_m: float = DEFAULT_ENVELOPE_RADIUS_M,
        clip_table_plane: bool = True,
        table_plane_y_m: float = 0.0,
        filter_skin: bool = True,
        skin_dilation_px: int = 5,
    ) -> None:
        self.min_depth_m = max(0.05, float(min_depth_m))
        self.max_depth_m = min(5.0, max(self.min_depth_m + 0.1, float(max_depth_m)))
        self.envelope_radius_m = max(0.05, float(envelope_radius_m))
        self.clip_table_plane = bool(clip_table_plane)
        self.table_plane_y_m = float(table_plane_y_m)
        self.filter_skin = bool(filter_skin)
        self.skin_dilation_px = max(0, int(skin_dilation_px))

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_depth_m": round(self.min_depth_m, 4),
            "max_depth_m": round(self.max_depth_m, 4),
            "envelope_radius_m": round(self.envelope_radius_m, 4),
            "clip_table_plane": self.clip_table_plane,
            "table_plane_y_m": round(self.table_plane_y_m, 4),
            "filter_skin": self.filter_skin,
            "skin_dilation_px": self.skin_dilation_px,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> EnvironmentFilter:
        if not isinstance(data, dict):
            return cls()
        return cls(
            min_depth_m=data.get("min_depth_m", DEFAULT_MIN_DEPTH_M),
            max_depth_m=data.get("max_depth_m", DEFAULT_MAX_DEPTH_M),
            envelope_radius_m=data.get("envelope_radius_m", DEFAULT_ENVELOPE_RADIUS_M),
            clip_table_plane=data.get("clip_table_plane", True),
            table_plane_y_m=data.get("table_plane_y_m", 0.0),
            filter_skin=data.get("filter_skin", True),
            skin_dilation_px=data.get("skin_dilation_px", 5),
        )

    def filter_points(
        self,
        world_points: np.ndarray,
        camera_center: np.ndarray,
        object_center: np.ndarray | None = None,
    ) -> np.ndarray:
        """Filter out background room, out-of-range depth, and below-table points."""
        pts = np.asarray(world_points, dtype=np.float64)
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0:
            return np.zeros((0, 3), dtype=np.float64)

        cam = np.asarray(camera_center, dtype=np.float64).ravel()[:3]
        dist_to_cam = np.linalg.norm(pts - cam, axis=1)
        valid = (dist_to_cam >= self.min_depth_m) & (dist_to_cam <= self.max_depth_m)

        if object_center is not None:
            obj = np.asarray(object_center, dtype=np.float64).ravel()[:3]
            dist_to_obj = np.linalg.norm(pts - obj, axis=1)
            valid &= dist_to_obj <= self.envelope_radius_m

        if self.clip_table_plane:
            # Table plane horizontal clipping (y >= table_plane_y - 5mm threshold)
            valid &= pts[:, 1] >= (self.table_plane_y_m - 0.005)

        return np.asarray(pts[valid], dtype=np.float64)


class OpticalCalibration:
    """Lens parameters and distortion coefficients for stereo cameras."""

    def __init__(
        self,
        *,
        left_fx: float = 600.0,
        left_fy: float = 600.0,
        left_cx: float = 640.0,
        left_cy: float = 480.0,
        right_fx: float = 600.0,
        right_fy: float = 600.0,
        right_cx: float = 640.0,
        right_cy: float = 480.0,
        baseline_mm: float = 63.5,
        left_distortion: list[float] | None = None,
        right_distortion: list[float] | None = None,
        calibrated: bool = False,
    ) -> None:
        self.left_fx = float(left_fx)
        self.left_fy = float(left_fy)
        self.left_cx = float(left_cx)
        self.left_cy = float(left_cy)
        self.right_fx = float(right_fx)
        self.right_fy = float(right_fy)
        self.right_cx = float(right_cx)
        self.right_cy = float(right_cy)
        self.baseline_mm = float(baseline_mm)
        self.left_distortion = list(left_distortion or [0.0, 0.0, 0.0, 0.0, 0.0])
        self.right_distortion = list(right_distortion or [0.0, 0.0, 0.0, 0.0, 0.0])
        self.calibrated = bool(calibrated)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "scan2cad.quest.optical_calibration.v1",
            "calibrated": self.calibrated,
            "baseline_mm": round(self.baseline_mm, 3),
            "left": {
                "fx": round(self.left_fx, 3),
                "fy": round(self.left_fy, 3),
                "cx": round(self.left_cx, 3),
                "cy": round(self.left_cy, 3),
                "distortion": [round(x, 6) for x in self.left_distortion],
            },
            "right": {
                "fx": round(self.right_fx, 3),
                "fy": round(self.right_fy, 3),
                "cx": round(self.right_cx, 3),
                "cy": round(self.right_cy, 3),
                "distortion": [round(x, 6) for x in self.right_distortion],
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> OpticalCalibration:
        if not isinstance(data, dict):
            return cls()
        left = data.get("left", {})
        right = data.get("right", {})
        return cls(
            left_fx=left.get("fx", 600.0),
            left_fy=left.get("fy", 600.0),
            left_cx=left.get("cx", 640.0),
            left_cy=left.get("cy", 480.0),
            right_fx=right.get("fx", 600.0),
            right_fy=right.get("fy", 600.0),
            right_cx=right.get("cx", 640.0),
            right_cy=right.get("cy", 480.0),
            baseline_mm=data.get("baseline_mm", 63.5),
            left_distortion=left.get("distortion"),
            right_distortion=right.get("distortion"),
            calibrated=data.get("calibrated", False),
        )

    def get_camera_matrix(
        self, eye: str = "left", scale_x: float = 1.0, scale_y: float = 1.0
    ) -> np.ndarray:
        if eye == "left":
            fx, fy, cx, cy = self.left_fx, self.left_fy, self.left_cx, self.left_cy
        else:
            fx, fy, cx, cy = self.right_fx, self.right_fy, self.right_cx, self.right_cy
        return np.array(
            [
                [fx * scale_x, 0.0, cx * scale_x],
                [0.0, fy * scale_y, cy * scale_y],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    def get_distortion(self, eye: str = "left") -> np.ndarray:
        """Brown-Conrady coefficients [k1, k2, p1, p2, k3]."""
        d = self.left_distortion if eye == "left" else self.right_distortion
        arr = np.asarray(d, dtype=np.float64)
        if arr.size < 5:
            padded = np.zeros(5, dtype=np.float64)
            padded[: arr.size] = arr
            return padded
        return arr[:5]

    def undistort_image(self, image: np.ndarray, eye: str = "left") -> np.ndarray:
        """Rectify/undistort an image using Brown-Conrady coefficients."""
        try:
            import cv2
        except ImportError:
            return image
        h, w = image.shape[:2]
        cx_nominal = self.left_cx * 2 if eye == "left" else self.right_cx * 2
        cy_nominal = self.left_cy * 2 if eye == "left" else self.right_cy * 2
        sx = w / cx_nominal if cx_nominal > 0 else 1.0
        sy = h / cy_nominal if cy_nominal > 0 else 1.0
        K = self.get_camera_matrix(eye, scale_x=sx, scale_y=sy)
        dist = self.get_distortion(eye)
        if np.allclose(dist, 0):
            return image
        new_K, _ = cv2.getOptimalNewCameraMatrix(K, dist, (w, h), 1, (w, h))
        return cv2.undistort(image, K, dist, None, new_K)


def compute_rigid_auto_snap(
    observed_points_mm: ArrayLike,
    reference_points_mm: ArrayLike,
    *,
    max_iterations: int = 35,
    convergence_tol_mm: float = 0.005,
    max_inlier_dist_mm: float = 4.0,
    local_only: bool = False,
) -> dict[str, Any]:
    """Robust 6-DOF Auto-Snap aligning CAD reference to observed stereo points.

    Uses initial centroid + principal axis alignment followed by Iterative Closest
    Point (ICP) via Kabsch SVD algorithm.
    """
    obs = np.asarray(observed_points_mm, dtype=np.float64)
    ref = np.asarray(reference_points_mm, dtype=np.float64)

    if obs.ndim != 2 or obs.shape[1] != 3 or len(obs) < 4 or not np.isfinite(obs).all():
        return {
            "status": "AUTO_SNAP_INSUFFICIENT_OBSERVED_POINTS",
            "transform_matrix": np.eye(4).ravel().tolist(),
            "residual_rms_mm": None,
            "inlier_ratio": 0.0,
            "point_count": len(obs),
        }
    if ref.ndim != 2 or ref.shape[1] != 3 or len(ref) < 4 or not np.isfinite(ref).all():
        return {
            "status": "AUTO_SNAP_INSUFFICIENT_REFERENCE_POINTS",
            "transform_matrix": np.eye(4).ravel().tolist(),
            "residual_rms_mm": None,
            "inlier_ratio": 0.0,
            "point_count": len(obs),
        }

    obs_sample = obs[np.linspace(0, len(obs) - 1, min(len(obs), 800), dtype=int)]
    ref_sample = ref[np.linspace(0, len(ref) - 1, min(len(ref), 12000), dtype=int)]
    tree = cKDTree(ref_sample)
    seeds = [(np.eye(3), np.zeros(3))]
    if not local_only:
        obs_center, ref_center = obs_sample.mean(axis=0), ref_sample.mean(axis=0)
        obs_axes = np.linalg.svd((obs_sample - obs_center).T @ (obs_sample - obs_center))[0]
        ref_axes = np.linalg.svd((ref_sample - ref_center).T @ (ref_sample - ref_center))[0]
        handedness = np.linalg.det(obs_axes @ ref_axes.T)
        seeds.append((np.eye(3), obs_center - ref_center))
        for first, second in [(1, 1), (1, -1), (-1, 1), (-1, -1)]:
            rotation = (obs_axes * [first, second, first * second * handedness]) @ ref_axes.T
            seeds.append((rotation, obs_center - rotation @ ref_center))

    def matches(
        rotation: np.ndarray,
        offset: np.ndarray,
        points: np.ndarray = obs_sample,
    ) -> tuple[NDArray[np.float64], NDArray[np.intp]]:
        # Rigid distances are invariant in the reference frame, so the tree is built once.
        return cast(
            tuple[NDArray[np.float64], NDArray[np.intp]],
            tree.query((points - offset) @ rotation),
        )

    def score(distance: NDArray[np.float64]) -> float:
        return float(np.mean(np.minimum(distance, max_inlier_dist_mm * 2) ** 2))

    ranked = sorted((score(matches(r, t)[0]), i) for i, (r, t) in enumerate(seeds))
    best_error = float("inf")
    converged = False
    current_R, current_t = seeds[0]
    for _, index in ranked[:3]:
        rotation, offset = seeds[index]
        distance, nearest = matches(rotation, offset)
        error = score(distance)
        stable = False
        for _ in range(max_iterations):
            gate = max_inlier_dist_mm if local_only else max(max_inlier_dist_mm, np.quantile(distance, .6))
            keep = distance <= gate
            p, q = ref_sample[nearest[keep]], obs_sample[keep]
            if len(p) < 4:
                break
            p_center, q_center = p.mean(axis=0), q.mean(axis=0)
            u, singular, vt = np.linalg.svd((p - p_center).T @ (q - q_center))
            if singular[1] <= max(1e-8, singular[0] * 1e-4):
                break
            rotation_new = (vt.T * [1, 1, np.linalg.det(vt.T @ u.T)]) @ u.T
            offset_new = q_center - rotation_new @ p_center
            distance_new, nearest_new = matches(rotation_new, offset_new)
            error_new = score(distance_new)
            if error_new > error + 1e-9:
                break
            rotation, offset = rotation_new, offset_new
            distance, nearest = distance_new, nearest_new
            stable = abs(np.sqrt(error) - np.sqrt(error_new)) < convergence_tol_mm
            error = error_new
            if stable:
                break
        if error < best_error:
            best_error = error
            current_R, current_t, converged = rotation, offset, stable
        if converged and best_error < convergence_tol_mm ** 2:
            break

    min_dists, _ = matches(current_R, current_t, obs)
    inliers_final = min_dists <= max_inlier_dist_mm
    inlier_ratio = float(np.count_nonzero(inliers_final) / len(obs))
    rms_mm = (
        float(np.sqrt(np.mean(min_dists[inliers_final] ** 2)))
        if np.any(inliers_final)
        else float(np.mean(min_dists))
    )

    # Form 4x4 matrix
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = current_R
    T[:3, 3] = current_t

    status = (
        "AUTO_SNAP_CONVERGED"
        if (converged and inlier_ratio >= 0.5 and rms_mm <= max_inlier_dist_mm)
        else "AUTO_SNAP_ADVISORY"
    )

    return {
        "status": status,
        "transform_matrix": T.round(6).ravel().tolist(),
        "residual_rms_mm": round(rms_mm, 3),
        "inlier_ratio": round(inlier_ratio, 3),
        "point_count": len(obs),
    }


def compute_tolerance_heatmap(
    observed_points_mm: ArrayLike,
    reference_points_mm: ArrayLike,
    *,
    tolerance_green_mm: float = DEFAULT_TOLERANCE_GREEN_MM,
    tolerance_yellow_mm: float = DEFAULT_TOLERANCE_YELLOW_MM,
) -> dict[str, Any]:
    """Compute per-point signed metrology tolerance deviation and RGB heatmap colors.

    Color mapping:
    - Distance <= tolerance_green: Green (0, 1, 0)
    - tolerance_green < Distance <= tolerance_yellow: Yellow (1, 0.85, 0)
    - Distance > tolerance_yellow: Red (1, 0.1, 0)
    """
    obs = np.asarray(observed_points_mm, dtype=np.float64)
    ref = np.asarray(reference_points_mm, dtype=np.float64)

    if obs.ndim != 2 or obs.shape[1] != 3 or len(obs) == 0:
        return {"deviations_mm": [], "colors_rgb": [], "in_tolerance_ratio": 0.0}
    if ref.ndim != 2 or ref.shape[1] != 3 or len(ref) == 0:
        # Default neutral cyan colors when no CAD reference is supplied
        neutral_colors = np.tile([0.0, 0.8, 0.9], (len(obs), 1))
        return {
            "deviations_mm": [0.0] * len(obs),
            "colors_rgb": neutral_colors.ravel().tolist(),
            "in_tolerance_ratio": 1.0,
        }

    # Vectorized chunked nearest distance computation
    chunk_size = 500
    deviations = np.zeros(len(obs), dtype=np.float64)
    colors = np.zeros((len(obs), 3), dtype=np.float32)

    for i in range(0, len(obs), chunk_size):
        chunk = obs[i : i + chunk_size]
        dists = np.linalg.norm(chunk[:, None, :] - ref[None, :, :], axis=2)
        min_d = np.min(dists, axis=1)
        deviations[i : i + len(chunk)] = min_d

        # Color assignments
        green_mask = min_d <= tolerance_green_mm
        yellow_mask = (min_d > tolerance_green_mm) & (min_d <= tolerance_yellow_mm)
        red_mask = min_d > tolerance_yellow_mm

        chunk_colors = np.zeros((len(chunk), 3), dtype=np.float32)
        chunk_colors[green_mask] = [0.1, 0.95, 0.2]  # Vivid Green
        chunk_colors[yellow_mask] = [1.0, 0.85, 0.05]  # Vivid Yellow
        chunk_colors[red_mask] = [0.95, 0.15, 0.1]  # Vivid Red
        colors[i : i + len(chunk)] = chunk_colors

    in_tol = float(np.count_nonzero(deviations <= tolerance_green_mm) / len(obs))

    return {
        "deviations_mm": deviations.round(3).tolist(),
        "colors_rgb": colors.round(3).ravel().tolist(),
        "in_tolerance_ratio": round(in_tol, 3),
        "mean_deviation_mm": round(float(np.mean(deviations)), 3),
        "max_deviation_mm": round(float(np.max(deviations)), 3),
    }
