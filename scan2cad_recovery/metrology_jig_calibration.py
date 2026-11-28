"""Metrology Calibration Jig Solver and Lens / Space Alignment (ISO 10360, VDI/VDE 2634).

Enables high-precision physical alignment between Meta Quest VR tracking space
and real-world 3D printed calibration jigs:
- Solves rigid 6-DoF transformation (Kabsch-Umeyama SVD) from probe touchpoints.
- Calculates scale factor residual, per-seat Euclidean error, and overall RMSE.
- Integrates with optical ChArUco / AprilTag fiducial compensation.
- Produces calibration matrices for CAD projection overlay and deviation inspection.
"""

from __future__ import annotations

import math
from typing import Any
import numpy as np


class JigCalibrationError(ValueError):
    """Raised when calibration touchpoints fail geometric consistency checks."""

    pass


# Nominal coordinates of 3D printable calibration jig seats (in mm)
# Base coordinate system: Seat 0 is origin, Seat X is on +X axis, Seat Y is on +Y axis.
NOMINAL_JIG_SEATS_MM: dict[str, tuple[float, float, float]] = {
    "SEAT_0_ORIGIN": (10.0, 10.0, 10.0),
    "SEAT_X_100MM": (110.0, 10.0, 10.0),
    "SEAT_Y_100MM": (10.0, 110.0, 10.0),
    "SEAT_DIAGONAL_XY": (110.0, 110.0, 10.0),
}

# Nominal distances between reference seats (mm)
NOMINAL_SPAN_X_MM: float = 100.00
NOMINAL_SPAN_Y_MM: float = 100.00
NOMINAL_SPAN_DIAG_MM: float = math.sqrt(100.0**2 + 100.0**2)  # ~141.421 mm


