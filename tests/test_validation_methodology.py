"""Tests for validation methodology, disjoint train/holdout splitting, and topology preservation (§S2C-413, §S2C-423)."""
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery import spline_fitting
pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_r18_spline_holdout_is_strictly_disjoint_and_out_of_sample():
    """R-18 (§S2C-413): Data used to fit spline must NOT be in holdout set.
    Altering only holdout geometry changes holdout residual without changing fitted params.
    """
    rng = np.random.default_rng(123)

    # 100 points around an ellipse
    theta = np.linspace(0, 2 * np.pi, 100, endpoint=False)
    xs = 50.0 * np.cos(theta) + rng.normal(0, 0.1, 100)
    ys = 30.0 * np.sin(theta) + rng.normal(0, 0.1, 100)
    zs = np.linspace(0.0, 10.0, 100)
    pts = np.column_stack([xs, ys, zs])

    fit1 = spline_fitting.fit_spline_profile(pts, target_control_points=16)

    assert fit1["validation_mode"] == "HOLDOUT_VALIDATION"
    assert fit1["holdout_validation_residual_rms_mm"] is not None
    train_ids = set(fit1["train_indices"])
    holdout_ids = set(fit1["holdout_indices"])
    assert train_ids.isdisjoint(holdout_ids), "Train and holdout sets must be strictly disjoint!"
    assert len(train_ids) + len(holdout_ids) == len(pts)

    # Now perturb ONLY the holdout points
    pts_perturbed = pts.copy()
    for h_idx in fit1["holdout_indices"]:
        pts_perturbed[h_idx, :2] += 25.0  # add 25mm offset to holdout only

    fit2 = spline_fitting.fit_spline_profile(pts_perturbed, target_control_points=16)

    # Fitted parameters (control points) must be IDENTICAL because training set was unchanged!
    assert fit1["parameters"]["spline_points"] == fit2["parameters"]["spline_points"], (
        "Fitted control points must NOT change when only holdout points are perturbed"
    )
    # But holdout residual MUST increase significantly!
    assert fit2["holdout_validation_residual_rms_mm"] > fit1["holdout_validation_residual_rms_mm"] + 5.0, (
        "Holdout residual must detect out-of-sample perturbation"
    )


def test_r18_small_dataset_reports_in_sample_residual_not_holdout():
    """R-18 (§S2C-413): Datasets with n < 20 points must report IN_SAMPLE_RESIDUAL, not pretend holdout."""
    pts_small = np.array([
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.1],
        [20.0, 0.0, 0.0],
        [0.0, 10.0, 0.1],
        [10.0, 10.0, 0.2],
        [20.0, 10.0, 0.1],
        [0.0, 20.0, 0.0],
        [10.0, 20.0, 0.1],
        [20.0, 20.0, 0.0],
        [5.0, 5.0, 0.3],
        [15.0, 5.0, 0.2],
        [5.0, 15.0, 0.2],
        [15.0, 15.0, 0.3],
        [2.0, 8.0, 0.1],
        [8.0, 2.0, 0.1],
        [12.0, 18.0, 0.2],
    ], dtype=np.float64)  # 16 points < 20

    res = spline_fitting.fit_wavy_surface(pts_small, degree=2, max_rms_mm=0.5)
    assert res["validation_mode"] == "IN_SAMPLE_RESIDUAL"
    assert res["holdout_validation_residual_rms_mm"] is None, (
        "Small dataset must NOT claim holdout validation residual"
    )


def test_r19_topological_metrics_and_hole_preservation():
    """R-19 (§S2C-423): Hole preservation is strict: missing hole cannot pass regardless of RMS."""
    from scan2cad_recovery import acceptance_validator

    pts = np.zeros((100, 3), dtype=np.float64)
    recon = {"length": 100.0, "width": 50.0, "thickness": 5.0, "hole_diameter": 5.0, "pitch_x": 50.0, "pitch_y": 24.0}
    # Proposal with only 3 holes instead of 4
    proposal_missing_hole = {
        "parameters": recon,
        "quality": {"hole_circles": [{"center": [0, 0]}, {"center": [1, 1]}, {"center": [2, 2]}]},
    }
    deviations = {"length": {"diff_mm": 0.01, "pass": True}}

    metrics = acceptance_validator._compute_scenario_metrics(
        pts, "PLATE_FOUR_HOLES", recon, proposal_missing_hole, deviations
    )

    assert "p95_residual_mm" in metrics
    assert "p99_residual_mm" in metrics
    assert "worst_region_residual_mm" in metrics
    assert metrics["topological_accuracy"] < 1.0
    assert metrics.get("holes_preserved") is False


def test_audit6_cmm_acceptance_metrics_do_not_claim_independent_holdout_or_brep():
    from scan2cad_recovery import acceptance_validator
    pts = np.zeros((100, 3), dtype=np.float64)
    recon = {"length": 50.0, "width": 20.0, "thickness": 4.0,
             "hole_diameter": 5.0, "pitch_x": 25.0, "pitch_y": 10.0}
    proposal = {"parameters": recon, "quality": {"hole_circles": [1, 2, 3, 4]}}
    metrics = acceptance_validator._compute_scenario_metrics(
        pts, "PLATE_FOUR_HOLES", recon, proposal, {})
    assert metrics["validation_mode"] == "IN_SAMPLE_SUBSAMPLED"
    assert metrics["independent_holdout_verified"] is False
    assert metrics["holdout_validation_residual_rms_mm"] is None
    assert metrics["subsampled_residual_rms_mm"] >= 0.0
    assert metrics["topology_verified_on_exported_brep"] is False
    assert metrics["topology_evidence_kind"] == "PARAMETER_AND_DETECTOR_PROXY_ONLY"
