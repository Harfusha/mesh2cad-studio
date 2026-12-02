"""Geometry-bound STEP AP242 export and unverified PMI suggestions."""

from __future__ import annotations

import re
from typing import Any

from .semantic_step_pmi import (
    AP242_SCHEMA as AP242_SCHEMA,
    export_step_with_pmi as export_step_with_pmi,
    inspect_step_pmi_features as inspect_step_pmi_features,
)


def suggest_pmi_from_geometry(
    family: str,
    parameters: dict[str, Any],
    model_id: str = "qwen2.5-coder:3b",
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    """Suggest unverified, review-only PMI annotations for a reconstructed part.

    Queries the local LLM if available; otherwise returns static example values.
    Fallback values and fit-class labels are not verified against standards tables.

    Args:
        family: Mechanical family (e.g. 'CYLINDRICAL_SHAFT', 'HOLLOW_CYLINDER').
        parameters: Reconstructed nominal dimensions.
        model_id: Local LLM model identifier.
        timeout: LLM query timeout in seconds.

    Returns:
        Review-only suggestions. They require confirmed face bindings and validated values before export.
    """
    import json
    from .llm_copilot import ask_local_llm, _extract_json

    clean_params: dict[str, float] = {}
    for k, v in parameters.items():
        if isinstance(v, (int, float)):
            clean_params[k] = float(v)
        elif (
            isinstance(v, dict)
            and "value" in v
            and isinstance(v["value"], (int, float))
        ):
            clean_params[k] = float(v["value"])

    # 1. Try local LLM
    prompt = (
        f"Mechanical family: {family}\n"
        f"Dimensions: {json.dumps(clean_params)}\n\n"
        "Generate review-only PMI suggestions in JSON list format. Values and fit classes are unverified; "
        "do not claim standard compliance, cite or invent sources, or describe values as table-validated.\n"
        "The input has no datum definitions: never invent datum labels or references. For geometric form "
        "tolerances, use only FLATNESS, CYLINDRICITY, or CIRCULARITY and omit 'datum'.\n"
        "Each annotation must have 'type' ('DIMENSIONAL_TOLERANCE'|'GEOMETRIC_TOLERANCE'|'SURFACE_FINISH'), "
        "'feature', and appropriate fields ('nominal', 'tolerance_class', 'lower_mm', 'upper_mm', 'characteristic', 'tolerance_value_mm', 'roughness_ra_um')."
    )
    system = "You are a mechanical GD&T engineer. Output ONLY a valid JSON list of annotations. No markdown."
    raw = ask_local_llm(prompt, system=system, model_id=model_id, timeout=timeout)
    if raw:
        m = re.search(r"\[.*\]", raw, re.DOTALL)
        if m:
            try:
                res = json.loads(m.group(0))
                if isinstance(res, list) and len(res) > 0 and isinstance(res[0], dict):
                    return res
            except Exception:
                pass

    # 2. Static review-only fallback; values are not table-verified.
    annotations: list[dict[str, Any]] = []

    if family in ("CYLINDRICAL_SHAFT", "STEPPED_ROTARY_SHAFT"):
        d = clean_params.get("diameter", clean_params.get("outer_diameter", 20.0))
        annotations.append(
            {
                "type": "DIMENSIONAL_TOLERANCE",
                "feature": "SHAFT_OUTER_DIAMETER",
                "nominal": d,
                "tolerance_class": "h7",
                "lower_mm": -0.021 if d <= 30 else -0.025,
                "upper_mm": 0.0,
            }
        )
        annotations.append(
            {
                "type": "GEOMETRIC_TOLERANCE",
                "feature": "SHAFT_CYLINDER",
                "characteristic": "CYLINDRICITY",
                "tolerance_value_mm": 0.015,
            }
        )
        annotations.append(
            {
                "type": "SURFACE_FINISH",
                "feature": "JOURNAL_SURFACE",
                "roughness_ra_um": 0.8,
            }
        )

    elif family in ("HOLLOW_CYLINDER", "COAXIAL_THROUGH_BORE_SLEEVE"):
        d_out = clean_params.get("outer_diameter", 30.0)
        d_in = clean_params.get("inner_diameter", 15.0)
        annotations.append(
            {
                "type": "DIMENSIONAL_TOLERANCE",
                "feature": "OUTER_CYLINDER",
                "nominal": d_out,
                "tolerance_class": "h7",
                "lower_mm": -0.021,
                "upper_mm": 0.0,
            }
        )
        annotations.append(
            {
                "type": "DIMENSIONAL_TOLERANCE",
                "feature": "INNER_BORE",
                "nominal": d_in,
                "tolerance_class": "H7",
                "lower_mm": 0.0,
                "upper_mm": 0.018,
            }
        )
        annotations.append(
            {
                "type": "GEOMETRIC_TOLERANCE",
                "feature": "INNER_BORE",
                "characteristic": "CYLINDRICITY",
                "tolerance_value_mm": 0.020,
            }
        )
        annotations.append(
            {
                "type": "SURFACE_FINISH",
                "feature": "BORE_SURFACE",
                "roughness_ra_um": 1.6,
            }
        )

    elif family in ("CIRCULAR_FLANGE", "CIRCULAR_FLANGE_BOLT_CIRCLE"):
        annotations.append(
            {
                "type": "GEOMETRIC_TOLERANCE",
                "feature": "FLANGE_MATING_FACE",
                "characteristic": "FLATNESS",
                "tolerance_value_mm": 0.030,
            }
        )
        annotations.append(
            {
                "type": "SURFACE_FINISH",
                "feature": "SEALING_FACE",
                "roughness_ra_um": 3.2,
            }
        )

    else:
        # Generic block / prism fallback
        annotations.append(
            {
                "type": "GEOMETRIC_TOLERANCE",
                "feature": "BASE_PLANE",
                "characteristic": "FLATNESS",
                "tolerance_value_mm": 0.050,
            }
        )
        annotations.append(
            {
                "type": "SURFACE_FINISH",
                "feature": "MACHINED_SURFACES",
                "roughness_ra_um": 3.2,
            }
        )

    return annotations