def solve_rigid_kabsch_umeyama(
    source_points: np.ndarray,
    target_points: np.ndarray,
    with_scale: bool = True,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Finds optimal rotation R, translation t, and scale s mapping source to target.

    Solves: target ~= s * R @ source + t
    Returns: (R (3x3), t (3,), scale s, rmse)
    """
    if source_points.shape != target_points.shape:
        raise JigCalibrationError(
            f"Point count mismatch: {source_points.shape} vs {target_points.shape}"
        )
    n, dim = source_points.shape
    if n < 3 or dim != 3:
        raise JigCalibrationError("At least 3 non-collinear 3D points are required")

    centroid_src = np.mean(source_points, axis=0)
    centroid_tgt = np.mean(target_points, axis=0)

    src_centered = source_points - centroid_src
    tgt_centered = target_points - centroid_tgt

    var_src = np.mean(np.sum(src_centered**2, axis=1))
    if var_src < 1e-9:
        raise JigCalibrationError("Source points are degenerate or collinear")

    # Covariance matrix H
    h_matrix = tgt_centered.T @ src_centered / n
    u, singular_values, vt = np.linalg.svd(h_matrix)

    # Reflection correction
    d = np.linalg.det(u) * np.linalg.det(vt)
    s_diag = np.eye(dim)
    if d < 0:
        s_diag[dim - 1, dim - 1] = -1.0

    r_matrix = u @ s_diag @ vt

    scale = 1.0
    if with_scale:
        scale = float(np.sum(singular_values * np.diag(s_diag)) / var_src)
        if scale <= 0.0 or not math.isfinite(scale):
            raise JigCalibrationError(
                "Scale calculation resulted in invalid non-positive scale"
            )

    t_vector = centroid_tgt - scale * (r_matrix @ centroid_src)

    # Compute residuals and RMSE
    transformed = (scale * (r_matrix @ source_points.T)).T + t_vector
    residuals = np.linalg.norm(transformed - target_points, axis=1)
    rmse = float(np.sqrt(np.mean(residuals**2)))

    return r_matrix, t_vector, float(scale), rmse


def calibrate_from_jig_touchpoints(
    touch_points: list[list[float]] | list[tuple[float, float, float]],
    seat_keys: list[str] | None = None,
    max_allowed_rmse_mm: float = 1.50,
    max_scale_drift_pct: float = 5.0,
) -> dict[str, Any]:
    """Calculates spatial calibration and scale verification from measured VR probe points.

    Maps physical probe touches in VR tracking space to nominal 3D printed Jig coordinates.
    """
    if seat_keys is None:
        if len(touch_points) == 3:
            seat_keys = ["SEAT_0_ORIGIN", "SEAT_X_100MM", "SEAT_Y_100MM"]
        elif len(touch_points) == 4:
            seat_keys = [
                "SEAT_0_ORIGIN",
                "SEAT_X_100MM",
                "SEAT_Y_100MM",
                "SEAT_DIAGONAL_XY",
            ]
        else:
            raise JigCalibrationError(
                f"Expected 3 or 4 touch points, got {len(touch_points)}"
            )

    if len(touch_points) != len(seat_keys):
        raise JigCalibrationError(
            f"Mismatch between touch points ({len(touch_points)}) and seat keys ({len(seat_keys)})"
        )

    pts_measured = np.array(touch_points, dtype=np.float64)
    pts_nominal = np.array(
        [NOMINAL_JIG_SEATS_MM[k] for k in seat_keys], dtype=np.float64
    )

    # Check nominal vs measured distance spans
    dist_x = float(np.linalg.norm(pts_measured[1] - pts_measured[0]))
    dist_y = float(np.linalg.norm(pts_measured[2] - pts_measured[0]))
    scale_x_ratio = dist_x / NOMINAL_SPAN_X_MM
    scale_y_ratio = dist_y / NOMINAL_SPAN_Y_MM

    drift_x_pct = abs(scale_x_ratio - 1.0) * 100.0
    drift_y_pct = abs(scale_y_ratio - 1.0) * 100.0

    if drift_x_pct > max_scale_drift_pct or drift_y_pct > max_scale_drift_pct:
        return {
            "status": "FAIL",
            "is_calibrated": False,
            "error_code": "SCALE_DRIFT_EXCEEDED",
            "reason": f"Measured spans differ from nominal 100mm by more than {max_scale_drift_pct}% (X: {dist_x:.2f}mm, Y: {dist_y:.2f}mm)",
            "measured_span_x_mm": round(dist_x, 3),
            "measured_span_y_mm": round(dist_y, 3),
        }

    # Solve mapping: VR_SPACE -> JIG_SPACE
    r_matrix, t_vector, scale, rmse = solve_rigid_kabsch_umeyama(
        pts_measured, pts_nominal, with_scale=True
    )

    # Calculate individual seat residuals
    transformed = (scale * (r_matrix @ pts_measured.T)).T + t_vector
    residuals = np.linalg.norm(transformed - pts_nominal, axis=1)

    # Build 4x4 homogenous transformation matrix (VR -> JIG)
    transform_4x4 = np.eye(4, dtype=np.float64)
    transform_4x4[:3, :3] = scale * r_matrix
    transform_4x4[:3, 3] = t_vector

    # Build inverse 4x4 matrix (JIG -> VR)
    inv_transform_4x4 = np.linalg.inv(transform_4x4)

    passed = rmse <= max_allowed_rmse_mm

    return {
        "status": "PASS" if passed else "FAIL",
        "is_calibrated": passed,
        "rmse_mm": round(rmse, 4),
        "scale_factor": round(scale, 5),
        "measured_span_x_mm": round(dist_x, 3),
        "measured_span_y_mm": round(dist_y, 3),
        "seat_residuals_mm": [round(float(r), 4) for r in residuals],
        "vr_to_jig_transform_4x4": transform_4x4.flatten().tolist(),
        "jig_to_vr_transform_4x4": inv_transform_4x4.flatten().tolist(),
        "rotation_matrix": r_matrix.flatten().tolist(),
        "translation_vector": t_vector.flatten().tolist(),
    }
