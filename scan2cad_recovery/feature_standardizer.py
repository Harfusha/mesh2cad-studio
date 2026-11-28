"""Intelligent feature standardization and ISO engineering fit snapping.

Implements standard mechanical tooling tables:
- ISO 273: Clearance holes for bolts (Fine, Medium, Coarse for M2..M36)
- ISO 261 / ISO 724: Metric coarse thread tap drill sizes (M2..M36)
- ISO 286: Precision nominal journal/bore sizes (h6, h7, H7, H8)
- ISO 10303 / EN 10051: Standard stock sheet & plate thicknesses
"""

from __future__ import annotations
import math
from typing import Any


# ISO 273 Clearance hole diameters: bolt_size -> {"fine": d, "medium": d, "coarse": d}
ISO_273_CLEARANCE_HOLES: dict[str, dict[str, float]] = {
    "M2": {"fine": 2.2, "medium": 2.4, "coarse": 2.6},
    "M2.5": {"fine": 2.7, "medium": 2.9, "coarse": 3.1},
    "M3": {"fine": 3.2, "medium": 3.4, "coarse": 3.6},
    "M4": {"fine": 4.3, "medium": 4.5, "coarse": 4.8},
    "M5": {"fine": 5.3, "medium": 5.5, "coarse": 5.8},
    "M6": {"fine": 6.4, "medium": 6.6, "coarse": 7.0},
    "M8": {"fine": 8.4, "medium": 9.0, "coarse": 10.0},
    "M10": {"fine": 10.5, "medium": 11.0, "coarse": 12.0},
    "M12": {"fine": 13.0, "medium": 13.5, "coarse": 14.5},
    "M14": {"fine": 15.0, "medium": 15.5, "coarse": 16.5},
    "M16": {"fine": 17.0, "medium": 17.5, "coarse": 18.5},
    "M20": {"fine": 21.0, "medium": 22.0, "coarse": 24.0},
    "M24": {"fine": 25.0, "medium": 26.0, "coarse": 28.0},
    "M30": {"fine": 31.0, "medium": 33.0, "coarse": 35.0},
}

# ISO 261 Tap drill diameters (approx d_nominal - pitch)
ISO_261_TAP_DRILLS: dict[str, float] = {
    "M2": 1.6,
    "M2.5": 2.05,
    "M3": 2.5,
    "M4": 3.3,
    "M5": 4.2,
    "M6": 5.0,
    "M8": 6.8,
    "M10": 8.5,
    "M12": 10.2,
    "M14": 12.0,
    "M16": 14.0,
    "M20": 17.5,
    "M24": 21.0,
    "M30": 26.5,
}

# Standard stock plate/sheet metal thicknesses (EN 10051 / ISO)
STANDARD_STOCK_THICKNESSES: list[float] = [
    0.5,
    0.8,
    1.0,
    1.2,
    1.5,
    2.0,
    2.5,
    3.0,
    4.0,
    5.0,
    6.0,
    8.0,
    10.0,
    12.0,
    15.0,
    16.0,
    20.0,
    25.0,
    30.0,
    35.0,
    40.0,
    50.0,
    60.0,
    80.0,
    100.0,
]

# Standard nominal pin/shaft/bearing diameters (ISO 286 nominal series)
STANDARD_NOMINAL_DIAMETERS: list[float] = [
    2.0,
    3.0,
    4.0,
    5.0,
    6.0,
    8.0,
    10.0,
    12.0,
    14.0,
    15.0,
    16.0,
    17.0,
    18.0,
    20.0,
    22.0,
    25.0,
    28.0,
    30.0,
    32.0,
    35.0,
    40.0,
    45.0,
    50.0,
    55.0,
    60.0,
    65.0,
    70.0,
    75.0,
    80.0,
    90.0,
    100.0,
    110.0,
    120.0,
    125.0,
    140.0,
    150.0,
]


class StandardizationCandidate:
    def __init__(
        self,
        standard_id: str,
        standard_val: float,
        deviation: float,
        confidence: float,
        rationale: str,
    ) -> None:
        self.standard_id = standard_id
        self.standard_val = standard_val
        self.deviation = deviation
        self.confidence = confidence
        self.rationale = rationale

    def to_dict(self) -> dict[str, Any]:
        return {
            "standard_id": self.standard_id,
            "standard_value_mm": round(self.standard_val, 4),
            "deviation_mm": round(self.deviation, 4),
            "confidence": round(self.confidence, 4),
            "rationale": self.rationale,
        }


