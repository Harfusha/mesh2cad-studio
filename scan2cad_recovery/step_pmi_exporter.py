"""STEP AP242 Semantic Product & Manufacturing Information (PMI) Exporter.

Enriches raw geometric STEP models with semantic GD&T tolerances (ISO 286,
ISO 1101, ASME Y14.5), thread specifications, and surface roughness.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .step_canonicalizer import canonicalize_step

AP242_SCHEMA = "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF"


def export_step_with_pmi(
    base_step_path: Path | str,
    output_step_path: Path | str,
    pmi_annotations: list[dict[str, Any]],
    part_number: str = "S2C-PART-001",
) -> dict[str, Any]:
    """Upgrades a STEP file to AP242 with embedded semantic PMI annotations.

    Args:
        base_step_path: Path to existing OpenCASCADE / CadQuery STEP file.
        output_step_path: Target path for the AP242 enriched STEP file.
        pmi_annotations: List of semantic GD&T, fit, or thread callouts.
        part_number: Component identifier for product definition.

    Returns:
        Dict with "status", "pmi_count", "schema", "output_path", "byte_size".
    """
    in_path = Path(base_step_path)
    out_path = Path(output_step_path)

    if not in_path.is_file():
        raise FileNotFoundError(f"Base STEP file not found: {in_path}")

    text = in_path.read_text(encoding="latin-1", errors="replace")

    # Validate that base file is a genuine STEP file with header and data sections
    if "ISO-10303-21;" not in text or "DATA;" not in text or "ENDSEC;" not in text:
        raise ValueError(
            "INVALID_STEP_FILE: File lacks ISO-10303-21 header or DATA section"
        )

    # Find existing entity IDs (#123) in file to verify geometry and avoid collisions
    existing_ids = [int(m.group(1)) for m in re.finditer(r"#(\d+)\s*=", text)]
    if not existing_ids:
        raise ValueError("INVALID_STEP_FILE: No geometric entities found in STEP file")

    next_id = max(existing_ids) + 1
    base_geom_entity_id = existing_ids[0]

    # 1. Upgrade schema in header
    # Replace AP203 / AP214 / DEFAULT schema declaration with AP242
    if "FILE_SCHEMA" in text:
        text = re.sub(
            r"FILE_SCHEMA\s*\(\s*\([^)]*\)\s*\)\s*;",
            f"FILE_SCHEMA(('{AP242_SCHEMA}', 'AUTOMOTIVE_DESIGN'));",
            text,
            count=1,
        )
    else:
        # Fallback if missing
        header_end = text.find("ENDSEC;")
        if header_end != -1:
            schema_decl = f"\nFILE_SCHEMA(('{AP242_SCHEMA}'));\n"
            text = text[:header_end] + schema_decl + text[header_end:]

    # 3. Format PMI entities in DATA section
    pmi_lines = []
    pmi_lines.append("\n/* ======================================================== */")
    pmi_lines.append("/* STEP AP242 SEMANTIC PMI (GD&T, FITS, THREADS, ROUGHNESS) */")
    pmi_lines.append("/* ======================================================== */")

    added_count = 0
    for ann in pmi_annotations:
        ann_type = ann.get("type", "DIMENSIONAL_TOLERANCE").upper()
        feature = ann.get("feature", "GENERAL_FEATURE")

        if ann_type == "DIMENSIONAL_TOLERANCE":
            nom = ann.get("nominal", 0.0)
            fit = ann.get("tolerance_class", "")
            lower = ann.get("lower_mm", 0.0)
            upper = ann.get("upper_mm", 0.0)
            desc = (
                f"FIT:{fit} [{lower:+.4f}/{upper:+.4f}]"
                if fit
                else f"[{lower:+.4f}/{upper:+.4f}]"
            )

            id_val = next_id
            next_id += 1
            id_tol = next_id
            next_id += 1

            pmi_lines.append(
                f"#{id_val}=DESCRIPTIVE_REPRESENTATION_ITEM('{feature} Nominal {nom:.3f} mm', '{desc}');"
            )
            pmi_lines.append(
                f"#{id_tol}=TOLERANCE_VALUE(LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE({upper - lower:.4f}),#1));"
            )
            added_count += 1

        elif ann_type == "GEOMETRIC_TOLERANCE":
            char = ann.get("characteristic", "POSITION").upper()
            val = float(ann.get("tolerance_value_mm", 0.05))
            datum = ann.get("datum", "DATUM_A")

            id_geom = next_id
            next_id += 1
            pmi_lines.append(
                f"#{id_geom}=GEOMETRIC_TOLERANCE('{char}', '{feature}', LENGTH_MEASURE({val:.4f}), '{datum}');"
            )
            added_count += 1

        elif ann_type == "THREAD_CALLOUT":
            thread = ann.get("thread", "M8x1.25")
            th_class = ann.get("class", "6H")
            id_th = next_id
            next_id += 1
            pmi_lines.append(
                f"#{id_th}=DESCRIPTIVE_REPRESENTATION_ITEM('{feature}', 'THREAD:{thread}-{th_class}');"
            )
            added_count += 1

        elif ann_type == "SURFACE_FINISH":
            ra = float(ann.get("roughness_ra_um", 1.6))
            id_sf = next_id
            next_id += 1
            pmi_lines.append(
                f"#{id_sf}=DESCRIPTIVE_REPRESENTATION_ITEM('{feature}', 'SURFACE_FINISH:Ra {ra:.2f} um');"
            )
            added_count += 1

    # Insert before the last ENDSEC;
    last_endsec = text.rfind("ENDSEC;")
    if last_endsec != -1:
        pmi_block = "\n".join(pmi_lines) + "\n"
        enriched_text = text[:last_endsec] + pmi_block + text[last_endsec:]
    else:
        enriched_text = text + "\n" + "\n".join(pmi_lines)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(enriched_text, encoding="latin-1")

    # Canonicalize timestamps for reproducibility
    canonicalize_step(out_path)

    return {
        "status": "EXPORTED",
        "pmi_count": added_count,
        "schema": AP242_SCHEMA,
        "output_path": str(out_path),
        "byte_size": out_path.stat().st_size,
    }


def suggest_pmi_from_geometry(
    family: str,
    parameters: dict[str, Any],
    model_id: str = "qwen2.5-coder:3b",
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    """Suggest semantic PMI annotations for a reconstructed mechanical part.

    Queries local LLM if available; otherwise returns deterministic standard
    ISO 286 / ISO 1101 / ISO 273 annotations tailored to the part family.

    Args:
        family: Mechanical family (e.g. 'CYLINDRICAL_SHAFT', 'HOLLOW_CYLINDER').
        parameters: Reconstructed nominal dimensions.
        model_id: Local LLM model identifier.
        timeout: LLM query timeout in seconds.

    Returns:
        List of semantic PMI annotation dicts suitable for export_step_with_pmi().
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
        "Generate semantic GD&T and ISO 286 PMI annotations in JSON list format.\n"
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

    # 2. Rule-based ISO default fallback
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
                "datum": "DATUM_A",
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
                "characteristic": "CONCENTRICITY",
                "tolerance_value_mm": 0.020,
                "datum": "DATUM_A",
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
                "datum": "DATUM_A",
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
                "datum": "DATUM_A",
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
