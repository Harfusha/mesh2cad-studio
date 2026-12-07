"""Local Vision-LLM Design Intent Assistant and Nominal Engineering Snapping."""

from __future__ import annotations
import math
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path
import numpy as np

# Standard ISO metric nominal dimension steps (in mm)
STANDARD_METRIC_SIZES = [
    1.0,
    1.5,
    2.0,
    2.5,
    3.0,
    3.5,
    4.0,
    4.5,
    5.0,
    6.0,
    7.0,
    8.0,
    9.0,
    10.0,
    11.0,
    12.0,
    14.0,
    15.0,
    16.0,
    18.0,
    20.0,
    22.0,
    24.0,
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
    130.0,
    140.0,
    150.0,
    160.0,
    180.0,
    200.0,
]


def snap_to_nominal_dimension(val: float, tolerance: float = 0.35) -> float:
    """Snap a measured dimension to the nearest standard ISO metric size if within tolerance."""
    closest = min(STANDARD_METRIC_SIZES, key=lambda s: abs(s - val))
    if abs(closest - val) <= tolerance:
        return float(closest)
    # If not in table, snap to nearest 0.5 mm or 1.0 mm if close
    rounded_1 = round(val)
    if abs(rounded_1 - val) <= 0.15:
        return float(rounded_1)
    rounded_half = round(val * 2.0) / 2.0
    if abs(rounded_half - val) <= 0.10:
        return float(rounded_half)
    return round(val, 3)


def _uncertainty_value(*values: Any) -> float | str:
    for value in values:
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and float(value) >= 0.0
        ):
            return float(value)
        if isinstance(value, str) and value.strip():
            return value
    return "UNKNOWN"


def snap_angles_and_alignment(
    normal: List[float], tol_deg: float = 3.0
) -> Optional[List[float]]:
    """Snap normal vectors close to canonical Cartesian axes [1,0,0], [0,1,0], [0,0,1]."""
    n = np.array(normal, dtype=np.float64)
    norm = np.linalg.norm(n)
    if n.shape != (3,) or not np.isfinite(n).all() or norm < 1e-6:
        return None
    n = n / norm

    # Check alignment against each axis
    for axis_idx in range(3):
        for sign in (1.0, -1.0):
            target = np.zeros(3)
            target[axis_idx] = sign
            angle_deg = np.degrees(np.arccos(np.clip(np.dot(n, target), -1.0, 1.0)))
            if angle_deg <= tol_deg:
                return target.tolist()
    return [float(value) for value in n.round(4)]


