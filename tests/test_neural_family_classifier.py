"""Classifier must abstain from untrained neural predictions."""
from __future__ import annotations

import math

import numpy as np
import pytest

from scan2cad_recovery.auto_family_classifier import classify_scan_geometry
from scan2cad_recovery.neural_family_classifier import (
    FAMILIES,
    NeuralFamilyClassifier,
    classify_family_neural,
)

pytestmark = pytest.mark.unit


def _make_cylinder(n: int = 512) -> np.ndarray:
    rng = np.random.default_rng(1)
    theta = rng.uniform(0, 2 * math.pi, n)
    z = rng.uniform(-1, 1, n)
    return np.stack([np.cos(theta), np.sin(theta), z], axis=1).astype(np.float32)


def test_missing_weights_uses_heuristic_even_at_zero_threshold():
    points = _make_cylinder()
    result = classify_family_neural(points, confidence_threshold=0.0)
    expected = classify_scan_geometry(points, min_confidence=0.0)

    expected_family = expected["predicted_family"]
    assert result["family"] == (expected_family if expected_family in FAMILIES else "GENERIC_FREEFORM")
    assert result["confidence"] == expected["confidence"]
    assert result["confidence_kind"] == "heuristic_score"
    assert result["method"] == "heuristic_fallback"
    assert result["model_available"] is False


def test_neural_only_request_fails_when_weights_are_missing():
    with pytest.raises(RuntimeError, match="NEURAL_MODEL_WEIGHTS_UNAVAILABLE"):
        classify_family_neural(_make_cylinder(), fallback_to_heuristic=False)


@pytest.mark.parametrize("threshold", [-0.1, 1.1, float("nan"), float("inf")])
def test_confidence_threshold_must_be_finite_and_in_range(threshold):
    with pytest.raises(ValueError, match="CONFIDENCE_THRESHOLD_OUT_OF_RANGE"):
        classify_family_neural(_make_cylinder(), confidence_threshold=threshold)


def test_compatibility_classifier_reports_heuristic_not_neural():
    result = NeuralFamilyClassifier(confidence_threshold=0.0).classify(_make_cylinder())
    assert result["family"] in FAMILIES
    assert result["method"] == "heuristic_fallback"
    assert result["model_available"] is False


def test_empty_input_is_rejected_by_geometry_classifier():
    with pytest.raises(ValueError, match="POINTS_MUST_BE_AT_LEAST_30_3D_COORDINATES"):
        classify_family_neural(np.empty((0, 3), dtype=np.float32))


def test_singleton_compatibility_accessor_is_stable():
    assert NeuralFamilyClassifier.get_instance() is NeuralFamilyClassifier.get_instance()
