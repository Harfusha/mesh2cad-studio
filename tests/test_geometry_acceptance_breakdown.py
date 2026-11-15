"""Tests for geometry acceptance residual breakdown and holdout validation (§38–41, S2C-320 / T3-20)."""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pytest

from scan2cad_recovery.spline_fitting import (
    fit_wavy_surface,
    fit_spline_profile,
)
from scan2cad_recovery.acceptance_validator import (
    validate_physical_acceptance_dataset,
)
pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parent.parent


def test_wavy_surface_train_and_holdout_residual_breakdown():
    """Verify surface fitting returns separate train and holdout residuals."""
    xs = np.linspace(-10, 10, 15)
    ys = np.linspace(-10, 10, 15)
    gx, gy = np.meshgrid(xs, ys)
    # Underlying smooth surface
    gz = 0.02 * np.sin(0.2 * gx) * np.cos(0.2 * gy)
    pts = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])

    res = fit_wavy_surface(pts, degree=3, max_rms_mm=0.05, holdout_ratio=0.2)
    assert "train_fit_residual_rms_mm" in res
    assert "holdout_validation_residual_rms_mm" in res
    assert "topological_accuracy" in res
    assert "fit_confidence" in res
    assert res["train_fit_residual_rms_mm"] <= 0.05
    assert res["holdout_validation_residual_rms_mm"] <= 0.05
    assert res["topological_accuracy"] == 1.0
    assert 0.0 <= res["fit_confidence"] <= 1.0


def test_surface_fitting_detects_overfitting_on_holdout():
    """Verify that noisy holdout points are not masked by low train fitting error."""
    rng = np.random.default_rng(42)
    xs = np.linspace(-5, 5, 10)
    ys = np.linspace(-5, 5, 10)
    gx, gy = np.meshgrid(xs, ys)
    gz = 0.01 * (gx**2 + gy**2)
    pts = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])

    # Inject substantial noise only on holdout points (every 5th point)
    holdout_indices = np.arange(0, len(pts), 5)
    pts[holdout_indices, 2] += rng.normal(0.5, 0.1, size=len(holdout_indices))

    res = fit_wavy_surface(pts, degree=2, max_rms_mm=0.1, holdout_ratio=0.2)
    # Train RMS should be substantially lower than holdout RMS
    assert res["train_fit_residual_rms_mm"] < res["holdout_validation_residual_rms_mm"]
    # Fail-closed: overall status is TOLERANCE_EXCEEDED because holdout failed
    assert res["status"] == "TOLERANCE_EXCEEDED"
    assert res["within_tolerance"] is False


def test_spline_profile_residual_metrics():
    """Verify B-spline contour fitting includes residual and confidence breakdown."""
    theta = np.linspace(0, 2 * np.pi, 80, endpoint=False)
    x = 25.0 * np.cos(theta)
    y = 12.0 * np.sin(theta)
    z = np.linspace(0, 5, 80)
    pts = np.column_stack([x, y, z])

    res = fit_spline_profile(pts, target_control_points=12)
    assert "train_fit_residual_rms_mm" in res
    assert "holdout_validation_residual_rms_mm" in res
    assert "topological_accuracy" in res
    assert "fit_confidence" in res
    assert res["topological_accuracy"] == 1.0


def test_physical_acceptance_dataset_residual_and_confidence():
    """Verify acceptance validation report contains separated train/holdout metrics."""
    evidence_dir = ROOT / "evidence" / "physical_scans"
    cmm_report = evidence_dir / "cmm_inspection_report.json"
    assert evidence_dir.is_dir()
    assert cmm_report.is_file()

    val_report = validate_physical_acceptance_dataset(evidence_dir, cmm_report)
    assert val_report["stratified_holdout_evaluated"] is False
    assert val_report["independent_holdout_verified"] is False
    assert val_report["mean_holdout_validation_residual_rms_mm"] is None
    assert "mean_subsampled_residual_rms_mm" in val_report
    assert "mean_train_fit_residual_rms_mm" in val_report
    assert "mean_holdout_validation_residual_rms_mm" in val_report
    assert "topological_accuracy" in val_report
    assert "fit_confidence" in val_report

    # Individual scenario metrics
    for item in val_report["results"]:
        if item.get("status") == "ACCEPTED":
            assert "train_fit_residual_rms_mm" in item
            assert item["holdout_validation_residual_rms_mm"] is None
            assert item["validation_mode"] == "IN_SAMPLE_SUBSAMPLED"
            assert "subsampled_residual_rms_mm" in item
            assert item["topology_verified_on_exported_brep"] is False
            assert "topological_accuracy" in item
            assert "fit_confidence" in item
