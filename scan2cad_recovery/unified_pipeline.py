"""Review-only scan analysis; manufacturing exports need validated geometry."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from .assembly_separator import segment_assembly_scan
from .learned_denoiser import denoise_point_cloud
from .neural_family_classifier import classify_family_neural


def run_unified_scan_to_cad(
    scan_points: np.ndarray,
    output_dir: Path | str,
    base_name: str = "scan2cad_model",
    target_family: str | None = None,
    tolerance_band_mm: float = 0.05,
) -> dict[str, Any]:
    """Analyze a scan and stop before creating unverified engineering artifacts.

    Scale, units, observed surfaces, and a validated CAD body must be confirmed
    before CAD, metrology, DFM, CNC, or print outputs are safe to generate.
    """
    points = np.asarray(scan_points, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 30:
        raise ValueError("INSUFFICIENT_SCAN_POINTS")
    if not np.isfinite(points).all():
        raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    cleaned = denoise_point_cloud(points.astype(np.float32), noise_scale=0.2, n_passes=1)
    assembly = segment_assembly_scan(np.asarray(cleaned, dtype=np.float64), cluster_tolerance_mm=5.0)

    if target_family is None:
        classification = classify_family_neural(cleaned, fallback_to_heuristic=True)
        family = classification["family"]
        confidence = float(classification["confidence"])
        method = classification["method"]
    else:
        family = target_family
        confidence = 1.0
        method = "manual_override"

    return {
        "status": "REVIEW_REQUIRED",
        "review_reason": "CONFIRMED_SCALE_AND_VALIDATED_MESH_REQUIRED",
        "raw_point_count": len(points),
        "clean_point_count": len(cleaned),
        "detected_family": family,
        "classification_confidence": round(confidence, 3),
        "classification_method": method,
        "manufacturing_exports_available": False,
        "assembly_body_count": assembly["body_count"],
        "semantic_segmentation": {
            "status": "UNAVAILABLE",
            "reason": "TRAINED_WEIGHTS_UNAVAILABLE",
        },
        "exported_artifacts": {},
    }
