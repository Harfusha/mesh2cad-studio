"""[D] Multi-distance scale least-squares with independent conflict diagnostics.

Inputs are human-provided reference observations, not scanned geometry created
by the program. Reported scale uncertainty is conditional on stated sigmas,
not certified instrument precision or spatial bootstrap uncertainty.
"""

from __future__ import annotations
from statistics import median
from typing import Any
import math
from .contracts import DistanceReference

SIGMA_CONFLICT_LIMIT = 3.0  # provisional, must be reviewed on physical data


class ReferenceConflict(ValueError):
    def __init__(self, report: dict[str, Any]):
        super().__init__("CALIBRATION_REFERENCE_CONFLICT")
        self.report = report


def multi_reference_scale(references: list[DistanceReference]) -> dict[str, Any]:
    """Weighted LS per v10.0 §10.4; no conflicting reference is averaged away."""
    # Pydantic request validation is the external boundary. Also validate
    # internal direct callers to avoid undefined divisions or huge overflows.
    if not 3 <= len(references) <= 12:
        raise ValueError("REFERENCE_COUNT_LIMIT")
    ids = [x.reference_id for x in references]
    if len(ids) != len(set(ids)):
        raise ValueError("DUPLICATE_REFERENCE_ID")
    scan = [float(x.scan_distance) for x in references]
    physical = [float(x.physical_distance_mm) for x in references]
    sigma = [float(x.sigma_mm) for x in references]
    if any(
        not (
            math.isfinite(d)
            and d > 0
            and math.isfinite(D)
            and D > 0
            and math.isfinite(e)
            and e > 0
        )
        for d, D, e in zip(scan, physical, sigma)
    ):
        raise ValueError("INVALID_REFERENCE")
    ratios = [D / d for d, D in zip(scan, physical)]
    robust_center = median(ratios)
    if not math.isfinite(robust_center):
        raise ValueError("UNSTABLE_REFERENCE_SCALE")
    # Diagnostics are computed independently of weighted LS so a gross
    # outlier cannot move the estimate and conceal its own discrepancy.
    conflicting = [
        ids[i]
        for i, (d, D, e) in enumerate(zip(scan, physical, sigma))
        if abs(robust_center * d - D) > SIGMA_CONFLICT_LIMIT * e
    ]
    diagnostics = {
        "median_scale_for_diagnostics_only": robust_center,
        "scale_per_reference": dict(zip(ids, ratios)),
        "normalized_residual_to_median": {
            ids[i]: abs(robust_center * d - D) / e
            for i, (d, D, e) in enumerate(zip(scan, physical, sigma))
        },
        "conflicting_reference_ids": conflicting,
        "sigma_conflict_limit": SIGMA_CONFLICT_LIMIT,
    }
    if conflicting:
        raise ReferenceConflict(diagnostics)
    weights = [1 / (e * e) for e in sigma]
    denom = sum(w * d * d for w, d in zip(weights, scan))
    if not math.isfinite(denom) or denom <= 0:
        raise ValueError("INVALID_REFERENCE_WEIGHTS")
    scale = sum(w * d * D for w, d, D in zip(weights, scan, physical)) / denom
    residual = [scale * d - D for d, D in zip(scan, physical)]
    if not math.isfinite(scale) or scale <= 0 or scale > 1_000_000:
        raise ValueError("CALIBRATION_SCALE_OUT_OF_RANGE")
    normalized = [abs(v) / e for v, e in zip(residual, sigma)]
    if max(normalized) > SIGMA_CONFLICT_LIMIT:
        diagnostics["conflicting_reference_ids"] = [
            ids[i] for i, v in enumerate(normalized) if v > SIGMA_CONFLICT_LIMIT
        ]
        diagnostics["weighted_ls_normalized_residuals"] = dict(zip(ids, normalized))
        raise ReferenceConflict(diagnostics)
    report = {
        "method": "WEIGHTED_MULTI_DISTANCE_V1",
        "status": "USER_CONFIRMED",
        "scale_mm_per_source_unit": scale,
        "reference_count": len(references),
        "reference_measurement_ids": ids,
        "references": [
            {
                "reference_id": r.reference_id,
                "scan_distance": r.scan_distance,
                "physical_distance_mm": r.physical_distance_mm,
                "sigma_mm": r.sigma_mm,
                "origin_type": "USER_MEASURED",
            }
            for r in references
        ],
        "quality": {
            "rms_mm": math.sqrt(sum(v * v for v in residual) / len(residual)),
            "max_normalized_residual": max(normalized),
            "residuals_mm": dict(zip(ids, residual)),
            "sigma_conflict_limit": SIGMA_CONFLICT_LIMIT,
        },
        "uncertainty": {
            "status": "CONDITIONAL_ON_USER_SUPPLIED_SIGMA",
            "scale_sigma_mm_per_source_unit": math.sqrt(1 / denom),
            "not_metrological_certification": True,
        },
        "warnings": [
            "INSTRUMENT_SYSTEMATIC_ERROR_NOT_ESTIMATED",
            "SPATIAL_SCAN_COVERAGE_NOT_EVALUATED",
            "NUMERICAL_CONFLICT_POLICY_PROVISIONAL",
        ],
    }
    return report
