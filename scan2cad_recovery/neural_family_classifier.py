"""Family-classification compatibility API.

No trained PointNet weights are shipped. Requests therefore use the existing
deterministic geometry classifier and never score randomly initialized weights.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

FAMILIES = [
    "CYLINDRICAL_SHAFT",
    "STEPPED_ROTARY_SHAFT",
    "RECTANGULAR_BLOCK",
    "ANGLE_BRACKET_L",
    "CIRCULAR_FLANGE",
    "HOLLOW_CYLINDER",
    "CONICAL_PART",
    "GENERIC_FREEFORM",
]


def _heuristic_result(
    points: np.ndarray, confidence_threshold: float
) -> dict[str, Any]:
    from .auto_family_classifier import classify_scan_geometry

    result = classify_scan_geometry(points, min_confidence=confidence_threshold)
    predicted = str(result["predicted_family"])
    family = predicted if predicted in FAMILIES else "GENERIC_FREEFORM"
    return {
        "status": result["status"],
        "family": family,
        "predicted_family": predicted,
        "confidence": float(result["confidence"]),
        "confidence_kind": "heuristic_score",
        "method": "heuristic_fallback",
        "model_available": False,
        "device": "cpu",
        "rationale": result["rationale"],
        "ranked_hypotheses": result["ranked_hypotheses"],
    }


class NeuralFamilyClassifier:
    """Compatibility wrapper; falls back because no trained weights are installed."""

    _instance: NeuralFamilyClassifier | None = None

    def __init__(
        self, confidence_threshold: float = 0.60, n_input_points: int = 512
    ) -> None:
        if (
            not math.isfinite(confidence_threshold)
            or not 0.0 <= confidence_threshold <= 1.0
        ):
            raise ValueError("CONFIDENCE_THRESHOLD_OUT_OF_RANGE")
        self.confidence_threshold = confidence_threshold
        self.n_input_points = n_input_points

    def classify(self, points: np.ndarray) -> dict[str, Any]:
        return _heuristic_result(points, self.confidence_threshold)

    @classmethod
    def get_instance(cls) -> NeuralFamilyClassifier:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance


def classify_family_neural(
    points: np.ndarray,
    confidence_threshold: float = 0.60,
    fallback_to_heuristic: bool = True,
) -> dict[str, Any]:
    """Use deterministic geometry evidence until a trained model is installed."""
    if (
        not math.isfinite(confidence_threshold)
        or not 0.0 <= confidence_threshold <= 1.0
    ):
        raise ValueError("CONFIDENCE_THRESHOLD_OUT_OF_RANGE")
    if not fallback_to_heuristic:
        raise RuntimeError("NEURAL_MODEL_WEIGHTS_UNAVAILABLE")
    return _heuristic_result(points, confidence_threshold)
