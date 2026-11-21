"""CMM / DMIS Metrology Inspection Protocol Wizard.

Parses physical coordinate measuring machine (Zeiss / Mitutoyo) inspection
reports, computes ASME Y14.5 / ISO 10360 deviations, and certifies parts.
"""
from __future__ import annotations

import csv
import io
import math
from typing import Any
import numpy as np


def parse_cmm_protocol_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parses CMM inspection protocol table from CSV string.

    Expected columns (case-insensitive header):
    feature_name, nominal_x, nominal_y, nominal_z, measured_x, measured_y, measured_z, [tol_lower, tol_upper]
    """
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("EMPTY_OR_INVALID_CSV_HEADER")

    # Normalize header mapping
    header_map = {fn.strip().lower(): fn for fn in reader.fieldnames}
    req = ["nominal_x", "nominal_y", "nominal_z", "measured_x", "measured_y", "measured_z"]
    for r in req:
        if r not in header_map:
            raise ValueError(f"MISSING_REQUIRED_COLUMN: {r}")

    points: list[dict[str, Any]] = []
    for idx, row in enumerate(reader, start=1):
        name = row.get(header_map.get("feature_name", ""), f"PT_{idx:03d}").strip()
        try:
            nx = float(row[header_map["nominal_x"]])
            ny = float(row[header_map["nominal_y"]])
            nz = float(row[header_map["nominal_z"]])
            mx = float(row[header_map["measured_x"]])
            my = float(row[header_map["measured_y"]])
            mz = float(row[header_map["measured_z"]])
        except (ValueError, KeyError) as e:
            raise ValueError(f"MALFORMED_NUMERIC_DATA_AT_ROW_{idx}") from e

        tol_l = float(row.get(header_map.get("tol_lower", ""), -0.05))
        tol_u = float(row.get(header_map.get("tol_upper", ""), 0.05))

        points.append({
            "feature_name": name,
            "nominal": [nx, ny, nz],
            "measured": [mx, my, mz],
            "tolerance_lower_mm": tol_l,
            "tolerance_upper_mm": tol_u,
        })

    return points


def evaluate_cmm_inspection(
    measurements: list[dict[str, Any]],
    part_id: str = "PART-001",
    instrument: str = "Zeiss Prismo CMM",
    standard: str = "ISO 10360-8",
) -> dict[str, Any]:
    """Evaluates CMM measurement points against tolerances and certifies part."""
    if not measurements:
        return {
            "status": "NO_DATA",
            "certified": False,
            "part_id": part_id,
            "point_count": 0,
        }

    point_evaluations: list[dict[str, Any]] = []
    all_deviations = []
    passed_count = 0

    for pt in measurements:
        nom = np.asarray(pt["nominal"], dtype=np.float64)
        meas = np.asarray(pt["measured"], dtype=np.float64)
        diff = meas - nom
        euclidean_dist = float(np.linalg.norm(diff))
        all_deviations.append(euclidean_dist)

        tol_l = float(pt.get("tolerance_lower_mm", -0.05))
        tol_u = float(pt.get("tolerance_upper_mm", 0.05))
        tol_band = max(abs(tol_l), abs(tol_u))

        in_tolerance = euclidean_dist <= tol_band
        if in_tolerance:
            passed_count += 1

        point_evaluations.append({
            "feature_name": pt.get("feature_name", "UNKNOWN"),
            "nominal": pt["nominal"],
            "measured": pt["measured"],
            "delta_xyz": diff.tolist(),
            "euclidean_deviation_mm": round(euclidean_dist, 5),
            "tolerance_band_mm": tol_band,
            "in_tolerance": in_tolerance,
        })

    n = len(measurements)
    pass_rate = passed_count / n
    mean_dev = float(np.mean(all_deviations))
    p95_dev = float(np.percentile(all_deviations, 95))
    max_dev = float(np.max(all_deviations))

    certified = pass_rate >= 0.95 and max_dev <= 0.15

    return {
        "status": "PASS" if certified else "FAIL",
        "certified": certified,
        "part_id": part_id,
        "instrument": instrument,
        "inspection_standard": standard,
        "point_count": n,
        "passed_points": passed_count,
        "pass_rate": round(pass_rate, 4),
        "mean_deviation_mm": round(mean_dev, 5),
        "p95_deviation_mm": round(p95_dev, 5),
        "max_deviation_mm": round(max_dev, 5),
        "point_details": point_evaluations,
    }
