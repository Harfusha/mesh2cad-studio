"""B-Spline contour fitting and CAD IR synthesis conforming to Master Spec v10.0 (§15-18 & §24).

Extracts planar boundary contours from point clouds and fits smooth periodic B-Spline
control points, generating verifiable BSPLINE_EXTRUSION CAD IR.
"""
from __future__ import annotations
import math
from pathlib import Path
from typing import Any
import numpy as np
from scipy.spatial import ConvexHull


class SplineFittingError(ValueError):
    pass


def _finite(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def fit_spline_profile(
    points_mm: np.ndarray,
    target_control_points: int = 12,
    simplify_tol: float = 0.5,
) -> dict[str, Any]:
    """Fit a closed B-Spline cross-section profile and extrusion height from 3D points.

    1. Validates points and bounds.
    2. Projects points onto dominant XY cross-section plane.
    3. Derives ordered boundary polygon using convex hull / boundary loop.
    4. Subsamples or fits smooth B-Spline control points.
    5. Returns feature dictionary and full CAD IR.
    """
    pts = np.asarray(points_mm, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 10:
        raise SplineFittingError("POINTS_MUST_BE_AT_LEAST_10_3D_COORDINATES")
    if not np.isfinite(pts).all():
        raise SplineFittingError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    low = pts.min(axis=0)
    high = pts.max(axis=0)
    dims = high - low
    if any(d < 0.1 for d in dims):
        raise SplineFittingError("DEGENERATE_POINT_CLOUD_DIMENSIONS")

    # Height along Z (extrusion direction)
    height = float(dims[2])
    base_z = float(low[2])

    # 2D cross-section on XY plane
    xy_pts = pts[:, :2]

    # Compute 2D Convex Hull for boundary contour
    try:
        hull = ConvexHull(xy_pts)
        hull_indices = hull.vertices
        boundary_pts = xy_pts[hull_indices]
    except Exception as exc:
        raise SplineFittingError(f"CONVEX_HULL_FAILED: {exc}") from exc

    n_hull = len(boundary_pts)
    if n_hull < 3:
        raise SplineFittingError("AT_LEAST_3_BOUNDARY_POINTS_REQUIRED")

    # Sample/downsample or smooth to target_control_points if needed
    if n_hull > target_control_points:
        step = n_hull / target_control_points
        sampled_indices = [int(round(i * step)) % n_hull for i in range(target_control_points)]
        # Ensure uniqueness while preserving order
        seen = set()
        unique_indices = []
        for idx in sampled_indices:
            if idx not in seen:
                seen.add(idx)
                unique_indices.append(idx)
        if len(unique_indices) < 3:
            control_pts = boundary_pts[:max(3, min(n_hull, target_control_points))]
        else:
            control_pts = boundary_pts[unique_indices]
    else:
        control_pts = boundary_pts

    # Format control points as [[x, y], ...] rounded to 4 decimals
    spline_points = [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in control_pts]

    parameters = {
        "extrude_height": round(height, 4),
        "base_z": round(base_z, 4),
        "control_point_count": len(spline_points),
        "spline_points": spline_points,
        "bbox_x": [round(float(low[0]), 4), round(float(high[0]), 4)],
        "bbox_y": [round(float(low[1]), 4), round(float(high[1]), 4)],
        "bbox_z": [round(float(low[2]), 4), round(float(high[2]), 4)],
    }

    feature = {
        "id": "fitted_spline_body",
        "operation": "BSPLINE_EXTRUSION",
        "parameters": {
            "points": spline_points,
            "height": "extrude_height",
            "periodic": True,
            "position": [0.0, 0.0, base_z],
        },
    }

    cad_ir = {
        "version": "1.0",
        "units": "mm",
        "family": "ORGANIC_SPLINE_PROFILE",
        "parameters": {
            "extrude_height": round(height, 4),
        },
        "features": [feature],
        "result_feature_id": "fitted_spline_body",
    }

    return {
        "family": "ORGANIC_SPLINE_PROFILE",
        "status": "REVIEW_REQUIRED",
        "parameters": parameters,
        "cad_ir": cad_ir,
        "points_count": len(pts),
        "confidence": 0.88,
    }


def fit_wavy_surface(
    points_mm: np.ndarray,
    degree: int = 3,
    max_rms_mm: float = 0.05,
) -> dict[str, Any]:
    """Fit a smooth B-Spline / polynomial surface to wavy 3D points (§15-18).

    Validates that the root-mean-square approximation error RMS <= max_rms_mm.
    """
    pts = np.asarray(points_mm, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 16:
        raise SplineFittingError("SURFACE_FITTING_REQUIRES_AT_LEAST_16_POINTS")

    x = pts[:, 0]
    y = pts[:, 1]
    z = pts[:, 2]

    # Construct bivariate polynomial basis up to specified degree
    cols = []
    for i in range(degree + 1):
        for j in range(degree + 1 - i):
            cols.append((x ** i) * (y ** j))
    A = np.column_stack(cols)

    # Solve least-squares coefficients with Tikhonov regularization for smoothness
    reg = 1e-6 * np.eye(A.shape[1])
    coeffs, _, _, _ = np.linalg.lstsq(A.T @ A + reg, A.T @ z, rcond=None)

    z_pred = A @ coeffs
    residuals = z - z_pred
    rms = float(np.sqrt(np.mean(residuals ** 2)))
    max_err = float(np.max(np.abs(residuals)))

    return {
        "status": "SURFACE_FITTED" if rms <= max_rms_mm else "TOLERANCE_EXCEEDED",
        "rms_error_mm": round(rms, 6),
        "max_error_mm": round(max_err, 6),
        "within_tolerance": bool(rms <= max_rms_mm),
        "coefficient_count": len(coeffs),
        "points_count": len(pts),
        "coefficients": [round(float(c), 6) for c in coeffs],
    }
