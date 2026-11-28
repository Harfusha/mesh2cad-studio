"""Provenance checks for explicitly user-confirmed scan scale transfer."""

from __future__ import annotations

import json
import math
from typing import Any

from .scale_metadata import reference_is_estimated

SCAN_KINDS = frozenset({"ply", "obj", "stl"})
CONFIRMED_SCALE_METHODS = frozenset(
    {
        "USER_DIRECT_SCALE",
        "USER_CONFIRMED_SAME_SCALE_AS",
        "WEIGHTED_MULTI_DISTANCE_V1",
    }
)


def confirmed_scan_scale_source(
    row: dict[str, Any] | Any | None,
) -> tuple[float, str] | None:
    """Return (scale, reference) only for a measured, user-confirmed scan."""
    if row is None:
        return None
    try:
        kind = str(row["kind"]).lower()
        scale = float(row["scale"])
        reference = str(row["reference_id"])
        evidence = json.loads(row["evidence_json"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(evidence, dict):
        return None
    raw_evidence_scale = evidence.get("scale_mm_per_source_unit")
    if isinstance(raw_evidence_scale, bool) or not isinstance(
        raw_evidence_scale, (int, float)
    ):
        return None
    evidence_scale = float(raw_evidence_scale)
    if kind not in SCAN_KINDS or not reference or reference == "CAD_EXPORT_MM":
        return None
    if reference_is_estimated(reference):
        return None
    if evidence.get("status") != "USER_CONFIRMED":
        return None
    if evidence.get("method") not in CONFIRMED_SCALE_METHODS:
        return None
    if not math.isfinite(scale) or scale <= 0 or evidence_scale != scale:
        return None
    return scale, reference
