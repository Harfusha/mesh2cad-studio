"""Standard Machining Features, Threads, and Hole Tolerancing (ISO 261, ISO 273, ISO 286).

Enables automatic semantic recognition and precision snapping of scanned mechanical features:
- Standard Metric Coarse Threads (ISO 261 / ISO 965): M1.6 to M30 tap drills and pitches.
- Standard Clearance Holes for Fasteners (ISO 273): Fine, Medium, Coarse.
- Standard Shaft and Dowel Pin diameters (ISO 286).
- Retaining Ring / Circlip Grooves (DIN 471 / DIN 472).
"""

from __future__ import annotations

import math
from typing import Any


# ISO 261 / ISO 965 Metric Coarse Pitch & Recommended Tap Drill Diameter (mm)
ISO_METRIC_COARSE_THREADS: dict[str, dict[str, float]] = {
    "M1.6": {"nominal_dia": 1.6, "pitch": 0.35, "tap_drill": 1.25},
    "M2": {"nominal_dia": 2.0, "pitch": 0.40, "tap_drill": 1.60},
    "M2.5": {"nominal_dia": 2.5, "pitch": 0.45, "tap_drill": 2.05},
    "M3": {"nominal_dia": 3.0, "pitch": 0.50, "tap_drill": 2.50},
    "M4": {"nominal_dia": 4.0, "pitch": 0.70, "tap_drill": 3.30},
    "M5": {"nominal_dia": 5.0, "pitch": 0.80, "tap_drill": 4.20},
    "M6": {"nominal_dia": 6.0, "pitch": 1.00, "tap_drill": 5.00},
    "M8": {"nominal_dia": 8.0, "pitch": 1.25, "tap_drill": 6.80},
    "M10": {"nominal_dia": 10.0, "pitch": 1.50, "tap_drill": 8.50},
    "M12": {"nominal_dia": 12.0, "pitch": 1.75, "tap_drill": 10.20},
    "M14": {"nominal_dia": 14.0, "pitch": 2.00, "tap_drill": 12.00},
    "M16": {"nominal_dia": 16.0, "pitch": 2.00, "tap_drill": 14.00},
    "M18": {"nominal_dia": 18.0, "pitch": 2.50, "tap_drill": 15.50},
    "M20": {"nominal_dia": 20.0, "pitch": 2.50, "tap_drill": 17.50},
    "M24": {"nominal_dia": 24.0, "pitch": 3.00, "tap_drill": 21.00},
    "M30": {"nominal_dia": 30.0, "pitch": 3.50, "tap_drill": 26.50},
}

# ISO 273 Clearance Holes for Bolts and Screws (mm)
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
    "M16": {"fine": 17.0, "medium": 17.5, "coarse": 18.5},
    "M20": {"fine": 21.0, "medium": 22.0, "coarse": 24.0},
    "M24": {"fine": 25.0, "medium": 26.0, "coarse": 28.0},
}

# Standard Nominal Metric Shaft / Dowel Diameters (ISO 286, mm)
ISO_STANDARD_NOMINALS: tuple[float, ...] = (
    1.0,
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
    14.0,
    15.0,
    16.0,
    17.0,
    18.0,
    20.0,
    22.0,
    24.0,
    25.0,
    28.0,
    30.0,
    32.0,
    35.0,
    38.0,
    40.0,
    45.0,
    50.0,
    60.0,
)


