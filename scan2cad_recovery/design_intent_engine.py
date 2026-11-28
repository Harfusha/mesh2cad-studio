"""Geometric Design Intent Recovery and Regularization Engine.

Recovers intended engineering constraints from raw, noisy scan measurements:
1. Canonical Direction Snapping: Align near-axis vectors to exact [1,0,0], [0,1,0], [0,0,1] or 45-deg diagonals.
2. Perpendicularity & Parallelism Snapping: Snaps angle deviations (within tolerance) to 0, 45, 90, 180 deg.
3. Concentricity & Collinear Axis Snapping: Snaps coaxial cylinders/bores to a single shared axis.
4. Dimensional Grid Rounding: Snaps small fractional noise offsets to clean engineering increments.
"""

from __future__ import annotations
import math
from typing import Any
import numpy as np


# Standard angular snap targets in degrees
STANDARD_ANGLES_DEG: list[float] = [
    0.0,
    30.0,
    45.0,
    60.0,
    90.0,
    120.0,
    135.0,
    150.0,
    180.0,
]

# Canonical orthogonal directions
CANONICAL_DIRECTIONS: list[np.ndarray] = [
    np.array([1.0, 0.0, 0.0], dtype=np.float64),
    np.array([-1.0, 0.0, 0.0], dtype=np.float64),
    np.array([0.0, 1.0, 0.0], dtype=np.float64),
    np.array([0.0, -1.0, 0.0], dtype=np.float64),
    np.array([0.0, 0.0, 1.0], dtype=np.float64),
    np.array([0.0, 0.0, -1.0], dtype=np.float64),
]


def snap_vector_to_canonical(
    vector: Any,
    *,
    max_angle_deg: float = 3.0,
) -> tuple[np.ndarray, bool, float]:
    """Snap a 3D vector to the closest canonical axis if within max_angle_deg.

    Returns:
        (snapped_vector, was_snapped, deviation_deg)
    """
    v = np.asarray(vector, dtype=np.float64)
    norm = float(np.linalg.norm(v))
    if norm < 1e-9:
        return v, False, 0.0
    u = v / norm

    best_dir = u
    min_angle = float("inf")
    was_snapped = False

    for c in CANONICAL_DIRECTIONS:
        # dot product = cos(theta)
        dot = float(np.clip(np.dot(u, c), -1.0, 1.0))
        angle_deg = math.degrees(math.acos(abs(dot)))
        # Check parallel or antiparallel
        if angle_deg < min_angle:
            min_angle = angle_deg
            # Orient direction matching the sign of dot
            best_dir = c if dot >= 0 else -c

    if min_angle <= max_angle_deg:
        was_snapped = True
        return best_dir, was_snapped, min_angle
    return u, False, 0.0


def snap_angle_to_standard(
    angle_deg: float,
    *,
    max_delta_deg: float = 2.0,
) -> tuple[float, bool, float]:
    """Snap an angle to nearest standard engineering angle (0, 30, 45, 60, 90, 180 deg)."""
    norm_angle = abs(angle_deg) % 360.0
    if norm_angle > 180.0:
        norm_angle = 360.0 - norm_angle

    best_target = angle_deg
    min_delta = float("inf")
    was_snapped = False

    for target in STANDARD_ANGLES_DEG:
        delta = abs(norm_angle - target)
        if delta < min_delta:
            min_delta = delta
            best_target = target

    if min_delta <= max_delta_deg:
        was_snapped = True
        sign = -1.0 if angle_deg < 0 else 1.0
        return sign * best_target, was_snapped, min_delta
    return angle_deg, False, 0.0


