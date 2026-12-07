"""Shared physical coordinate normalization for scan workflows."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math

import numpy as np
from numpy.typing import ArrayLike, NDArray


@dataclass(frozen=True)
class NormalizedScan:
    source_coordinate_unit: str
    calibrated_scale: float | None
    canonical_mm_points: NDArray[np.float64] | None
    calibration_provenance: Mapping[str, object] | None
    calibration_uncertainty_mm: float | None
    calibration_uncertainty: Mapping[str, object] | None
    status: str
    reason: str | None = None


def normalize_scan_points(
    points: ArrayLike,
    *,
    scale_mm_per_source_unit: float | None,
    source_coordinate_unit: str | None = None,
    calibration_provenance: Mapping[str, object] | None = None,
    calibration_uncertainty_mm: float | None = None,
    calibration_uncertainty: Mapping[str, object] | None = None,
) -> NormalizedScan:
    """Validate and convert one scan to millimetres without fitting its scale."""
    source = np.asarray(points, dtype=np.float64)
    if source.ndim != 2 or source.shape[1] != 3 or not len(source):
        raise ValueError("SCAN_POINTS_INVALID")
    if not np.isfinite(source).all():
        raise ValueError("SCAN_POINTS_NONFINITE")
    unit = str(source_coordinate_unit or "UNKNOWN").strip().upper()[:32] or "UNKNOWN"
    if calibration_uncertainty_mm is not None:
        uncertainty = float(calibration_uncertainty_mm)
        if not math.isfinite(uncertainty) or uncertainty < 0:
            raise ValueError("CALIBRATION_UNCERTAINTY_INVALID")
    else:
        uncertainty = None
    if scale_mm_per_source_unit is None:
        return NormalizedScan(
            unit,
            None,
            None,
            calibration_provenance,
            uncertainty,
            calibration_uncertainty,
            "NEEDS_REVIEW",
            "CALIBRATION_MISSING",
        )
    scale = float(scale_mm_per_source_unit)
    if not math.isfinite(scale) or scale <= 0 or scale > 1_000_000:
        return NormalizedScan(
            unit,
            scale,
            None,
            calibration_provenance,
            uncertainty,
            calibration_uncertainty,
            "NEEDS_REVIEW",
            "INVALID_CALIBRATION",
        )
    canonical = source * scale
    if not np.isfinite(canonical).all():
        return NormalizedScan(
            unit,
            scale,
            None,
            calibration_provenance,
            uncertainty,
            calibration_uncertainty,
            "NEEDS_REVIEW",
            "NORMALIZED_COORDINATES_NONFINITE",
        )
    return NormalizedScan(
        unit,
        scale,
        canonical,
        calibration_provenance,
        uncertainty,
        calibration_uncertainty,
        "READY",
    )
