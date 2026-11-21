"""Unit tests for geometric design intent recovery and constraint regularization."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.design_intent_engine import (
    snap_vector_to_canonical,
    snap_angle_to_standard,
    regularize_design_intent,
)

pytestmark = pytest.mark.unit


def test_snap_vector_to_canonical():
    # Slightly perturbed Z normal
    v = np.array([0.005, -0.004, 0.9999])
    snapped, was_snapped, dev_deg = snap_vector_to_canonical(v, max_angle_deg=2.0)
    assert was_snapped is True
    assert np.allclose(snapped, [0.0, 0.0, 1.0])
    assert dev_deg < 0.50

    # Perturbed negative X
    vx = np.array([-0.998, 0.012, -0.008])
    snapped_x, was_snapped_x, dev_x = snap_vector_to_canonical(vx, max_angle_deg=2.0)
    assert was_snapped_x is True
    assert np.allclose(snapped_x, [-1.0, 0.0, 0.0])

    # True 35-degree diagonal vector should NOT snap to orthogonal axis
    v_diag = np.array([1.0, 1.0, 1.0])
    _, was_snapped_diag, _ = snap_vector_to_canonical(v_diag, max_angle_deg=5.0)
    assert was_snapped_diag is False


def test_snap_angle_to_standard():
    angle, snapped, delta = snap_angle_to_standard(89.65, max_delta_deg=1.5)
    assert snapped is True
    assert angle == 90.0
    assert abs(delta - 0.35) < 1e-4

    angle_45, snapped_45, _ = snap_angle_to_standard(44.82, max_delta_deg=1.0)
    assert snapped_45 is True
    assert angle_45 == 45.0

    angle_zero, snapped_zero, _ = snap_angle_to_standard(-0.45, max_delta_deg=1.0)
    assert snapped_zero is True
    assert angle_zero == 0.0


def test_regularize_cad_ir_concentricity_and_normals():
    raw_ir = {
        "version": "1.0",
        "parameters": {
            "outer_diameter": 60.038,  # close to 60.0 on 0.05 grid
            "flange_thickness": 14.982,  # close to 15.0 on 0.05 grid
        },
        "features": [
            {
                "id": "base_cyl",
                "operation": "CYLINDER",
                "radius": 30.0,
                "height": 15.0,
                "origin": [0.0, 0.0, 0.0],
                "axis_direction": [0.002, 0.001, 0.9999],  # perturbed
            },
            {
                "id": "bore_cutter",
                "operation": "CYLINDER",
                "radius": 10.0,
                "height": 20.0,
                "origin": [0.04, -0.03, -2.0],  # 0.05 mm concentricity drift
                "axis_direction": [0.0, 0.0, 1.0],
            },
        ],
    }

    result = regularize_design_intent(raw_ir, max_angle_tol_deg=2.0, max_concentricity_dist_mm=0.2)
    assert result["status"] == "REGULARIZED"
    assert result["modifications_count"] >= 3

    reg_ir = result["regularized_cad_ir"]
    f1 = reg_ir["features"][0]
    f2 = reg_ir["features"][1]

    # Check normal snapped to [0, 0, 1]
    assert np.allclose(f1["axis_direction"], [0.0, 0.0, 1.0])

    # Check concentricity: f2 origin X and Y snapped to align with f1 (0.0, 0.0)
    assert abs(f2["origin"][0]) < 1e-6
    assert abs(f2["origin"][1]) < 1e-6
    assert f2["origin"][2] == -2.0  # Z untouched

    # Check grid snap on parameters
    assert reg_ir["parameters"]["outer_diameter"] == 60.05
    assert reg_ir["parameters"]["flange_thickness"] == 15.0