def regularize_design_intent(
    cad_ir: dict[str, Any],
    *,
    max_angle_tol_deg: float = 2.5,
    max_concentricity_dist_mm: float = 0.5,
    dimension_grid_mm: float = 0.05,
) -> dict[str, Any]:
    """Apply design intent constraints and regularize CAD IR parameters.

    Returns:
        {
            "regularized_cad_ir": dict,
            "modifications_count": int,
            "applied_intents": list[dict],
        }
    """
    ir_copy = dict(cad_ir)
    features = [dict(f) for f in ir_copy.get("features", [])]
    applied_intents: list[dict[str, Any]] = []

    # 1. Regularize workplanes and cylinder axis directions
    for f in features:
        fid = f.get("id", "")
        # Workplane normal
        if "workplane" in f and isinstance(f["workplane"], dict):
            wp = dict(f["workplane"])
            if "normal" in wp:
                snapped_n, snapped, dev = snap_vector_to_canonical(
                    wp["normal"], max_angle_deg=max_angle_tol_deg
                )
                if snapped:
                    wp["normal"] = snapped_n.tolist()
                    applied_intents.append(
                        {
                            "feature_id": fid,
                            "intent_type": "CANONICAL_WORKPLANE_NORMAL",
                            "deviation_deg": round(dev, 3),
                            "original_value": f["workplane"]["normal"],
                            "regularized_value": wp["normal"],
                        }
                    )
            if "x_direction" in wp:
                snapped_x, snapped, dev = snap_vector_to_canonical(
                    wp["x_direction"], max_angle_deg=max_angle_tol_deg
                )
                if snapped:
                    wp["x_direction"] = snapped_x.tolist()
            f["workplane"] = wp

        # Cylinder axis direction & origin
        params = f.get("parameters", {})
        if f.get("operation") == "CYLINDER":
            axis = f.get("axis_direction") or params.get("axis_direction")
            if axis is not None:
                snapped_axis, snapped, dev = snap_vector_to_canonical(
                    axis, max_angle_deg=max_angle_tol_deg
                )
                if snapped:
                    f["axis_direction"] = snapped_axis.tolist()
                    if isinstance(params, dict) and "axis_direction" in params:
                        params["axis_direction"] = snapped_axis.tolist()
                    applied_intents.append(
                        {
                            "feature_id": fid,
                            "intent_type": "CANONICAL_CYLINDER_AXIS",
                            "deviation_deg": round(dev, 3),
                            "original_value": axis,
                            "regularized_value": snapped_axis.tolist(),
                        }
                    )

    # 2. Concentricity alignment between multiple CYLINDER features
    # Find all cylinders
    cylinder_features = [f for f in features if f.get("operation") == "CYLINDER"]
    if len(cylinder_features) >= 2:
        # Group cylinders with nearly parallel axes
        for i in range(len(cylinder_features)):
            for j in range(i + 1, len(cylinder_features)):
                c1 = cylinder_features[i]
                c2 = cylinder_features[j]
                axis1 = np.asarray(
                    c1.get("axis_direction", [0.0, 0.0, 1.0]), dtype=np.float64
                )
                axis2 = np.asarray(
                    c2.get("axis_direction", [0.0, 0.0, 1.0]), dtype=np.float64
                )
                orig1 = np.asarray(c1.get("origin", [0.0, 0.0, 0.0]), dtype=np.float64)
                orig2 = np.asarray(c2.get("origin", [0.0, 0.0, 0.0]), dtype=np.float64)

                # Check if parallel
                dot = float(np.clip(np.dot(axis1, axis2), -1.0, 1.0))
                angle_deg = math.degrees(math.acos(abs(dot)))
                if angle_deg <= max_angle_tol_deg:
                    # Check lateral offset perpendicular to axis1
                    delta_orig = orig2 - orig1
                    lateral_dist = float(
                        np.linalg.norm(delta_orig - np.dot(delta_orig, axis1) * axis1)
                    )
                    if 0.0001 < lateral_dist <= max_concentricity_dist_mm:
                        # Snap c2 lateral origin to be collinear with c1
                        snapped_orig2 = orig1 + np.dot(delta_orig, axis1) * axis1
                        c2["origin"] = snapped_orig2.tolist()
                        if "parameters" in c2 and isinstance(c2["parameters"], dict):
                            c2["parameters"]["origin"] = snapped_orig2.tolist()
                        applied_intents.append(
                            {
                                "feature_id": c2.get("id"),
                                "intent_type": "CONCENTRICITY_ALIGNMENT",
                                "reference_feature_id": c1.get("id"),
                                "lateral_offset_snapped_mm": round(lateral_dist, 4),
                                "original_origin": orig2.tolist(),
                                "regularized_origin": snapped_orig2.tolist(),
                            }
                        )

    # 3. Clean dimension snapping (grid rounding) on numeric parameters
    params_dict = ir_copy.get("parameters", {})
    if isinstance(params_dict, dict) and dimension_grid_mm > 0:
        clean_params = dict(params_dict)
        for k, v in clean_params.items():
            val = None
            if isinstance(v, (int, float)):
                val = float(v)
            elif (
                isinstance(v, dict)
                and "value" in v
                and isinstance(v["value"], (int, float))
            ):
                val = float(v["value"])
            if val is not None and val > 0.5:
                # Snap to grid: e.g. 0.05 mm
                snapped_val = round(
                    round(val / dimension_grid_mm) * dimension_grid_mm, 4
                )
                delta = abs(val - snapped_val)
                if 0.0001 < delta <= (dimension_grid_mm * 0.5):
                    if isinstance(v, dict):
                        clean_params[k] = {**v, "value": snapped_val}
                    else:
                        clean_params[k] = snapped_val
                    applied_intents.append(
                        {
                            "parameter": k,
                            "intent_type": "DIMENSIONAL_GRID_SNAP",
                            "original_value": val,
                            "regularized_value": snapped_val,
                            "delta_mm": round(delta, 4),
                        }
                    )
        ir_copy["parameters"] = clean_params

    ir_copy["features"] = features

    return {
        "status": "REGULARIZED",
        "regularized_cad_ir": ir_copy,
        "modifications_count": len(applied_intents),
        "applied_intents": applied_intents,
    }
