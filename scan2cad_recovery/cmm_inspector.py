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
    req = [
        "nominal_x",
        "nominal_y",
        "nominal_z",
        "measured_x",
        "measured_y",
        "measured_z",
    ]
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

        axis_columns = ("axis_x", "axis_y", "axis_z")
        present_axes = [
            name in header_map and bool(row.get(header_map[name], "").strip())
            for name in axis_columns
        ]
        if any(present_axes) and not all(present_axes):
            raise ValueError(f"INCOMPLETE_MEASUREMENT_AXIS_AT_ROW_{idx}")
        try:
            tol_l = float(row.get(header_map.get("tol_lower", ""), -0.05))
            tol_u = float(row.get(header_map.get("tol_upper", ""), 0.05))
            axis = (
                [float(row[header_map[name]]) for name in axis_columns]
                if all(present_axes)
                else None
            )
        except (ValueError, KeyError) as e:
            raise ValueError(f"MALFORMED_TOLERANCE_OR_AXIS_AT_ROW_{idx}") from e
        numeric_values = [nx, ny, nz, mx, my, mz, tol_l, tol_u, *(axis or [])]
        if not all(math.isfinite(value) for value in numeric_values):
            raise ValueError(f"NONFINITE_VALUE_AT_ROW_{idx}")
        if tol_l > tol_u or tol_l > 0 or tol_u < 0:
            raise ValueError(f"INVALID_TOLERANCE_BOUNDS_AT_ROW_{idx}")

        measurement = {
            "feature_name": name,
            "nominal": [nx, ny, nz],
            "measured": [mx, my, mz],
            "tolerance_lower_mm": tol_l,
            "tolerance_upper_mm": tol_u,
        }
        if axis is not None:
            measurement["measurement_axis"] = axis
        points.append(measurement)

    return points


def evaluate_cmm_inspection(
    measurements: list[dict[str, Any]],
    part_id: str = "PART-001",
    instrument: str | None = None,
    standard: str | None = None,
) -> dict[str, Any]:
    """Checks point deviations against bounds; it does not certify a part or machine."""
    if not measurements:
        return {
            "status": "INSUFFICIENT_DATA",
            "certified": False,
            "part_id": part_id,
            "instrument": instrument,
            "inspection_standard": standard,
            "point_count": 0,
        }

    point_evaluations: list[dict[str, Any]] = []
    all_deviations = []
    passed_count = 0

    for pt in measurements:
        nom = np.asarray(pt["nominal"], dtype=np.float64)
        meas = np.asarray(pt["measured"], dtype=np.float64)
        if (
            nom.shape != (3,)
            or meas.shape != (3,)
            or not np.isfinite(nom).all()
            or not np.isfinite(meas).all()
        ):
            raise ValueError("MEASUREMENT_POINTS_MUST_BE_FINITE_XYZ")
        diff = meas - nom
        euclidean_dist = float(np.linalg.norm(diff))
        all_deviations.append(euclidean_dist)

        tol_l = float(pt.get("tolerance_lower_mm", -0.05))
        tol_u = float(pt.get("tolerance_upper_mm", 0.05))
        if (
            not math.isfinite(tol_l)
            or not math.isfinite(tol_u)
            or tol_l > tol_u
            or tol_l > 0
            or tol_u < 0
        ):
            raise ValueError("INVALID_TOLERANCE_BOUNDS")
        symmetric = math.isclose(tol_l, -tol_u, rel_tol=0.0, abs_tol=1e-12)
        signed_deviation = None
        if symmetric:
            tol_band = min(abs(tol_l), abs(tol_u))
            in_tolerance = euclidean_dist <= tol_band
        else:
            if pt.get("measurement_axis") is None:
                raise ValueError("MEASUREMENT_AXIS_REQUIRED_FOR_ASYMMETRIC_TOLERANCE")
            axis = np.asarray(pt["measurement_axis"], dtype=np.float64)
            if axis.shape != (3,) or not np.isfinite(axis).all():
                raise ValueError("MEASUREMENT_AXIS_MUST_BE_FINITE_XYZ")
            axis_norm = float(np.linalg.norm(axis))
            if axis_norm <= 1e-12:
                raise ValueError("MEASUREMENT_AXIS_MUST_BE_NONZERO")
            signed_deviation = float(np.dot(diff, axis / axis_norm))
            tol_band = None
            in_tolerance = tol_l <= signed_deviation <= tol_u
        if in_tolerance:
            passed_count += 1

        evaluation = {
            "feature_name": pt.get("feature_name", "UNKNOWN"),
            "nominal": pt["nominal"],
            "measured": pt["measured"],
            "delta_xyz": diff.tolist(),
            "euclidean_deviation_mm": round(euclidean_dist, 5),
            "tolerance_lower_mm": tol_l,
            "tolerance_upper_mm": tol_u,
            "in_tolerance": in_tolerance,
        }
        if signed_deviation is None:
            evaluation["tolerance_band_mm"] = tol_band
        else:
            evaluation["signed_deviation_mm"] = round(signed_deviation, 5)
        point_evaluations.append(evaluation)

    n = len(measurements)
    pass_rate = passed_count / n
    mean_dev = float(np.mean(all_deviations))
    p95_dev = float(np.percentile(all_deviations, 95))
    max_dev = float(np.max(all_deviations))

    out_of_tol_points = [
        p["feature_name"] for p in point_evaluations if not p["in_tolerance"]
    ]
    passed = passed_count == n

    return {
        "status": "WITHIN_TOLERANCE" if passed else "OUT_OF_TOLERANCE",
        "certified": False,
        "certification_status": "NOT_CERTIFIED",
        "part_id": part_id,
        "instrument": instrument,
        "inspection_standard": standard,
        "point_count": n,
        "passed_points": passed_count,
        "failed_points": len(out_of_tol_points),
        "pass_rate": round(pass_rate, 4),
        "mean_deviation_mm": round(mean_dev, 5),
        "p95_deviation_mm": round(p95_dev, 5),
        "max_deviation_mm": round(max_dev, 5),
        "aggregate_95_percentile_met": bool(pass_rate >= 0.95 and max_dev <= 0.15),
        "out_of_tolerance_features": out_of_tol_points,
        "point_details": point_evaluations,
    }
