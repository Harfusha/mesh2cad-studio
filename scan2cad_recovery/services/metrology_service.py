"""Metrology inspection, ISO 2768 tolerances, and CMM evaluation service (S2C-424)."""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field


class MetrologyReportModel(BaseModel):
    report_id: str
    project_id: str
    tolerance_class: str = "ISO_2768_m"
    mean_residual_mm: float
    rms_residual_mm: float
    p95_residual_mm: float
    max_residual_mm: float
    all_within_tolerance: bool
    certified: bool = False


class MetrologyService:
    """Computes exact ISO 2768 tolerances and residual metrics between scan and CAD."""

    @staticmethod
    def evaluate_residuals(residuals_mm: np.ndarray, tolerance_mm: float = 0.2) -> dict:
        if (
            isinstance(tolerance_mm, bool)
            or not isinstance(tolerance_mm, (int, float))
            or not np.isfinite(tolerance_mm)
            or tolerance_mm <= 0
        ):
            raise ValueError("INVALID_METROLOGY_TOLERANCE")
        try:
            r = np.asarray(residuals_mm, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError("INVALID_METROLOGY_RESIDUALS") from exc
        if r.ndim != 1 or len(r) == 0 or not np.isfinite(r).all():
            raise ValueError("INVALID_METROLOGY_RESIDUALS")
        abs_r = np.abs(r)
        mean_val = float(np.mean(abs_r))
        rms_val = float(np.sqrt(np.mean(r**2)))
        p95_val = float(np.percentile(abs_r, 95))
        max_val = float(np.max(abs_r))
        passes = max_val <= tolerance_mm

        return {
            "status": "WITHIN_TOLERANCE" if passes else "DEVIATION_EXCEEDED",
            "certified": False,
            "mean_residual_mm": round(mean_val, 4),
            "rms_residual_mm": round(rms_val, 4),
            "p95_residual_mm": round(p95_val, 4),
            "max_residual_mm": round(max_val, 4),
            "tolerance_limit_mm": tolerance_mm,
            "all_within_tolerance": passes,
        }
