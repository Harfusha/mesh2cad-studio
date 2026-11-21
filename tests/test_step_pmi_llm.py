"""Tests for suggest_pmi_from_geometry in step_pmi_exporter (Pillar 19)."""
from __future__ import annotations

import pytest
from scan2cad_recovery.step_pmi_exporter import suggest_pmi_from_geometry

pytestmark = pytest.mark.unit


def test_suggest_pmi_shaft():
    params = {"diameter": 25.0, "length": 100.0}
    pmi = suggest_pmi_from_geometry("CYLINDRICAL_SHAFT", params, timeout=0.5)
    assert isinstance(pmi, list)
    assert len(pmi) >= 2
    types = [item["type"] for item in pmi]
    assert "DIMENSIONAL_TOLERANCE" in types
    assert "GEOMETRIC_TOLERANCE" in types


def test_suggest_pmi_hollow_cylinder():
    params = {"outer_diameter": 40.0, "inner_diameter": 20.0, "height": 50.0}
    pmi = suggest_pmi_from_geometry("HOLLOW_CYLINDER", params, timeout=0.5)
    assert isinstance(pmi, list)
    features = [item["feature"] for item in pmi]
    assert any("BORE" in f or "CYLINDER" in f for f in features)


def test_suggest_pmi_flange():
    params = {"outer_diameter": 120.0, "thickness": 15.0}
    pmi = suggest_pmi_from_geometry("CIRCULAR_FLANGE", params, timeout=0.5)
    assert isinstance(pmi, list)
    assert len(pmi) >= 1


def test_suggest_pmi_generic():
    params = {"width": 50.0, "height": 30.0}
    pmi = suggest_pmi_from_geometry("GENERAL_ARBITRARY", params, timeout=0.5)
    assert isinstance(pmi, list)
    assert len(pmi) >= 1
