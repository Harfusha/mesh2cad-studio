"""Fail-closed tests for independent holdout reporting."""

import pytest

from scan2cad_recovery.acceptance_validator import _independent_holdout_verified

pytestmark = pytest.mark.unit


def test_holdout_claim_requires_evaluated_residuals():
    base = {
        "dataset_class": "real-measured-independent",
        "accepted_count": 15,
        "required_count": 15,
        "stratified_holdout_evaluated": False,
        "mean_holdout_validation_residual_rms_mm": None,
    }
    assert _independent_holdout_verified(**base) is False

    evaluated = {
        **base,
        "stratified_holdout_evaluated": True,
        "mean_holdout_validation_residual_rms_mm": 0.01,
    }
    assert _independent_holdout_verified(**evaluated) is True
    assert (
        _independent_holdout_verified(**{**evaluated, "dataset_class": "synthetic"})
        is False
    )


@pytest.mark.parametrize("residual", [None, float("nan"), float("inf"), -0.01, True])
def test_holdout_claim_rejects_missing_or_invalid_residuals(residual):
    assert (
        _independent_holdout_verified(
            dataset_class="real-measured-independent",
            accepted_count=15,
            required_count=15,
            stratified_holdout_evaluated=True,
            mean_holdout_validation_residual_rms_mm=residual,
        )
        is False
    )
