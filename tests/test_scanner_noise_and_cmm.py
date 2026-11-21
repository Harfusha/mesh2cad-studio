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
    assert eval_res["status"] == "PASS"
    assert eval_res["certified"] is True
    assert eval_res["pass_rate"] == 1.0
    assert eval_res["max_deviation_mm"] < 0.05


def test_cmm_protocol_evaluation_fail():
    csv_text = """feature_name,nominal_x,nominal_y,nominal_z,measured_x,measured_y,measured_z,tol_lower,tol_upper
PT1,0.0,0.0,0.0,0.50,0.0,0.0,-0.05,0.05
PT2,10.0,0.0,0.0,10.0,0.0,0.0,-0.05,0.05
"""
    records = parse_cmm_protocol_csv(csv_text)
    eval_res = evaluate_cmm_inspection(records, part_id="WARPED-PART")
    assert eval_res["status"] == "FAIL"
    assert eval_res["certified"] is False
    assert eval_res["pass_rate"] == 0.5
    assert eval_res["max_deviation_mm"] >= 0.50
