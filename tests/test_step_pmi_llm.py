"""Tests for suggest_pmi_from_geometry in step_pmi_exporter (Pillar 19)."""
from __future__ import annotations

import pytest
from scan2cad_recovery.step_pmi_exporter import suggest_pmi_from_geometry

pytestmark = pytest.mark.unit


@pytest.fixture
def local_model_unavailable(monkeypatch):
    prompts = []

    def unavailable(prompt, *args, **kwargs):
        prompts.append(prompt)
        return None

    monkeypatch.setattr("scan2cad_recovery.llm_copilot.ask_local_llm", unavailable)
    return prompts


def test_suggest_pmi_shaft(local_model_unavailable):
    params = {"diameter": 25.0, "length": 100.0}
    pmi = suggest_pmi_from_geometry("CYLINDRICAL_SHAFT", params, timeout=0.5)
    assert isinstance(pmi, list)
    assert len(pmi) >= 2
    types = [item["type"] for item in pmi]
    assert "DIMENSIONAL_TOLERANCE" in types
    assert "GEOMETRIC_TOLERANCE" in types
    form = next(item for item in pmi if item["type"] == "GEOMETRIC_TOLERANCE")
    assert form["characteristic"] == "CYLINDRICITY"
    assert "datum" not in form


def test_suggest_pmi_hollow_cylinder(local_model_unavailable):
    params = {"outer_diameter": 40.0, "inner_diameter": 20.0, "height": 50.0}
    pmi = suggest_pmi_from_geometry("HOLLOW_CYLINDER", params, timeout=0.5)
    assert isinstance(pmi, list)
    features = [item["feature"] for item in pmi]
    assert any("BORE" in f or "CYLINDER" in f for f in features)
    form = next(item for item in pmi if item["type"] == "GEOMETRIC_TOLERANCE")
    assert form["characteristic"] == "CYLINDRICITY"
    assert "datum" not in form
    assert all(item.get("characteristic") != "CONCENTRICITY" for item in pmi)


def test_suggest_pmi_flange(local_model_unavailable):
    params = {"outer_diameter": 120.0, "thickness": 15.0}
    pmi = suggest_pmi_from_geometry("CIRCULAR_FLANGE", params, timeout=0.5)
    assert isinstance(pmi, list)
    assert len(pmi) >= 1
    form = next(item for item in pmi if item["type"] == "GEOMETRIC_TOLERANCE")
    assert form["characteristic"] == "FLATNESS"
    assert "datum" not in form


def test_suggest_pmi_generic(local_model_unavailable):
    params = {"width": 50.0, "height": 30.0}
    pmi = suggest_pmi_from_geometry("GENERAL_ARBITRARY", params, timeout=0.5)
    assert isinstance(pmi, list)
    assert len(pmi) >= 1
    form = next(item for item in pmi if item["type"] == "GEOMETRIC_TOLERANCE")
    assert form["characteristic"] == "FLATNESS"
    assert "datum" not in form


def test_suggestion_prompt_disclaims_provenance_and_unverified_values(local_model_unavailable):
    suggest_pmi_from_geometry("GENERAL_ARBITRARY", {"width": 50.0})
    prompt = local_model_unavailable[0]
    assert "review-only" in prompt
    assert "Values and fit classes are unverified" in prompt
    assert "do not claim standard compliance, cite or invent sources" in prompt
    assert "input has no datum definitions" in prompt
