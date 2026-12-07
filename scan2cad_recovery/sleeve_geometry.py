"""Conservative, measured coaxial through-bore sleeve candidate [D].

Input must already be expressed in PART_LOCAL or a user-confirmed calibrated
frame. This is a hypothesis supported by two *observed* cylindrical walls and
both end faces; it is never a visibility map or physical-metrology certificate.
"""

from __future__ import annotations
import math
from typing import Any

import numpy as np
from .geometry import GeometryError, _circle


def sleeve_cad_ir(parameters: dict[str, Any]) -> dict[str, Any]:
    """Build an editable, dependency-ordered CAD graph for a measured sleeve."""
    if not isinstance(parameters, dict):
        raise ValueError("INVALID_SLEEVE_CAD_PARAMETERS")
    values = []
    for key in ("outer_radius", "bore_radius", "height"):
        value = parameters.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("INVALID_SLEEVE_CAD_PARAMETERS")
        values.append(float(value))
    outer_radius, bore_radius, height = values
    if outer_radius <= bore_radius or bore_radius <= 0.0 or height <= 0.0:
        raise ValueError("INVALID_SLEEVE_CAD_PARAMETERS")

    cutter_clearance = max(1.0, height * 0.02)
    features = [
        {
            "id": "sleeve_outer_wall",
            "operation": "CYLINDER",
            "parameters": {
                "radius": outer_radius,
                "height": height,
                "position": [0.0, 0.0, 0.0],
            },
        },
        {
            "id": "sleeve_bore_tool",
            "operation": "CYLINDER",
            "parameters": {
                "radius": bore_radius,
                "height": height + 2.0 * cutter_clearance,
                "position": [0.0, 0.0, -cutter_clearance],
            },
        },
        {
            "id": "sleeve_through_bore",
            "operation": "CUT",
            "depends_on": ["sleeve_outer_wall", "sleeve_bore_tool"],
            "target": "sleeve_outer_wall",
            "tool": "sleeve_bore_tool",
            "parameters": {},
        },
    ]
    return {
        "version": "1.0",
        "units": "mm",
        "family": "COAXIAL_THROUGH_BORE_SLEEVE",
        "parameters": {
            "outer_radius": outer_radius,
            "bore_radius": bore_radius,
            "height": height,
            "cutter_clearance": cutter_clearance,
        },
        "features": features,
        "result_feature_id": "sleeve_through_bore",
    }


