"""Unit tests for intelligent feature standardization and ISO tooling alignment."""
from __future__ import annotations

import pytest
from scan2cad_recovery.feature_standardizer import (
    standardize_hole_diameter,
    standardize_plate_thickness,
    standardize_shaft_diameter,
    standardize_cad_parameters,
)
from scan2cad_recovery.cad_copilot import CadCopilot

pytestmark = pytest.mark.unit


def test_standardize_hole_diameter_m6_clearance():
    # 6.58 mm is close to ISO 273 M6 medium clearance hole (6.6 mm)
    res = standardize_hole_diameter(6.58, max_search_delta_mm=0.5)
    assert res["status"] == "STANDARDIZED"
    assert res["recommended"] is not None
    rec = res["recommended"]
    assert rec["standard_value_mm"] in (6.4, 6.6)
    assert rec["deviation_mm"] < 0.15
    assert rec["confidence"] > 0.70
    assert "ISO 273 M6" in rec["rationale"]


def test_standardize_hole_diameter_tap_drill():
    # 4.98 mm is a standard M6 tap drill (5.0 mm)
    res = standardize_hole_diameter(4.98, max_search_delta_mm=0.3)
    assert res["status"] == "STANDARDIZED"
    rec = res["recommended"]
    assert rec["standard_value_mm"] == 5.0
    assert "M6" in rec["standard_id"]
    assert "závit" in rec["rationale"].lower()


def test_standardize_plate_thickness():
    # 4.88 mm is standard 5.0 mm cold rolled sheet
    res = standardize_plate_thickness(4.88, max_search_delta_mm=0.5)
    assert res["status"] == "STANDARDIZED"
    assert res["recommended"]["standard_value_mm"] == 5.0
    assert "EN 10051" in res["recommended"]["rationale"]

    # 15.12 mm is standard 15.0 mm plate
    res2 = standardize_plate_thickness(15.12, max_search_delta_mm=0.5)
    assert res2["status"] == "STANDARDIZED"
    assert res2["recommended"]["standard_value_mm"] == 15.0


def test_standardize_shaft_diameter():
    # 19.97 mm is a 20.0 mm precision shaft journal
    res = standardize_shaft_diameter(19.97, max_search_delta_mm=0.4)
    assert res["status"] == "STANDARDIZED"
    assert res["recommended"]["standard_value_mm"] == 20.0
    assert "ISO 286" in res["recommended"]["rationale"]


def test_standardize_cad_parameters_plate():
    params = {
        "length": 120.0,
        "width": 80.0,
        "thickness": 4.91,
        "hole_diameter": 6.64,
        "pitch_x": 90.0,
        "pitch_y": 50.0,
    }
    std = standardize_cad_parameters("PLATE_FOUR_HOLES", params, max_deviation_mm=0.5)
    assert std["applied_rules_count"] == 2
    p = std["standardized_parameters"]
    assert p["thickness"] == 5.0
    assert p["hole_diameter"] == 6.6
    assert p["length"] == 120.0  # untouched


def test_cad_copilot_standardization_flow():
    params = {
        "length": 100.0,
        "width": 60.0,
        "thickness": 9.88,
        "hole_diameter": 8.95,
    }
    reply = CadCopilot.tune_or_consult(
        "Zarovnej rozměry děr a tloušťky na standardní normy",
        family="PLATE_FOUR_HOLES",
        current_parameters=params,
    )
    assert reply["action"] == "UPDATE_PARAMETERS"
    assert "standardizace rozměrů" in reply["reply"].lower()
    assert reply["parameters"]["thickness"] == 10.0
    assert reply["parameters"]["hole_diameter"] == 9.0  # ISO 273 M8 medium
