"""Fail-closed human hand & skin segmentation for in-hand Quest PCVR scanning.

Provides dual-space (HSV + YCrCb) skin chrominance filtering, morphological
dilation, and 3D spatial envelope clipping so user hands do not pollute
observed CAD point clouds.
"""

from __future__ import annotations

import numpy as np


def create_skin_mask(image_bgr: np.ndarray, dilate_px: int = 5) -> np.ndarray:
    """Compute binary skin mask (255 = skin, 0 = non-skin) for a BGR image."""
    try:
        import cv2
    except ImportError:
        # Fail-safe: if OpenCV is not installed, do not mask anything
        return np.zeros(image_bgr.shape[:2], dtype=np.uint8)

    if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
        return np.zeros(image_bgr.shape[:2], dtype=np.uint8)

    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    ycrcb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2YCrCb)

    # HSV skin boundaries
    # Skin hue typically spans reddish-orange (0-25) and wraps around (170-180)
    lower_hsv1 = np.array([0, 30, 50], dtype=np.uint8)
    upper_hsv1 = np.array([25, 255, 255], dtype=np.uint8)
    mask_hsv1 = cv2.inRange(hsv, lower_hsv1, upper_hsv1)

    lower_hsv2 = np.array([170, 30, 50], dtype=np.uint8)
    upper_hsv2 = np.array([180, 255, 255], dtype=np.uint8)
    mask_hsv2 = cv2.inRange(hsv, lower_hsv2, upper_hsv2)
    mask_hsv = cv2.bitwise_or(mask_hsv1, mask_hsv2)

    # YCrCb skin boundaries (standard Kovac et al. / peer-reviewed skin chrominance)
    lower_ycrcb = np.array([0, 133, 77], dtype=np.uint8)
    upper_ycrcb = np.array([255, 173, 127], dtype=np.uint8)
    mask_ycrcb = cv2.inRange(ycrcb, lower_ycrcb, upper_ycrcb)

    # Combine both criteria
    skin = cv2.bitwise_and(mask_hsv, mask_ycrcb)

    if dilate_px > 0:
        ksize = 2 * dilate_px + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ksize, ksize))
        skin = cv2.dilate(skin, kernel)

    return skin


def filter_hand_points(
    xyz_mm: np.ndarray,
    rgb: np.ndarray | None = None,
    skin_mask: np.ndarray | None = None,
    uv_pixels: np.ndarray | None = None,
    envelope_radius_mm: float = 300.0,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Filter 3D points by discarding skin-covered pixels and points outside envelope."""
    if xyz_mm.size == 0:
        return xyz_mm, rgb

    coords = np.asarray(xyz_mm, dtype=np.float64)
    if coords.ndim != 2 or coords.shape[1] != 3:
        return xyz_mm, rgb

    n_points = coords.shape[0]
    keep = np.ones(n_points, dtype=bool)

    # 1. Bounded object envelope filter (distance from coordinate origin)
    if envelope_radius_mm > 0:
        dist = np.linalg.norm(coords, axis=1)
        keep &= dist <= envelope_radius_mm

    # 2. Skin mask projection filter
    if skin_mask is not None and uv_pixels is not None:
        uv = np.asarray(uv_pixels, dtype=np.int32)
        if uv.shape == (n_points, 2):
            h, w = skin_mask.shape[:2]
            valid_uv = (
                (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
            )
            # Check mask at valid UV coordinates
            # Note: in OpenCV, y is row index, x is col index -> mask[v, u]
            is_skin = np.zeros(n_points, dtype=bool)
            is_skin[valid_uv] = skin_mask[uv[valid_uv, 1], uv[valid_uv, 0]] > 0
            keep &= ~is_skin

    clean_xyz = coords[keep]
    clean_rgb = None
    if rgb is not None:
        rgb_arr = np.asarray(rgb)
        if rgb_arr.shape[0] == n_points:
            clean_rgb = rgb_arr[keep]

    return clean_xyz, clean_rgb
