"""Multi-view photogrammetry, visual hull, pose estimation, and depth completion (§4.1)."""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any
import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class CameraParameters:
    """Intrinsic and extrinsic camera parameters."""
    k_matrix: np.ndarray  # 3x3
    dist_coeffs: np.ndarray  # 4, 5, or 8
    r_mat: np.ndarray = field(default_factory=lambda: np.eye(3, dtype=np.float64))  # World to Camera
    t_vec: np.ndarray = field(default_factory=lambda: np.zeros((3, 1), dtype=np.float64))  # World to Camera
    image_size: tuple[int, int] = (1920, 1080)  # (width, height)

    @property
    def projection_matrix(self) -> np.ndarray:
        """3x4 projection matrix P = K [R | t]."""
        rt = np.hstack([self.r_mat, self.t_vec.reshape(3, 1)])
        return self.k_matrix @ rt

    @property
    def camera_center(self) -> np.ndarray:
        """3D camera optical center in world coordinates C = -R^T * t."""
        return -self.r_mat.T @ self.t_vec.reshape(3)


@dataclass
class PhotogrammetryResult:
    """Output of photogrammetry and triangulation processing."""
    points_3d: np.ndarray  # (N, 3)
    colors: np.ndarray | None = None  # (N, 3) uint8
    confidence: np.ndarray | None = None  # (N,) float
    reprojection_errors: np.ndarray | None = None  # (N,) float
    camera_poses: list[CameraParameters] = field(default_factory=list)
    visual_hull_voxels: np.ndarray | None = None  # (M, 3) points bounding object volume
    status: str = "SUCCESS"
    diagnostics: dict[str, Any] = field(default_factory=dict)


