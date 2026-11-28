"""Sample-backed quality evidence for cylindrical shaft segments."""

from __future__ import annotations

import math

import numpy as np


def build_radial_fit_evidence(
    radial_samples_mm: np.ndarray,
    angular_samples_rad: np.ndarray,
    fitted_radius_mm: float,
    *,
    angular_bin_count: int = 24,
) -> dict[str, float | int | str]:
    """Report radial residual spread and angular support without calibrated confidence."""
    radii = np.asarray(radial_samples_mm, dtype=np.float64)
    angles = np.asarray(angular_samples_rad, dtype=np.float64)
    if (
        radii.ndim != 1
        or angles.ndim != 1
        or not len(radii)
        or radii.shape != angles.shape
        or not np.isfinite(radii).all()
        or not np.isfinite(angles).all()
        or np.any(radii < 0)
        or isinstance(fitted_radius_mm, bool)
        or not isinstance(fitted_radius_mm, (int, float))
        or not math.isfinite(fitted_radius_mm)
        or fitted_radius_mm <= 0
        or isinstance(angular_bin_count, bool)
        or not isinstance(angular_bin_count, int)
        or angular_bin_count < 4
    ):
        raise ValueError("INVALID_SHAFT_FIT_EVIDENCE")

    residuals = radii - float(fitted_radius_mm)
    normalized_angles = np.unique(np.mod(angles, 2.0 * math.pi))
    if len(normalized_angles) > 1:
        gaps = np.diff(
            np.concatenate((normalized_angles, normalized_angles[:1] + 2.0 * math.pi))
        )
        angular_coverage = max(0.0, 2.0 * math.pi - float(np.max(gaps)))
    else:
        angular_coverage = 0.0
    bins = (
        np.floor(
            np.mod(angles, 2.0 * math.pi) / (2.0 * math.pi) * angular_bin_count + 1e-12
        ).astype(int)
        % angular_bin_count
    )

    return {
        "fit_kind": "SAMPLED_RADIAL_RESIDUAL",
        "fit_residual_rms_mm": round(float(np.sqrt(np.mean(np.square(residuals)))), 6),
        "fit_residual_p95_mm": round(float(np.percentile(np.abs(residuals), 95)), 6),
        "angular_coverage_degrees": round(math.degrees(angular_coverage), 3),
        "angular_bins_covered": int(len(np.unique(bins))),
        "angular_bin_count": angular_bin_count,
        "support_point_count": int(len(radii)),
        "confidence": "NOT_CALIBRATED",
        "uncertainty_basis": "RADIAL_RESIDUAL_SPREAD_AND_ANGULAR_SUPPORT",
    }