def standardize_hole_diameter(
    measured_d: float,
    *,
    max_search_delta_mm: float = 0.8,
) -> dict[str, Any]:
    """Find closest standard ISO clearance hole or tap drill for a measured hole."""
    if not math.isfinite(measured_d) or measured_d <= 0.2:
        return {"status": "UNRECOGNIZED", "measured_diameter_mm": measured_d}

    candidates: list[StandardizationCandidate] = []

    # 1. Check ISO 273 clearance holes
    for bolt, series in ISO_273_CLEARANCE_HOLES.items():
        for fit_class, d_std in series.items():
            delta = abs(measured_d - d_std)
            if delta <= max_search_delta_mm:
                conf = max(0.0, 1.0 - (delta / max_search_delta_mm))
                rationale = f"ISO 273 {bolt} průchozí díra (třída {fit_class}): nominál {d_std} mm"
                candidates.append(
                    StandardizationCandidate(
                        standard_id=f"ISO_273_{bolt}_{fit_class.upper()}",
                        standard_val=d_std,
                        deviation=delta,
                        confidence=conf,
                        rationale=rationale,
                    )
                )

    # 2. Check ISO 261 tap drills
    for bolt, d_tap in ISO_261_TAP_DRILLS.items():
        delta = abs(measured_d - d_tap)
        if delta <= max_search_delta_mm:
            conf = max(0.0, 0.95 - (delta / max_search_delta_mm))
            rationale = (
                f"ISO 261 {bolt} vrtání pod závit (závitník): nominál {d_tap} mm"
            )
            candidates.append(
                StandardizationCandidate(
                    standard_id=f"ISO_261_{bolt}_TAP_DRILL",
                    standard_val=d_tap,
                    deviation=delta,
                    confidence=conf,
                    rationale=rationale,
                )
            )

    # 3. Check nominal metric hole / reamer size
    for d_nom in STANDARD_NOMINAL_DIAMETERS:
        if d_nom > 35.0:
            break
        delta = abs(measured_d - d_nom)
        if delta <= max_search_delta_mm:
            conf = max(0.0, 0.90 - (delta / max_search_delta_mm))
            rationale = f"Jmenovitý rozměr díry/čepu (H7/h7): nominál {d_nom} mm"
            candidates.append(
                StandardizationCandidate(
                    standard_id=f"NOMINAL_H7_{d_nom:.1f}MM",
                    standard_val=d_nom,
                    deviation=delta,
                    confidence=conf,
                    rationale=rationale,
                )
            )

    if not candidates:
        return {
            "status": "CUSTOM_SIZE",
            "measured_diameter_mm": measured_d,
            "recommended": None,
            "candidates": [],
        }

    # Best match: minimum deviation, then highest confidence
    candidates.sort(key=lambda c: (c.deviation, -c.confidence))
    best = candidates[0]

    return {
        "status": "STANDARDIZED",
        "measured_diameter_mm": measured_d,
        "recommended": best.to_dict(),
        "candidates": [c.to_dict() for c in candidates[:4]],
    }


def standardize_plate_thickness(
    measured_t: float,
    *,
    max_search_delta_mm: float = 0.6,
) -> dict[str, Any]:
    """Find closest standard EN/ISO stock sheet or plate thickness."""
    if not math.isfinite(measured_t) or measured_t <= 0.1:
        return {"status": "UNRECOGNIZED", "measured_thickness_mm": measured_t}

    candidates: list[StandardizationCandidate] = []
    for t_std in STANDARD_STOCK_THICKNESSES:
        delta = abs(measured_t - t_std)
        if delta <= max_search_delta_mm:
            conf = max(0.0, 1.0 - (delta / max_search_delta_mm))
            rationale = f"Standardní polotovar/plech EN 10051: nominál {t_std} mm"
            candidates.append(
                StandardizationCandidate(
                    standard_id=f"STOCK_THICKNESS_{t_std:.1f}MM",
                    standard_val=t_std,
                    deviation=delta,
                    confidence=conf,
                    rationale=rationale,
                )
            )

    if not candidates:
        return {
            "status": "CUSTOM_THICKNESS",
            "measured_thickness_mm": measured_t,
            "recommended": None,
            "candidates": [],
        }

    candidates.sort(key=lambda c: (c.deviation, -c.confidence))
    best = candidates[0]

    return {
        "status": "STANDARDIZED",
        "measured_thickness_mm": measured_t,
        "recommended": best.to_dict(),
        "candidates": [c.to_dict() for c in candidates[:3]],
    }


