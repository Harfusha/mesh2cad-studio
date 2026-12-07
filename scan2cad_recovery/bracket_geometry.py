"""Deterministic L-bracket geometry proposal (§RE-002)."""

from __future__ import annotations
from typing import Any

import numpy as np
from .geometry import GeometryError


def bracket_proposal(points_mm: np.ndarray) -> dict[str, Any]:
    p = np.asarray(points_mm, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 3 or not np.isfinite(p).all():
        raise GeometryError("INVALID_BRACKET_POINTS")
    if not 500 <= len(p) <= 500_000:
        raise GeometryError("BRACKET_POINT_BUDGET")

    mi = p.min(axis=0)
    ma = p.max(axis=0)
    extents = ma - mi

    arm_x = float(extents[0])
    width = float(extents[1])
    arm_z = float(extents[2])

    if arm_x < 5.0 or arm_z < 5.0 or width < 2.0:
        raise GeometryError("BRACKET_DIMENSIONS_TOO_SMALL")

    # Detect thickness:
    # On the horizontal arm (x >> corner), height is constrained to thickness.
    # On the vertical arm (z >> corner), depth is constrained to thickness.
    t_candidates = []
    x_arm_mask = (p[:, 0] - mi[0]) > (0.4 * arm_x)
    if np.any(x_arm_mask):
        t_candidates.append(float(np.percentile(p[x_arm_mask, 2] - mi[2], 98)))
    z_arm_mask = (p[:, 2] - mi[2]) > (0.4 * arm_z)
    if np.any(z_arm_mask):
        t_candidates.append(float(np.percentile(p[z_arm_mask, 0] - mi[0], 98)))

    if t_candidates:
        thickness = float(np.median(t_candidates))
    else:
        thickness = min(arm_x, arm_z) * 0.1

    if not (0.5 <= thickness <= min(arm_x, arm_z) * 0.45):
        thickness = min(arm_x, arm_z) * 0.1

    hole_diam = 4.0

    return {
        "family": "ANGLE_BRACKET_L",
        "parameters": {
            "arm_length_x": round(arm_x, 3),
            "arm_length_z": round(arm_z, 3),
            "width": round(width, 3),
            "thickness": round(thickness, 3),
            "hole_diameter": round(hole_diam, 3),
        },
        "status": "REVIEW_REQUIRED",
        "confidence": 0.88,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "observations": {
            "bounds_mm": {
                "min": mi.tolist(),
                "max": ma.tolist(),
                "extents": extents.tolist(),
            },
            "point_count": len(p),
        },
        "not_metrological_certification": True,
    }
