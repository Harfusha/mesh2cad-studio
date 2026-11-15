from __future__ import annotations

import importlib
import importlib.util
import math

import numpy as np
import pytest
pytestmark = pytest.mark.unit


def _fit_evidence_builder():
    module_name = "scan2cad_recovery.shaft_fit_evidence"
    spec = importlib.util.find_spec(module_name)
    assert spec is not None, "shaft reconstruction must expose sampled fit evidence"
    return importlib.import_module(module_name).build_radial_fit_evidence


def test_radial_fit_evidence_reports_residual_spread_and_angular_support():
    build_evidence = _fit_evidence_builder()
    angles = np.arange(24, dtype=float) * (2.0 * math.pi / 24.0)
    radii = np.linspace(9.8, 10.2, len(angles))

    evidence = build_evidence(radii, angles, 10.0)

    assert evidence["support_point_count"] == 24
    assert evidence["fit_residual_rms_mm"] == pytest.approx(
        np.sqrt(np.mean((radii - 10.0) ** 2)), abs=1e-6
    )
    assert evidence["fit_residual_p95_mm"] == pytest.approx(
        np.percentile(np.abs(radii - 10.0), 95), abs=1e-6
    )
    assert evidence["angular_bins_covered"] == 24
    assert evidence["angular_bin_count"] == 24
    assert evidence["angular_coverage_degrees"] == pytest.approx(345.0)
    assert evidence["confidence"] == "NOT_CALIBRATED"
    assert evidence["uncertainty_basis"] == "RADIAL_RESIDUAL_SPREAD_AND_ANGULAR_SUPPORT"


@pytest.mark.parametrize(
    "radii,angles,radius",
    [
        ([], [], 1.0),
        ([1.0], [float("nan")], 1.0),
        ([1.0], [0.0], 0.0),
    ],
)
def test_radial_fit_evidence_rejects_invalid_samples(radii, angles, radius):
    build_evidence = _fit_evidence_builder()
    with pytest.raises(ValueError, match="INVALID_SHAFT_FIT_EVIDENCE"):
        build_evidence(radii, angles, radius)