class VisionDesignAssistant:
    def __init__(self) -> None:
        pass

    def render_orthographic_depth_maps(
        self,
        points: np.ndarray,
        resolution: int = 128,
        output_dir: Optional[Path] = None,
    ) -> Dict[str, np.ndarray]:
        """Render 3 orthogonal projections (Top, Front, Right) of the point cloud."""
        p = np.asarray(points, dtype=np.float64)
        if p.ndim != 2 or p.shape[1] != 3 or not len(p) or not np.isfinite(p).all():
            raise ValueError("DEPTH_MAP_POINTS_INVALID")
        if not isinstance(resolution, int) or resolution < 2 or resolution > 4096:
            raise ValueError("DEPTH_MAP_RESOLUTION_INVALID")
        p_min = p.min(axis=0)
        p_max = p.max(axis=0)
        extents = np.maximum(p_max - p_min, 1e-4)
        norm_p = (p - p_min) / np.max(extents)

        views = {}
        metadata = {}
        # Top View (XY)
        top = np.zeros((resolution, resolution), dtype=np.float32)
        ix = np.clip((norm_p[:, 0] * (resolution - 1)).astype(int), 0, resolution - 1)
        iy = np.clip((norm_p[:, 1] * (resolution - 1)).astype(int), 0, resolution - 1)
        top_values = norm_p[:, 2] + 0.1
        np.maximum.at(top, (iy, ix), top_values)
        views["top_xy"] = top
        top_mask = np.zeros((resolution, resolution), dtype=bool)
        top_mask[iy, ix] = True
        metadata["top_xy"] = {
            "view_projection": "XY_FROM_POSITIVE_Z",
            "depth_convention": "MAX_Z",
            "valid_pixel_mask": top_mask,
            "original_world_frame": {
                "origin": p_min.tolist(),
                "scale": float(np.max(extents)),
            },
        }

        # Front View (XZ)
        front = np.zeros((resolution, resolution), dtype=np.float32)
        iz = np.clip((norm_p[:, 2] * (resolution - 1)).astype(int), 0, resolution - 1)
        front_values = norm_p[:, 1] + 0.1
        np.maximum.at(front, (iz, ix), front_values)
        views["front_xz"] = front
        front_mask = np.zeros((resolution, resolution), dtype=bool)
        front_mask[iz, ix] = True
        metadata["front_xz"] = {
            "view_projection": "XZ_FROM_POSITIVE_Y",
            "depth_convention": "MAX_Y",
            "valid_pixel_mask": front_mask,
            "original_world_frame": {
                "origin": p_min.tolist(),
                "scale": float(np.max(extents)),
            },
        }

        # Right View (YZ)
        right = np.zeros((resolution, resolution), dtype=np.float32)
        right_values = norm_p[:, 0] + 0.1
        np.maximum.at(right, (iz, iy), right_values)
        views["right_yz"] = right
        right_mask = np.zeros((resolution, resolution), dtype=bool)
        right_mask[iz, iy] = True
        metadata["right_yz"] = {
            "view_projection": "YZ_FROM_POSITIVE_X",
            "depth_convention": "MAX_X",
            "valid_pixel_mask": right_mask,
            "original_world_frame": {
                "origin": p_min.tolist(),
                "scale": float(np.max(extents)),
            },
        }
        self.last_projection_metadata = metadata

        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)
            for name, img in views.items():
                # Save as simple grayscale PGM image (requires no PIL or external deps)
                pgm_header = f"P2\n{resolution} {resolution}\n255\n"
                pixels = (np.clip(img, 0, 1) * 255).astype(np.uint8)
                pgm_body = " ".join(map(str, pixels.flatten()))
                (output_dir / f"{name}.pgm").write_text(
                    pgm_header + pgm_body + "\n", encoding="ascii"
                )

        return views

    def infer_design_intent(
        self,
        primitives: List[Dict[str, Any]],
        enable_nominal_snapping: bool = True,
    ) -> List[Dict[str, Any]]:
        """Apply mechanical engineering design intent and nominal dimension snapping."""
        refined = []
        for prim in primitives:
            p = dict(prim)
            p_type = p.get("type")

            if p_type == "PLANE" and enable_nominal_snapping:
                observed_normal = p.get("normal")
                proposed_normal = (
                    snap_angles_and_alignment(observed_normal)
                    if observed_normal is not None
                    else None
                )
                p["observed_normal"] = observed_normal
                p["nominal_axis_proposal"] = proposed_normal
                p["normal_status"] = (
                    "DEGENERATE_NORMAL"
                    if proposed_normal is None
                    else "PROPOSAL_REQUIRES_CONFIRMATION"
                )
                if "offset_d" in p:
                    observed_offset = float(p["offset_d"])
                    nominal_offset = round(observed_offset, 3)
                    p["observed_offset_d"] = observed_offset
                    p["nominal_offset_proposal_d"] = nominal_offset
                    p["offset_delta_d"] = nominal_offset - observed_offset
                    p["offset_uncertainty_d"] = _uncertainty_value(
                        p.get("offset_uncertainty_d"), p.get("uncertainty_mm")
                    )
                    p["offset_proposal_source"] = "NUMERIC_ROUNDING_INFERENCE"
                # A plane always needs review: either its nominal normal is a
                # proposal, or the evidence is degenerate and the axis stays unknown.
                p["requires_confirmation"] = True

            elif p_type == "CYLINDER" and enable_nominal_snapping:
                observed_axis = p.get("axis")
                p["observed_axis"] = observed_axis
                p["nominal_axis_proposal"] = (
                    snap_angles_and_alignment(observed_axis)
                    if observed_axis is not None
                    else None
                )
                p["axis_proposal_source"] = "CANONICAL_AXIS_INFERENCE"
                invalid_observation = False
                missing_observation = False
                if "radius" in p:
                    try:
                        raw_r = float(p["radius"])
                    except (TypeError, ValueError):
                        raw_r = float("nan")
                    if math.isfinite(raw_r) and raw_r > 0.0:
                        observed_diameter = raw_r * 2.0
                        snapped_d = snap_to_nominal_dimension(observed_diameter)
                        p["observed_diameter_mm"] = observed_diameter
                        p["nominal_diameter_proposal_mm"] = snapped_d
                        p["diameter_delta_mm"] = snapped_d - observed_diameter
                        radius_uncertainty = _uncertainty_value(
                            p.get("radius_uncertainty_mm")
                        )
                        propagated_radius_uncertainty = (
                            2.0 * radius_uncertainty
                            if isinstance(radius_uncertainty, float)
                            else None
                        )
                        p["diameter_uncertainty_mm"] = _uncertainty_value(
                            p.get("diameter_uncertainty_mm"),
                            propagated_radius_uncertainty,
                            p.get("uncertainty_mm"),
                        )
                        p["diameter_proposal_source"] = "NOMINAL_TABLE_INFERENCE"
                    else:
                        invalid_observation = True
                        p["diameter_status"] = "INVALID_OBSERVATION"
                else:
                    missing_observation = True
                    p["diameter_status"] = "OBSERVATION_MISSING"

                if "height" in p:
                    try:
                        raw_height = float(p["height"])
                    except (TypeError, ValueError):
                        raw_height = float("nan")
                    if math.isfinite(raw_height) and raw_height > 0.0:
                        snapped_height = snap_to_nominal_dimension(raw_height)
                        p["observed_height_mm"] = raw_height
                        p["nominal_height_proposal_mm"] = snapped_height
                        p["height_delta_mm"] = snapped_height - raw_height
                        p["height_uncertainty_mm"] = _uncertainty_value(
                            p.get("height_uncertainty_mm"), p.get("uncertainty_mm")
                        )
                        p["height_proposal_source"] = "NOMINAL_TABLE_INFERENCE"
                    else:
                        invalid_observation = True
                        p["height_status"] = "INVALID_OBSERVATION"
                else:
                    missing_observation = True
                    p["height_status"] = "OBSERVATION_MISSING"
                axis = (
                    np.asarray(observed_axis, dtype=np.float64)
                    if observed_axis is not None
                    else np.empty(0)
                )
                if (
                    axis.shape == (3,)
                    and np.isfinite(axis).all()
                    and np.linalg.norm(axis) > 1e-6
                ):
                    axis /= np.linalg.norm(axis)
                    axis_changed = not np.allclose(
                        p["nominal_axis_proposal"], axis, rtol=0, atol=1e-7
                    )
                    p["axis_status"] = (
                        "PROPOSAL_REQUIRES_CONFIRMATION"
                        if axis_changed
                        else "UNCHANGED"
                    )
                else:
                    axis_changed = False
                    p["axis_status"] = (
                        "OBSERVATION_MISSING"
                        if observed_axis is None
                        else "DEGENERATE_NORMAL"
                    )
                p["requires_confirmation"] = bool(
                    axis_changed
                    or p["axis_status"] != "UNCHANGED"
                    or invalid_observation
                    or missing_observation
                    or abs(p.get("diameter_delta_mm", 0.0)) > 1e-9
                    or abs(p.get("height_delta_mm", 0.0)) > 1e-9
                )

            elif p_type == "SPHERE" and enable_nominal_snapping:
                if "radius" not in p:
                    p["diameter_status"] = "OBSERVATION_MISSING"
                    p["requires_confirmation"] = True
                else:
                    try:
                        raw_r = float(p["radius"])
                    except (TypeError, ValueError):
                        raw_r = float("nan")
                    if math.isfinite(raw_r) and raw_r > 0.0:
                        observed_diameter = raw_r * 2.0
                        snapped_d = snap_to_nominal_dimension(observed_diameter)
                        p["observed_diameter_mm"] = observed_diameter
                        p["nominal_diameter_proposal_mm"] = snapped_d
                        p["diameter_delta_mm"] = snapped_d - observed_diameter
                        radius_uncertainty = _uncertainty_value(
                            p.get("radius_uncertainty_mm")
                        )
                        propagated_radius_uncertainty = (
                            2.0 * radius_uncertainty
                            if isinstance(radius_uncertainty, float)
                            else None
                        )
                        p["diameter_uncertainty_mm"] = _uncertainty_value(
                            p.get("diameter_uncertainty_mm"),
                            propagated_radius_uncertainty,
                            p.get("uncertainty_mm"),
                        )
                        p["diameter_proposal_source"] = "NOMINAL_TABLE_INFERENCE"
                        p["requires_confirmation"] = (
                            abs(snapped_d - observed_diameter) > 1e-9
                        )
                    else:
                        p["diameter_status"] = "INVALID_OBSERVATION"
                        p["requires_confirmation"] = True

            refined.append(p)
        return refined