def standardize_shaft_diameter(
    measured_d: float,
    *,
    max_search_delta_mm: float = 0.5,
) -> dict[str, Any]:
    """Find closest nominal shaft or bearing journal diameter (ISO 286)."""
    if not math.isfinite(measured_d) or measured_d <= 0.5:
        return {"status": "UNRECOGNIZED", "measured_diameter_mm": measured_d}

    candidates: list[StandardizationCandidate] = []
    for d_nom in STANDARD_NOMINAL_DIAMETERS:
        delta = abs(measured_d - d_nom)
        if delta <= max_search_delta_mm:
            conf = max(0.0, 1.0 - (delta / max_search_delta_mm))
            rationale = f"Standardní jmenovitý průměr hřídele/ložiska ISO 286: nominál {d_nom} mm"
            candidates.append(
                StandardizationCandidate(
                    standard_id=f"ISO_286_SHAFT_{d_nom:.1f}MM",
                    standard_val=d_nom,
                    deviation=delta,
                    confidence=conf,
                    rationale=rationale,
                )
            )

    if not candidates:
        return {
            "status": "CUSTOM_DIAMETER",
            "measured_diameter_mm": measured_d,
            "recommended": None,
            "candidates": [],
        }

    candidates.sort(key=lambda c: (c.deviation, -c.confidence))
    best = candidates[0]

    return {
        "status": "STANDARDIZED",
        "measured_diameter_mm": measured_d,
        "recommended": best.to_dict(),
        "candidates": [c.to_dict() for c in candidates[:3]],
    }


def standardize_cad_parameters(
    family: str,
    parameters: dict[str, Any],
    *,
    max_deviation_mm: float = 0.5,
) -> dict[str, Any]:
    """Analyze and standardize parameters of a reconstructed CAD model according to engineering norms."""
    standardized = dict(parameters)
    applied_rules: list[dict[str, Any]] = []

    def _val(x: Any) -> float:
        if isinstance(x, dict) and "value" in x:
            return float(x["value"])
        return float(x)

    # 1. Hole diameter standardization
    for hole_key in ("hole_diameter", "diameter"):
        if hole_key in parameters:
            orig = _val(parameters[hole_key])
            res = standardize_hole_diameter(orig, max_search_delta_mm=max_deviation_mm)
            if res.get("status") == "STANDARDIZED" and res.get("recommended"):
                rec = res["recommended"]
                std_val = float(rec["standard_value_mm"])
                standardized[hole_key] = std_val
                applied_rules.append(
                    {
                        "parameter": hole_key,
                        "original_value": orig,
                        "standardized_value": std_val,
                        "standard_id": rec["standard_id"],
                        "confidence": rec["confidence"],
                        "rationale": rec["rationale"],
                    }
                )

    # 2. Thickness standardization
    for thick_key in ("thickness", "flange_thickness"):
        if thick_key in parameters:
            orig = _val(parameters[thick_key])
            res = standardize_plate_thickness(
                orig, max_search_delta_mm=max_deviation_mm
            )
            if res.get("status") == "STANDARDIZED" and res.get("recommended"):
                rec = res["recommended"]
                std_val = float(rec["standard_value_mm"])
                standardized[thick_key] = std_val
                applied_rules.append(
                    {
                        "parameter": thick_key,
                        "original_value": orig,
                        "standardized_value": std_val,
                        "standard_id": rec["standard_id"],
                        "confidence": rec["confidence"],
                        "rationale": rec["rationale"],
                    }
                )

    # 3. Shaft steps standardization
    if family == "STEPPED_ROTARY_SHAFT" and "steps" in parameters:
        raw_steps = parameters["steps"]
        if isinstance(raw_steps, list):
            new_steps = []
            for s_idx, s in enumerate(raw_steps):
                if isinstance(s, dict) and "diameter" in s:
                    orig_d = _val(s["diameter"])
                    res_d = standardize_shaft_diameter(
                        orig_d, max_search_delta_mm=max_deviation_mm
                    )
                    if res_d.get("status") == "STANDARDIZED" and res_d.get(
                        "recommended"
                    ):
                        rec = res_d["recommended"]
                        std_d = float(rec["standard_value_mm"])
                        new_s = dict(s)
                        new_s["diameter"] = std_d
                        new_steps.append(new_s)
                        applied_rules.append(
                            {
                                "parameter": f"steps[{s_idx}].diameter",
                                "original_value": orig_d,
                                "standardized_value": std_d,
                                "standard_id": rec["standard_id"],
                                "confidence": rec["confidence"],
                                "rationale": rec["rationale"],
                            }
                        )
                    else:
                        new_steps.append(s)
                else:
                    new_steps.append(s)
            standardized["steps"] = new_steps

    return {
        "family": family,
        "original_parameters": parameters,
        "standardized_parameters": standardized,
        "applied_rules_count": len(applied_rules),
        "applied_rules": applied_rules,
    }