def sleeve_proposal(points_mm: np.ndarray) -> dict[str, Any]:
    p = np.asarray(points_mm, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all():
        raise GeometryError("INVALID_SLEEVE_POINTS")
    if not 600 <= len(p) <= 500_000:
        raise GeometryError("SLEEVE_POINT_BUDGET")
    lo, hi = p.min(0), p.max(0)
    height = float(hi[2] - lo[2])
    xy_extent = hi[:2] - lo[:2]
    if not (
        0.5 <= height <= 10_000
        and np.min(xy_extent) >= 3.0
        and abs(xy_extent[0] - xy_extent[1]) < 0.03 * float(max(xy_extent))
    ):
        raise GeometryError("UNSUPPORTED_SLEEVE_FRAME")
    if abs(lo[2]) > max(0.08, 0.003 * height):
        raise GeometryError("SLEEVE_DATUM_Z_NOT_ZERO")
    radial = np.hypot(p[:, 0], p[:, 1])
    middle = p[(p[:, 2] > lo[2] + height * 0.17) & (p[:, 2] < hi[2] - height * 0.17)]
    if len(middle) < 350:
        raise GeometryError("CYLINDER_WALLS_NOT_OBSERVED")
    r = np.hypot(middle[:, 0], middle[:, 1])
    # One-dimensional bounded deterministic k-means for two concentric walls.
    means = np.array([np.percentile(r, 12), np.percentile(r, 88)], dtype=float)
    for _ in range(24):
        assign = np.abs(r - means[1]) < np.abs(r - means[0])
        if np.min(np.bincount(assign.astype(int), minlength=2)) < 150:
            raise GeometryError("TWO_CYLINDERS_NOT_OBSERVED")
        updated = np.array([r[~assign].mean(), r[assign].mean()])
        if np.max(np.abs(updated - means)) < 1e-10:
            break
        means = updated
    if means[0] <= 0.4 or means[1] <= means[0] * 1.28:
        raise GeometryError("INNER_AND_OUTER_RADIUS_UNRESOLVED")
    if np.min(
        np.abs(np.column_stack((r - means[0], r - means[1]))), axis=1
    ).max() > max(0.2, 0.025 * means[1]):
        raise GeometryError("CYLINDER_WALLS_NOT_COHERENT")
    walls = []
    for subset in (middle[~assign], middle[assign]):
        if len(subset) < 150:
            raise GeometryError("CYLINDER_WALLS_NOT_OBSERVED")
        circle = _circle(subset)
        if (
            circle["angular_coverage_deg"] < 315
            or circle["axial_coverage_mm"] < 0.55 * height
            or circle["rms"] > max(0.075, 0.008 * circle["radius"])
            or circle["p95"] > max(0.16, 0.02 * circle["radius"])
        ):
            raise GeometryError("CYLINDER_WALL_COVERAGE_INSUFFICIENT")
        walls.append(circle)
    inner, outer = walls
    if np.hypot(inner["cx"] - outer["cx"], inner["cy"] - outer["cy"]) > max(
        0.06, outer["radius"] * 0.007
    ) or max(
        abs(inner["cx"]), abs(inner["cy"]), abs(outer["cx"]), abs(outer["cy"])
    ) > max(0.1, 0.01 * outer["radius"]):
        raise GeometryError("NONCOAXIAL_OR_UNREGISTERED_SLEEVE")
    # Both annular end faces must have actual points across the annular material.
    caps = []
    for z in (lo[2], hi[2]):
        face = p[np.abs(p[:, 2] - z) < max(0.04, height * 0.006)]
        fr = np.hypot(face[:, 0], face[:, 1])
        face = face[
            (fr > inner["radius"] + (outer["radius"] - inner["radius"]) * 0.18)
            & (fr < inner["radius"] + (outer["radius"] - inner["radius"]) * 0.82)
        ]
        if len(face) < 90:
            raise GeometryError("BOTH_ANNULAR_END_FACES_NOT_OBSERVED")
        angles = np.mod(np.arctan2(face[:, 1], face[:, 0]), 2 * np.pi)
        occupied = np.unique(np.floor(angles / (2 * np.pi) * 24).astype(int))
        if len(occupied) < 20:
            raise GeometryError("ANNULAR_END_FACE_ANGULAR_COVERAGE")
        caps.append(
            {
                "count": int(len(face)),
                "angular_bins_covered": int(len(occupied)),
                "z_mm": float(z),
            }
        )
    params = {
        "outer_radius": float(outer["radius"]),
        "bore_radius": float(inner["radius"]),
        "height": height,
    }
    if params["outer_radius"] - params["bore_radius"] < 0.5:
        raise GeometryError("SLEEVE_WALL_TOO_THIN")
    return {
        "status": "REVIEW_REQUIRED",
        "family": "COAXIAL_THROUGH_BORE_SLEEVE",
        "frame_id": "PART_LOCAL",
        "parameters": params,
        "cad_ir": sleeve_cad_ir(params),
        "parameter_origin": {k: "MEASURED" for k in params},
        "topology": "THROUGH_BORE_CANDIDATE_NOT_INDEPENDENTLY_VERIFIED",
        "uncertainty": {
            "status": "UNKNOWN",
            "reason": "NO_SPATIAL_BOOTSTRAP_OR_VISIBILITY_MAP",
        },
        "warnings": [
            "TOPOLOGY_REQUIRES_USER_CONFIRMATION",
            "NO_INDEPENDENT_VISIBILITY_MAP",
        ],
        "quality": {
            "point_count": len(p),
            "cylinders": {"inner": inner, "outer": outer},
            "observed_ends": caps,
            "bounds_min_mm": lo.tolist(),
            "bounds_max_mm": hi.tolist(),
        },
    }
