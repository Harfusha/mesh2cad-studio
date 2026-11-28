"""Strict payload validation for persisted clarification questions."""

from __future__ import annotations

import math
import numbers
from typing import Any


def validate_surface_question_answer(answer: Any) -> dict[str, Any]:
    """Validate an actionable surface-topology answer without treating it as measured geometry."""
    if not isinstance(answer, dict) or not isinstance(answer.get("intent"), str):
        raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")

    intent = answer["intent"]
    if intent == "ADD_SCAN":
        if set(answer) != {"intent", "asset_id"}:
            raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
        asset_id = answer.get("asset_id")
        if not isinstance(asset_id, str) or not asset_id.strip():
            raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
        return {"intent": intent, "asset_id": asset_id.strip()}

    if intent == "KNOWN_DIMENSION":
        if set(answer) != {"intent", "feature", "value_mm"}:
            raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
        feature = answer.get("feature")
        value = answer.get("value_mm")
        valid_feature = isinstance(feature, str) and feature in {
            "THICKNESS",
            "HOLE_DIAMETER",
        }
        numeric_value = None
        if isinstance(value, numbers.Real) and not isinstance(value, bool):
            try:
                numeric_value = float(value)
            except (OverflowError, TypeError, ValueError):
                pass
        if (
            not valid_feature
            or numeric_value is None
            or not math.isfinite(numeric_value)
            or numeric_value <= 0
        ):
            raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
        return {"intent": intent, "feature": feature, "value_mm": numeric_value}

    if intent == "INTENTIONAL_OPEN_BOUNDARY":
        if set(answer) != {"intent", "details"}:
            raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
        details = answer.get("details")
        if not isinstance(details, str) or not details.strip():
            raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
        return {"intent": intent, "details": details.strip()}

    raise ValueError("SURFACE_QUESTION_ANSWER_INVALID")
