"""Typed answers for persisted, localized surface-evidence questions."""
from __future__ import annotations

from typing import Any

import pytest

from scan2cad_recovery.question_contracts import validate_surface_question_answer

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("answer", [
    {"intent": "ADD_SCAN", "asset_id": "asset-2"},
    {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 2.4},
    {"intent": "KNOWN_DIMENSION", "feature": "HOLE_DIAMETER", "value_mm": 4.0},
    {"intent": "INTENTIONAL_OPEN_BOUNDARY", "details": "Zadní strana je otevřená."},
])
def test_surface_question_accepts_specific_actionable_answers(answer: Any) -> None:
    assert validate_surface_question_answer(answer) == answer


@pytest.mark.parametrize("answer", [
    None,
    [],
    {"intent": "ADD_SCAN"},
    {"intent": "ADD_SCAN", "asset_id": ""},
    {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 0},
    {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": float("nan")},
    {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 10**400},
    {"intent": "KNOWN_DIMENSION", "feature": "OTHER", "value_mm": 2.0},
    {"intent": "KNOWN_DIMENSION", "feature": [], "value_mm": 2.0},
    {"intent": "INTENTIONAL_OPEN_BOUNDARY", "details": " "},
    {"intent": "INTENTIONAL_OPEN_BOUNDARY", "details": "open", "fabricated_geometry": True},
    {"intent": "UNSUPPORTED", "details": "guess"},
])
def test_surface_question_rejects_incomplete_or_untrusted_answers(answer: Any) -> None:
    with pytest.raises(ValueError, match="SURFACE_QUESTION_ANSWER_INVALID"):
        validate_surface_question_answer(answer)
