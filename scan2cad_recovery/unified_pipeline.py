"""Unified adaptive scan analysis and multi-algorithmic pipeline conforming to Master Spec v10.0 §32."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import numpy as np

from .adaptive.contracts import TargetProfile
from .adaptive.pipeline import AdaptiveReconstructionPipeline
from .assembly_separator import segment_assembly_scan
from .learned_denoiser import denoise_point_cloud
from .neural_family_classifier import classify_family_neural


def run_unified_scan_to_cad(
    scan_points: np.ndarray,
    output_dir: Path | str,
    base_name: str = "scan2cad_model",
    target_family: str | None = None,
    tolerance_band_mm: float = 0.05,
    reference_photos: list[dict[str, Any]] | None = None,
    profile: TargetProfile | str = TargetProfile.BALANCED,
) -> dict[str, Any]:
    """Execute unified adaptive reconstruction pipeline across available sensors and representations.

    Scale, units, observed surfaces, and a validated CAD body must be confirmed
    before CAD, metrology, DFM, CNC, or print outputs are safe to generate.
    """
    points = np.asarray(scan_points, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 30:
        raise ValueError("INSUFFICIENT_SCAN_POINTS")
    if not np.isfinite(points).all():
        raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    # Run adaptive multi-algorithmic pipeline
    if isinstance(profile, str):
        try:
            profile = TargetProfile(profile)
        except Exception:
            profile = TargetProfile.BALANCED

    adaptive_pipe = AdaptiveReconstructionPipeline()
    adaptive_result = adaptive_pipe.run(
        scan_points=points.astype(np.float32),
        reference_photos=reference_photos,
        scale_verified=False,  # Unverified scale until calibration gate is passed
        profile=profile,
    )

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

    # Format adaptive candidates
    serialized_candidates = [
        {
            "id": c.id,
            "representation": c.representation.value,
            "confidence": round(float(c.confidence), 3),
            "is_solid": c.is_solid,
            "metrics": c.metrics,
        }
        for c in adaptive_result.candidates
    ]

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
        # Adaptive extensions
        "adaptive_status": adaptive_result.status,
        "adaptive_candidates": serialized_candidates,
        "adaptive_action_trace": adaptive_result.action_trace,
        "adaptive_quality_metrics": adaptive_result.quality_metrics,
        "adaptive_step_count": adaptive_result.step_count,
    }
