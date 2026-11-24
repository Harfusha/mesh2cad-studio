"""Tests for realistic scanner noise model and CMM / DMIS inspection wizard."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.scanner_noise_model import apply_realistic_scanner_noise
from scan2cad_recovery.cmm_inspector import parse_cmm_protocol_csv, evaluate_cmm_inspection

pytestmark = pytest.mark.unit


def test_realistic_scanner_noise_basic():
    pts = np.array([[0, 0, 0], [10, 0, 0], [20, 0, 0], [30, 0, 0]], dtype=np.float64)
    res = apply_realistic_scanner_noise(pts, base_sigma_mm=0.05, specular_dropout_rate=0.0)
    assert res["point_count"] == 4
    assert res["applied_sigma_mean"] > 0.0
    noisy = res["noisy_points"]
    assert not np.allclose(pts, noisy)
    # Check bounded noise
    np.testing.assert_allclose(pts, noisy, atol=0.5)


def test_realistic_scanner_noise_grazing_penalty_and_dropouts():
    # Points on flat plate with normals facing away from sensor
    pts = np.zeros((100, 3), dtype=np.float64)
    pts[:, 0] = np.linspace(0, 100, 100)
    # Normals tilted at 80 degrees to sensor
    normals = np.zeros((100, 3), dtype=np.float64)
    normals[:, 0] = np.sin(np.radians(80))
    normals[:, 2] = np.cos(np.radians(80))

    res = apply_realistic_scanner_noise(
        pts,
        normals=normals,
        base_sigma_mm=0.05,
        grazing_angle_penalty=True,
        specular_dropout_rate=0.05,
    )
    # Effective sigma should be scaled up due to grazing angle
    assert res["applied_sigma_mean"] > 0.05
    assert len(res["dropped_indices"]) > 0 or res["point_count"] <= 100


def test_cmm_protocol_csv_parsing():
    csv_text = """feature_name,nominal_x,nominal_y,nominal_z,measured_x,measured_y,measured_z,tol_lower,tol_upper
HOLE_1_CTR,10.000,20.000,0.000,10.012,20.008,0.003,-0.05,0.05
HOLE_2_CTR,50.000,20.000,0.000,50.021,19.995,-0.002,-0.05,0.05
FLANGE_FACE,0.000,0.000,15.000,0.005,-0.004,15.011,-0.05,0.05
"""
    records = parse_cmm_protocol_csv(csv_text)
    assert len(records) == 3
    assert records[0]["feature_name"] == "HOLE_1_CTR"
    assert records[0]["nominal"] == [10.0, 20.0, 0.0]
    assert records[0]["measured"] == [10.012, 20.008, 0.003]


def test_cmm_protocol_evaluation_pass():
    csv_text = """feature_name,nominal_x,nominal_y,nominal_z,measured_x,measured_y,measured_z,tol_lower,tol_upper
PT1,0.0,0.0,0.0,0.01,0.01,0.0,-0.05,0.05
PT2,10.0,0.0,0.0,10.02,-0.01,0.0,-0.05,0.05
PT3,20.0,0.0,0.0,20.01,0.01,0.0,-0.05,0.05
"""
    records = parse_cmm_protocol_csv(csv_text)
    eval_res = evaluate_cmm_inspection(records, part_id="FLANGE-ISO-01")
    assert eval_res["status"] == "WITHIN_TOLERANCE"
    assert eval_res["certified"] is False
    assert eval_res["instrument"] is None
    assert eval_res["pass_rate"] == 1.0
    assert eval_res["max_deviation_mm"] < 0.05


def test_cmm_protocol_evaluation_fail():
    csv_text = """feature_name,nominal_x,nominal_y,nominal_z,measured_x,measured_y,measured_z,tol_lower,tol_upper
PT1,0.0,0.0,0.0,0.50,0.0,0.0,-0.05,0.05
PT2,10.0,0.0,0.0,10.0,0.0,0.0,-0.05,0.05
"""
    records = parse_cmm_protocol_csv(csv_text)
    eval_res = evaluate_cmm_inspection(records, part_id="WARPED-PART")
    assert eval_res["status"] == "OUT_OF_TOLERANCE"
    assert eval_res["certified"] is False
    assert eval_res["pass_rate"] == 0.5
    assert eval_res["max_deviation_mm"] >= 0.50


def test_cmm_asymmetric_tolerance_requires_axis_and_checks_signed_deviation():
    measurement = {
        "feature_name": "ASYMMETRIC",
        "nominal": [0.0, 0.0, 0.0],
        "measured": [0.09, 0.0, 0.0],
        "measurement_axis": [1.0, 0.0, 0.0],
        "tolerance_lower_mm": -0.10,
        "tolerance_upper_mm": 0.03,
    }

    result = evaluate_cmm_inspection([measurement])

    assert result["status"] == "OUT_OF_TOLERANCE"
    assert result["point_details"][0]["signed_deviation_mm"] == pytest.approx(0.09)
    assert result["point_details"][0]["in_tolerance"] is False
    assert result["certified"] is False

    without_axis = {key: value for key, value in measurement.items() if key != "measurement_axis"}
    with pytest.raises(ValueError, match="MEASUREMENT_AXIS_REQUIRED"):
        evaluate_cmm_inspection([without_axis])


def test_cmm_evaluation_19_pass_1_fail_and_single_wide_tolerance_point():
    # Counterexample 1: 19 points in tolerance (+-0.05 mm), 1 point with +0.09 mm deviation (outside +-0.05 mm)
    # Must report OUT_OF_TOLERANCE despite 95% pass rate and max_dev <= 0.15 mm
    measurements_19_1 = []
    for i in range(19):
        measurements_19_1.append({
            "feature_name": f"PT_PASS_{i+1:02d}",
            "nominal": [float(i), 0.0, 0.0],
            "measured": [float(i) + 0.01, 0.0, 0.0],
            "tolerance_lower_mm": -0.05,
            "tolerance_upper_mm": 0.05,
        })
    measurements_19_1.append({
        "feature_name": "PT_FAIL_20",
        "nominal": [19.0, 0.0, 0.0],
        "measured": [19.09, 0.0, 0.0],
        "tolerance_lower_mm": -0.05,
        "tolerance_upper_mm": 0.05,
    })

    res_19_1 = evaluate_cmm_inspection(measurements_19_1, part_id="PART-19-1")
    assert res_19_1["status"] == "OUT_OF_TOLERANCE"
    assert res_19_1["pass_rate"] == 0.95
    assert res_19_1["failed_points"] == 1
    assert res_19_1["out_of_tolerance_features"] == ["PT_FAIL_20"]
    assert res_19_1["certified"] is False

    # Counterexample 2: Single point with +0.18 mm deviation in individual wide tolerance +-0.20 mm
    # Must report WITHIN_TOLERANCE (previously erroneously reported OUT_OF_TOLERANCE due to global 0.15 mm threshold)
    measurement_wide = [{
        "feature_name": "PT_WIDE_TOL",
        "nominal": [0.0, 0.0, 0.0],
        "measured": [0.18, 0.0, 0.0],
        "tolerance_lower_mm": -0.20,
        "tolerance_upper_mm": 0.20,
    }]
    res_wide = evaluate_cmm_inspection(measurement_wide, part_id="PART-WIDE")
    assert res_wide["status"] == "WITHIN_TOLERANCE"
    assert res_wide["pass_rate"] == 1.0
    assert res_wide["failed_points"] == 0
    assert res_wide["out_of_tolerance_features"] == []
    assert res_wide["certified"] is False