def classify_hole_standard(
    diameter_mm: float,
    tolerance_mm: float = 0.25,
) -> dict[str, Any]:
    """Identifies whether a scanned circular bore matches standard fastener clearances or tap drills.

    Returns classification details including standard callout, nominal diameter, series, and delta.
    """
    d = float(diameter_mm)
    if d <= 0.0 or not math.isfinite(d):
        return {"matched": False, "category": "INVALID"}

    best_match: dict[str, Any] | None = None
    min_delta = tolerance_mm + 1e-6

    # 1. Check ISO 273 Clearance Holes
    for thread, fits in ISO_273_CLEARANCE_HOLES.items():
        for fit_series, standard_d in fits.items():
            delta = abs(d - standard_d)
            if delta <= tolerance_mm and delta < min_delta:
                min_delta = delta
                best_match = {
                    "matched": True,
                    "category": "CLEARANCE_HOLE",
                    "standard": "ISO 273",
                    "thread_size": thread,
                    "fit_series": fit_series,
                    "standard_diameter_mm": standard_d,
                    "measured_diameter_mm": d,
                    "delta_mm": round(delta, 4),
                    "callout": f"{thread} Clearance Hole ({fit_series.capitalize()}, dia {standard_d:.1f} mm)",
                }

    # 2. Check ISO 261 Tap Drill Holes
    for thread, params in ISO_METRIC_COARSE_THREADS.items():
        tap_d = params["tap_drill"]
        delta = abs(d - tap_d)
        if delta <= tolerance_mm and delta < min_delta:
            min_delta = delta
            best_match = {
                "matched": True,
                "category": "THREAD_TAP_DRILL",
                "standard": "ISO 261",
                "thread_size": thread,
                "pitch_mm": params["pitch"],
                "standard_diameter_mm": tap_d,
                "measured_diameter_mm": d,
                "delta_mm": round(delta, 4),
                "callout": f"{thread}x{params['pitch']} Tap Drill (dia {tap_d:.2f} mm)",
            }

    # 3. Check Exact Metric Nominal Bore
    for nom in ISO_STANDARD_NOMINALS:
        delta = abs(d - nom)
        if delta <= tolerance_mm and delta < min_delta:
            min_delta = delta
            best_match = {
                "matched": True,
                "category": "NOMINAL_BORE",
                "standard": "ISO 286",
                "standard_diameter_mm": nom,
                "measured_diameter_mm": d,
                "delta_mm": round(delta, 4),
                "callout": f"Nominal Bore dia {nom:.2f} mm",
            }

    if best_match is not None:
        return best_match

    return {
        "matched": False,
        "category": "CUSTOM_BORE",
        "measured_diameter_mm": d,
        "standard_diameter_mm": d,
        "callout": f"Non-standard Bore dia {d:.3f} mm",
    }


def classify_shaft_standard(
    diameter_mm: float,
    tolerance_mm: float = 0.25,
    prefer_thread: bool = False,
) -> dict[str, Any]:
    """Identifies whether an external cylinder matches standard ISO shaft / bolt / pin sizes."""
    d = float(diameter_mm)
    if d <= 0.0 or not math.isfinite(d):
        return {"matched": False, "category": "INVALID"}

    best_match: dict[str, Any] | None = None
    min_delta = tolerance_mm + 1e-6

    # 1. Check Standard Shaft Nominals (ISO 286) when plain shaft is evaluated
    if not prefer_thread:
        for nom in ISO_STANDARD_NOMINALS:
            delta = abs(d - nom)
            if delta <= tolerance_mm and delta < min_delta:
                min_delta = delta
                best_match = {
                    "matched": True,
                    "category": "NOMINAL_SHAFT",
                    "standard": "ISO 286",
                    "standard_diameter_mm": nom,
                    "measured_diameter_mm": d,
                    "delta_mm": round(delta, 4),
                    "callout": f"Nominal Shaft dia {nom:.2f} mm",
                }

    # 2. Check Standard Thread Major Diameter (ISO 261)
    for thread, params in ISO_METRIC_COARSE_THREADS.items():
        nom_d = params["nominal_dia"]
        delta = abs(d - nom_d)
        if delta <= tolerance_mm and delta < min_delta:
            min_delta = delta
            best_match = {
                "matched": True,
                "category": "THREAD_MAJOR_DIAMETER",
                "standard": "ISO 261",
                "thread_size": thread,
                "pitch_mm": params["pitch"],
                "standard_diameter_mm": nom_d,
                "measured_diameter_mm": d,
                "delta_mm": round(delta, 4),
                "callout": f"{thread} External Thread (dia {nom_d:.2f} mm)",
            }

    if best_match is not None:
        return best_match

    return {
        "matched": False,
        "category": "CUSTOM_SHAFT",
        "measured_diameter_mm": d,
        "standard_diameter_mm": d,
        "callout": f"Non-standard Shaft dia {d:.3f} mm",
    }


def snap_to_machining_standard(
    diameter_mm: float,
    feature_type: str = "HOLE",
    max_snap_delta_mm: float = 0.25,
) -> float:
    """Snaps a noisy measured circular feature diameter to its nearest standard machining dimension.

    If no standard dimension lies within `max_snap_delta_mm`, returns the measured diameter unchanged.
    """
    is_hole = feature_type.upper() in ("HOLE", "BORE", "INTERNAL")
    classification = (
        classify_hole_standard(diameter_mm, max_snap_delta_mm)
        if is_hole
        else classify_shaft_standard(diameter_mm, max_snap_delta_mm)
    )
    if classification.get("matched", False):
        return float(classification["standard_diameter_mm"])
    return float(diameter_mm)
