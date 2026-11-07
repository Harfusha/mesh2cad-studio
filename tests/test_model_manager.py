"""Unit tests for Local AI Model Manager and CAD IR generation (§32)."""
from __future__ import annotations
import pytest
from scan2cad_recovery.model_manager import (
    ModelRegistry,
    ModelEntry,
    IntentInterpreter,
    HypothesisGenerator,
    CadIrGenerator,
    RepairLoop,
)


def test_model_registry_defaults():
    reg = ModelRegistry()
    assert "qwen2.5-coder-7b-local" in reg.models
    assert "deterministic-rule-engine" in reg.models
    model = reg.get_verified_model()
    assert model.verified is True
    assert model.context_size >= 8192


def test_intent_interpreter_plate():
    res = IntentInterpreter.interpret("Create an 80 by 40 mounting plate with 5mm thickness and four 5mm holes")
    assert res["family"] == "PLATE_FOUR_HOLES"
    assert res["parameters"]["length"] == 80.0
    assert res["parameters"]["width"] == 40.0
    assert res["parameters"]["thickness"] == 5.0
    assert res["confidence"] > 0.8


def test_intent_interpreter_sleeve():
    res = IntentInterpreter.interpret("Reconstruct an annular sleeve bushing with outer radius 15mm, bore 6mm, height 16mm")
    assert res["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert res["parameters"]["outer_radius"] == 15.0
    assert res["parameters"]["bore_radius"] == 6.0
    assert res["parameters"]["height"] == 16.0


def test_intent_interpreter_guard():
    res = IntentInterpreter.interpret("Design a non-contact clearance guard frame around the scanned obstacle")
    assert res["family"] == "DESIGN_AROUND_GUARD"
    assert "clearance_mm" in res["parameters"]


def test_hypothesis_generator():
    obs = [
        {"type": "DETECTED_FAMILY", "family": "PLATE_FOUR_HOLES", "confidence": 0.95, "details": {"length": 80}},
        {"type": "DETECTED_FAMILY", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "confidence": 0.7, "details": {"outer_radius": 15}},
    ]
    hyps = HypothesisGenerator.generate_hypotheses(obs)
    assert len(hyps) == 2
    assert hyps[0]["family"] == "PLATE_FOUR_HOLES"
    assert hyps[0]["confidence"] == 0.95


def test_cad_ir_generator():
    ir_plate = CadIrGenerator.generate_ir("PLATE_FOUR_HOLES", {"length": 80, "width": 40, "thickness": 5, "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24})
    assert ir_plate["family"] == "PLATE_FOUR_HOLES"
    assert len(ir_plate["features"]) == 2
    assert ir_plate["result_feature_id"] == "holes"

    ir_sleeve = CadIrGenerator.generate_ir("COAXIAL_THROUGH_BORE_SLEEVE", {"outer_radius": 15, "bore_radius": 6, "height": 16})
    assert ir_sleeve["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert ir_sleeve["features"][0]["operation"] == "REVOLVE"


def test_repair_loop():
    # Hole pitch exceeding body size
    bad_params = {"length": 80.0, "width": 40.0, "thickness": 5.0, "hole_diameter": 5.0, "pitch_x": 85.0, "pitch_y": 24.0}
    repaired = RepairLoop.repair_parameters("PLATE_FOUR_HOLES", bad_params)
    assert repaired["valid"] is False
    assert len(repaired["corrections_made"]) > 0
    assert repaired["repaired_parameters"]["pitch_x"] < 80.0

    # Sleeve bore exceeding outer radius
    bad_sleeve = {"outer_radius": 10.0, "bore_radius": 12.0, "height": 15.0}
    repaired_s = RepairLoop.repair_parameters("COAXIAL_THROUGH_BORE_SLEEVE", bad_sleeve)
    assert repaired_s["repaired_parameters"]["bore_radius"] < repaired_s["repaired_parameters"]["outer_radius"]