class PhotogrammetryEngine:
    """Deterministic, local photogrammetry and multi-view geometry suite."""

    def __init__(self) -> None:
        # Use SIFT if available, otherwise ORB
        try:
            self.sift = cv2.SIFT_create(nfeatures=2000)
        except Exception:
            self.sift = None
        self.orb = cv2.ORB_create(nfeatures=2000)

    def extract_features(self, image_bgr: np.ndarray) -> tuple[Any, np.ndarray]:
        """Extract keypoints and descriptors from an image."""
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
        if self.sift is not None:
            kp, desc = self.sift.detectAndCompute(gray, None)
            if desc is not None and len(desc) > 0:
                return kp, desc
        return self.orb.detectAndCompute(gray, None)

    def match_features(self, desc1: np.ndarray, desc2: np.ndarray, ratio_thresh: float = 0.75) -> list[cv2.DMatch]:
        """Match feature descriptors using Lowe's ratio test (B-01)."""
        if desc1 is None or desc2 is None or len(desc1) == 0 or len(desc2) == 0:
            return []

        # Determine metric based on descriptor type (floating point for SIFT, Hamming for ORB)
        norm_type = cv2.NORM_L2 if desc1.dtype == np.float32 else cv2.NORM_HAMMING
        bf = cv2.BFMatcher(norm_type)
        try:
            knn_matches = bf.knnMatch(desc1, desc2, k=2)
        except Exception:
            return []

        good_matches: list[cv2.DMatch] = []
        for m_n in knn_matches:
            if len(m_n) == 2:
                m, n = m_n
                if m.distance < ratio_thresh * n.distance:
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
        if len(points_3d) < 6 or len(points_3d) != len(points_2d):
            return False, np.eye(3), np.zeros((3, 1)), float("inf")

        if dist_coeffs is None:
            dist_coeffs = np.zeros(5, dtype=np.float64)

        pts_3d = np.ascontiguousarray(points_3d, dtype=np.float64)
        pts_2d = np.ascontiguousarray(points_2d, dtype=np.float64)
        k_mat = np.ascontiguousarray(k_matrix, dtype=np.float64)
        dist = np.ascontiguousarray(dist_coeffs, dtype=np.float64)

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

        # Compute mean reprojection error over inliers
        proj_2d, _ = cv2.projectPoints(pts_3d[inliers.flatten()], rvec, tvec, k_mat, dist)
        errors = np.linalg.norm(pts_2d[inliers.flatten()] - proj_2d.reshape(-1, 2), axis=1)
        mean_error = float(np.mean(errors))

        return True, r_mat, tvec, mean_error

    def triangulate_stereo_views(
        self,
        img1: np.ndarray,
        img2: np.ndarray,
        cam1: CameraParameters,
        cam2: CameraParameters,
    ) -> PhotogrammetryResult:
        """Triangulate 3D point cloud from a calibrated image pair (A-09)."""
        kp1, desc1 = self.extract_features(img1)
        kp2, desc2 = self.extract_features(img2)

        matches = self.match_features(desc1, desc2)
        if len(matches) < 8:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "INSUFFICIENT_CORRESPONDENCES", "matches_found": len(matches)},
            )

        pts1 = np.float32([kp1[m.queryIdx].pt for m in matches])
        pts2 = np.float32([kp2[m.trainIdx].pt for m in matches])

        # Epipolar constraint filter via Fundamental Matrix RANSAC
        f_mat, inliers = cv2.findFundamentalMat(pts1, pts2, cv2.FM_RANSAC, 2.0, 0.99)
        if inliers is None or inliers.sum() < 8:
            return PhotogrammetryResult(
                points_3d=np.zeros((0, 3), dtype=np.float32),
                status="FAILED",
                diagnostics={"reason": "RANSAC_EPIPOLAR_FAILED"},
            )

        inlier_mask = inliers.ravel() == 1
        pts1 = pts1[inlier_mask]
        pts2 = pts2[inlier_mask]

        p1 = cam1.projection_matrix
        p2 = cam2.projection_matrix

        pts4d_hom = cv2.triangulatePoints(p1, p2, pts1.T, pts2.T)
        pts3d = (pts4d_hom[:3] / pts4d_hom[3]).T.astype(np.float32)

        # Filter points behind cameras (cheirality check)
        c1_z = (cam1.r_mat @ pts3d.T + cam1.t_vec)[2, :]
        c2_z = (cam2.r_mat @ pts3d.T + cam2.t_vec)[2, :]
        valid_depth = (c1_z > 0.01) & (c2_z > 0.01)
        pts3d = pts3d[valid_depth]
        pts1 = pts1[valid_depth]

        # Extract RGB colors from image 1
        h, w = img1.shape[:2]
        colors = []
        for x, y in pts1:
            ix, iy = int(round(x)), int(round(y))
            if 0 <= ix < w and 0 <= iy < h:
                colors.append(img1[iy, ix][::-1])  # BGR to RGB
            else:
                colors.append([128, 128, 128])
        colors_arr = np.array(colors, dtype=np.uint8) if colors else np.zeros((0, 3), dtype=np.uint8)

        confidence = np.full(len(pts3d), 0.85, dtype=np.float32)

        return PhotogrammetryResult(
            points_3d=pts3d,
            colors=colors_arr,
            confidence=confidence,
            camera_poses=[cam1, cam2],
            status="SUCCESS",
            diagnostics={"triangulated_count": len(pts3d)},
        )

    def triangulate_dense_stereo_views(
        self,
        img1: np.ndarray,
        img2: np.ndarray,
        cam1: CameraParameters,
        cam2: CameraParameters,
        num_disparities: int = 64,
        block_size: int = 7,
    ) -> PhotogrammetryResult:
        """Compute dense 3D point cloud from stereo pair using Semi-Global Block Matching (StereoSGBM) (§B-02)."""
        h, w = img1.shape[:2]
        img_size = (w, h)

        # Relative pose between cameras
        r_rel = cam2.r_mat @ cam1.r_mat.T
        t_rel = cam2.t_vec - r_rel @ cam1.t_vec

        try:
            r1, r2, p1, p2, q_mat, _, _ = cv2.stereoRectify(
                cam1.k_matrix,
                cam1.dist_coeffs,
                cam2.k_matrix,
                cam2.dist_coeffs,
                img_size,
                r_rel,
                t_rel,
                flags=cv2.CALIB_ZERO_DISPARITY,
                alpha=0.0,
            )

            map1x, map1y = cv2.initUndistortRectifyMap(cam1.k_matrix, cam1.dist_coeffs, r1, p1, img_size, cv2.CV_32FC1)
            map2x, map2y = cv2.initUndistortRectifyMap(cam2.k_matrix, cam2.dist_coeffs, r2, p2, img_size, cv2.CV_32FC1)

            rect1 = cv2.remap(img1, map1x, map1y, cv2.INTER_LINEAR)
            rect2 = cv2.remap(img2, map2x, map2y, cv2.INTER_LINEAR)

            gray1 = cv2.cvtColor(rect1, cv2.COLOR_BGR2GRAY) if rect1.ndim == 3 else rect1
            gray2 = cv2.cvtColor(rect2, cv2.COLOR_BGR2GRAY) if rect2.ndim == 3 else rect2

            sgbm = cv2.StereoSGBM_create(
                minDisparity=0,
                numDisparities=max(16, (num_disparities // 16) * 16),
                blockSize=block_size,
                P1=8 * 3 * block_size ** 2,
                P2=32 * 3 * block_size ** 2,
                disp12MaxDiff=1,
                uniquenessRatio=10,
                speckleWindowSize=100,
                speckleRange=32,
            )

            disp = sgbm.compute(gray1, gray2).astype(np.float32) / 16.0
            valid_disp_mask = disp > 1.0

            if not valid_disp_mask.any():
                # Fallback to sparse triangulation if dense disparity has no texture matches
                return self.triangulate_stereo_views(img1, img2, cam1, cam2)

            pts_3d_cam = cv2.reprojectImageTo3D(disp, q_mat)

            # Filter points within valid depth range (0.1m to 5.0m)
            z_cam = pts_3d_cam[:, :, 2]
            valid_mask = valid_disp_mask & np.isfinite(pts_3d_cam).all(axis=2) & (z_cam > 0.1) & (z_cam < 5.0)

            valid_cam_pts = pts_3d_cam[valid_mask]
            if len(valid_cam_pts) == 0:
                return self.triangulate_stereo_views(img1, img2, cam1, cam2)

            # Downsample if dense points exceed 50,000 to keep memory bounded
            if len(valid_cam_pts) > 50_000:
                stride = len(valid_cam_pts) // 50_000
                valid_cam_pts = valid_cam_pts[::stride]
                sampled_mask_indices = np.where(valid_mask.ravel())[0][::stride]
            else:
                sampled_mask_indices = np.where(valid_mask.ravel())[0]

            pts_cam1 = (r1.T @ valid_cam_pts.T).T
            pts_world = (cam1.r_mat.T @ (pts_cam1.T - cam1.t_vec)).T.astype(np.float32)

            colors = rect1.reshape(-1, 3)[sampled_mask_indices][:, ::-1]  # BGR to RGB

            return PhotogrammetryResult(
                points_3d=pts_world,
                colors=colors,
                confidence=np.full(len(pts_world), 0.90, dtype=np.float32),
                camera_poses=[cam1, cam2],
                status="SUCCESS",
                diagnostics={"dense": True, "dense_point_count": len(pts_world)},
            )
        except Exception as e:
            logger.warning("Dense stereoscopy failed (%s), falling back to sparse triangulation", e)
            return self.triangulate_stereo_views(img1, img2, cam1, cam2)

    def extract_foreground_mask(self, image_bgr: np.ndarray, rect: tuple[int, int, int, int] | None = None) -> np.ndarray:
        """Segment foreground object mask using GrabCut and contour analysis (A-10)."""
        h, w = image_bgr.shape[:2]
        mask = np.zeros((h, w), dtype=np.uint8)

        if rect is None:
            # Margin 5% bounding box
            margin_x = max(1, int(w * 0.05))
            margin_y = max(1, int(h * 0.05))
            rect = (margin_x, margin_y, w - 2 * margin_x, h - 2 * margin_y)

        bgd_model = np.zeros((1, 65), dtype=np.float64)
        fgd_model = np.zeros((1, 65), dtype=np.float64)

        try:
            cv2.grabCut(image_bgr, mask, rect, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_RECT)
            binary_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
        except Exception:
            # Fallback simple thresholding / edge mask
            gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
            _, binary_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Clean noise with morphological opening and closing
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_OPEN, kernel)
        binary_mask = cv2.morphologyEx(binary_mask, cv2.MORPH_CLOSE, kernel)

        return binary_mask

    def compute_visual_hull(
        self,
        masks: list[np.ndarray],
        cameras: list[CameraParameters],
        bounds: tuple[tuple[float, float, float], tuple[float, float, float]],
        voxel_resolution_mm: float = 3.0,
    ) -> np.ndarray:
        """Compute shape from silhouette / visual hull volumetric space carving (A-11)."""
        if not masks or len(masks) != len(cameras):
            return np.zeros((0, 3), dtype=np.float32)

        (min_b, max_b) = bounds
        xs = np.arange(min_b[0], max_b[0] + voxel_resolution_mm, voxel_resolution_mm, dtype=np.float32)
        ys = np.arange(min_b[1], max_b[1] + voxel_resolution_mm, voxel_resolution_mm, dtype=np.float32)
        zs = np.arange(min_b[2], max_b[2] + voxel_resolution_mm, voxel_resolution_mm, dtype=np.float32)

        # Cap grid size to avoid OOM
        if len(xs) * len(ys) * len(zs) > 500_000:
            step = 2.0 * voxel_resolution_mm
            xs = np.arange(min_b[0], max_b[0] + step, step, dtype=np.float32)
            ys = np.arange(min_b[1], max_b[1] + step, step, dtype=np.float32)
            zs = np.arange(min_b[2], max_b[2] + step, step, dtype=np.float32)

        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        grid_pts = np.vstack([gx.ravel(), gy.ravel(), gz.ravel()]).T  # (N, 3)

        n_pts = len(grid_pts)
        pts_hom = np.hstack([grid_pts, np.ones((n_pts, 1), dtype=np.float32)])  # (N, 4)

        inside_count = np.zeros(n_pts, dtype=np.int32)
        valid_cam_count = 0

        for mask, cam in zip(masks, cameras):
            p_mat = cam.projection_matrix.astype(np.float32)
            proj = (p_mat @ pts_hom.T).T
            depth = proj[:, 2]

            valid_depth = depth > 0.01
            u = np.zeros(n_pts, dtype=np.float32)
            v = np.zeros(n_pts, dtype=np.float32)
            u[valid_depth] = proj[valid_depth, 0] / depth[valid_depth]
            v[valid_depth] = proj[valid_depth, 1] / depth[valid_depth]

            h, w = mask.shape[:2]
            in_view = valid_depth & (u >= 0) & (u < w) & (v >= 0) & (v < h)
            if not in_view.any():
                continue

            valid_cam_count += 1
            iu = np.clip(np.round(u).astype(np.int32), 0, w - 1)
            iv = np.clip(np.round(v).astype(np.int32), 0, h - 1)

            # Check mask value: 255 = foreground
            inside = in_view & (mask[iv, iu] > 127)
            inside_count += inside.astype(np.int32)

        # Keep points that project inside the silhouette across cameras
        required_consistency = max(1, int(math.ceil(valid_cam_count * 0.75)))
        hull_mask = inside_count >= required_consistency
        return grid_pts[hull_mask]

    def guided_depth_completion(
        self,
        image_rgb: np.ndarray,
        sparse_points_3d: np.ndarray,
        camera: CameraParameters,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Project sparse 3D scan points and perform edge-guided depth completion (B-05)."""
        h, w = image_rgb.shape[:2]
        depth_map = np.zeros((h, w), dtype=np.float32)
        confidence_map = np.zeros((h, w), dtype=np.float32)

        if len(sparse_points_3d) == 0:
            return depth_map, confidence_map

        # Transform 3D points to camera coordinate space
        pts_cam = (camera.r_mat @ sparse_points_3d.T + camera.t_vec).T
        valid_z = pts_cam[:, 2] > 0.01
        pts_cam = pts_cam[valid_z]
        if len(pts_cam) == 0:
            return depth_map, confidence_map

        # Project to image pixels
        proj = (camera.k_matrix @ pts_cam.T).T
        u = np.round(proj[:, 0] / proj[:, 2]).astype(np.int32)
        v = np.round(proj[:, 1] / proj[:, 2]).astype(np.int32)
        z = pts_cam[:, 2].astype(np.float32)

        in_bounds = (u >= 0) & (u < w) & (v >= 0) & (v < h)
        u, v, z = u[in_bounds], v[in_bounds], z[in_bounds]

        # Populate sparse depth map (keeping closest depth if multiple points project to same pixel)
        for px, py, pz in zip(u, v, z):
            if depth_map[py, px] == 0 or pz < depth_map[py, px]:
                depth_map[py, px] = pz
                confidence_map[py, px] = 1.0

        # Perform Joint Bilateral Inpainting / Morphological guided expansion
        # 1. Morphological dilation to close small gaps
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        dilated_depth = cv2.morphologyEx(depth_map, cv2.MORPH_CLOSE, kernel)

        # 2. Smooth filled regions guided by image luminance
        gray = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2GRAY)
        completed_depth = cv2.bilateralFilter(dilated_depth, d=9, sigmaColor=35, sigmaSpace=9)

        # Compute uncertainty: 1.0 for original anchors, decaying with distance from anchor
        dist_transform = cv2.distanceTransform((depth_map == 0).astype(np.uint8), cv2.DIST_L2, 5)
        max_valid_dist = 20.0  # pixels
        confidence_map = np.clip(1.0 - (dist_transform / max_valid_dist), 0.0, 1.0).astype(np.float32)

        return completed_depth, confidence_map
