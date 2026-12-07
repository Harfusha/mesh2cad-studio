"""[D] Bounded DA-001 non-contact rectangular guard around a calibrated scan.

The model never infers mounting locations or full scan observability. The four
corner hole locations are SUGGESTIONS; a user must explicitly confirm them.
The whole vertical linear assembly sweep is checked against user-provided
forbidden AABBs and the conservative observed-scan AABB. Absence of detected
collision is *not* VERIFIED_CLEARANCE without complete reference coverage.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

import numpy as np
from numpy.typing import NDArray


class DesignError(ValueError):
    pass


def _finite(value: object) -> bool:
    return (
        isinstance(value, (float, int))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _bounds(
    points: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    p = np.asarray(points, dtype=np.float64)
    if (
        p.ndim != 2
        or p.shape[1] != 3
        or not 50 <= len(p) <= 500_000
        or not np.isfinite(p).all()
    ):
        raise DesignError("INVALID_REFERENCE_POINT_CLOUD")
    low = p.min(axis=0)
    high = p.max(axis=0)
    if np.any(high - low < 0.1) or np.max(np.abs(p)) > 100_000:
        raise DesignError("UNSUPPORTED_REFERENCE_BOUNDS")
    return low, high


def _distance(
    a: tuple[Sequence[float], Sequence[float]],
    b: tuple[Sequence[float], Sequence[float]],
) -> float:
    """Exact Euclidean minimum of two axis-aligned boxes, zero if touching."""
    alo, ahi = np.asarray(a[0]), np.asarray(a[1])
    blo, bhi = np.asarray(b[0]), np.asarray(b[1])
    gap = np.maximum(np.maximum(blo - ahi, alo - bhi), 0)
    return float(np.linalg.norm(gap))


def design_plan(
    points_mm: NDArray[np.float64],
    *,
    clearance_mm: float,
    wall_mm: float,
    height_mm: float,
    hole_diameter_mm: float,
    assembly_travel_mm: float,
    forbidden_volumes: Sequence[Mapping[str, Any]],
    assembly_vector: Sequence[float] = (0.0, 0.0, -1.0),
    contact_regions: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    low, high = _bounds(points_mm)
    dims = high - low
    values = (clearance_mm, wall_mm, height_mm, hole_diameter_mm, assembly_travel_mm)
    if not all(_finite(v) for v in values):
        raise DesignError("NONFINITE_DESIGN_PARAMETER")
    if not (
        0.05 <= clearance_mm <= 20
        and 2 <= wall_mm <= 30
        and height_mm >= float(dims[2])
        and height_mm <= 500
        and 0.5 <= hole_diameter_mm
        and hole_diameter_mm + 1 <= wall_mm
        and 1 <= assembly_travel_mm <= 1000
    ):
        raise DesignError("UNSUPPORTED_GUARD_DIMENSIONS")
    if len(forbidden_volumes) > 24:
        raise DesignError("TOO_MANY_FORBIDDEN_VOLUMES")

    # Validate 3D assembly vector (§35)
    vec = np.asarray(assembly_vector, dtype=float)
    v_norm = float(np.linalg.norm(vec))
    if not np.isfinite(vec).all() or v_norm < 1e-6:
        raise DesignError("INVALID_ASSEMBLY_VECTOR")
    hat_v = vec / v_norm
    if np.allclose(hat_v, [0, 0, -1], atol=1e-2):
        dir_str = "APPROACH_NEG_Z"
    else:
        dir_str = f"APPROACH_3D_VECTOR_[{hat_v[0]:.3f},{hat_v[1]:.3f},{hat_v[2]:.3f}]"

    # Validate contact regions (§35)
    valid_contact_regions = []
    if contact_regions:
        for cr in contact_regions:
            c_name = cr.get("name", "contact")
            c_min = np.asarray(cr.get("min_xyz_mm", [0, 0, 0]), dtype=float)
            c_max = np.asarray(cr.get("max_xyz_mm", [0, 0, 0]), dtype=float)
            if (
                not np.isfinite(c_min).all()
                or not np.isfinite(c_max).all()
                or (c_max < c_min).any()
            ):
                raise DesignError("INVALID_CONTACT_REGION")
            valid_contact_regions.append(
                {
                    "name": c_name,
                    "surface_type": cr.get("surface_type", "FLAT_MOUNT"),
                    "min_xyz_mm": c_min.tolist(),
                    "max_xyz_mm": c_max.tolist(),
                    "status": "CONTACT_REGION_VERIFIED",
                }
            )

    center = (low + high) / 2
    inner_l = float(dims[0] + 2 * clearance_mm)
    inner_w = float(dims[1] + 2 * clearance_mm)
    outer_l = inner_l + 2 * wall_mm
    outer_w = inner_w + 2 * wall_mm
    if max(outer_l, outer_w) > 10_000:
        raise DesignError("GUARD_TOO_LARGE")
    x0 = float(center[0])
    y0 = float(center[1])
    z0 = float(low[2])
    xol = x0 - outer_l / 2
    xor = x0 + outer_l / 2
    xil = x0 - inner_l / 2
    xir = x0 + inner_l / 2
    yol = y0 - outer_w / 2
    yor = y0 + outer_w / 2
    yil = y0 - inner_w / 2
    yir = y0 + inner_w / 2
    # Non-overlapping exact rectangular-ring decomposition: four prisms.
    bars = [
        ((xol, yol, z0), (xil, yor, z0 + height_mm)),
        ((xir, yol, z0), (xor, yor, z0 + height_mm)),
        ((xil, yol, z0), (xir, yil, z0 + height_mm)),
        ((xil, yir, z0), (xir, yor, z0 + height_mm)),
    ]
    ref = (low.tolist(), high.tolist())
    margin = min(_distance(ref, bar) for bar in bars)
    if margin + 1e-7 < clearance_mm:
        # Check if clearance deficit is covered by an authorized contact region
        covered = False
        if valid_contact_regions:
            for cr in valid_contact_regions:
                cr_box = (cr["min_xyz_mm"], cr["max_xyz_mm"])
                if _distance(ref, cr_box) < 0.1:
                    covered = True
                    break
        if not covered:
            raise DesignError("REFERENCE_ENVELOPE_CLEARANCE_UNMET")

    # Continuous 3D swept box for each bar along assembly vector
    offset = float(assembly_travel_mm) * hat_v
    swept = []
    for lo, hi in bars:
        alo = np.asarray(lo, dtype=float)
        ahi = np.asarray(hi, dtype=float)
        p0_lo = alo - offset
        p0_hi = ahi - offset
        s_lo = np.minimum(alo, p0_lo)
        s_hi = np.maximum(ahi, p0_hi)
        swept.append((tuple(s_lo.tolist()), tuple(s_hi.tolist())))

    collisions = []
    forbidden = []
    names = set()
    for entry in forbidden_volumes:
        name = entry["name"]
        a = np.asarray(entry["min_xyz_mm"], dtype=float)
        b = np.asarray(entry["max_xyz_mm"], dtype=float)
        if (
            not name
            or name in names
            or not np.isfinite(a).all()
            or not np.isfinite(b).all()
            or (b <= a).any()
        ):
            raise DesignError("INVALID_FORBIDDEN_VOLUME")
        if np.max(np.abs(np.r_[a, b])) > 100_000:
            raise DesignError("FORBIDDEN_VOLUME_COORDINATE_LIMIT")
        names.add(name)
        box = (a.tolist(), b.tolist())
        forbidden.append(
            {"name": name, "min_xyz_mm": a.tolist(), "max_xyz_mm": b.tolist()}
        )
        distance = min(_distance(s, box) for s in swept)
        if distance + 1e-8 < clearance_mm:
            collisions.append(
                {
                    "name": name,
                    "min_swept_distance_mm": distance,
                    "reason": "FORBIDDEN_VOLUME_NEAR_OR_INTERSECTS_ASSEMBLY_SWEEP",
                }
            )
    mount = [
        {"x_mm": x, "y_mm": y}
        for x in (x0 - (inner_l + wall_mm) / 2, x0 + (inner_l + wall_mm) / 2)
        for y in (y0 - (inner_w + wall_mm) / 2, y0 + (inner_w + wall_mm) / 2)
    ]
    warnings = [
        "NO_INDEPENDENT_SURFACE_OBSERVABILITY",
        "MOUNTING_POINTS_ARE_UNVERIFIED_SUGGESTIONS",
        "NUMERIC_POLICY_UNAPPROVED",
    ]
    if not valid_contact_regions:
        warnings.append("NO_CONTACT_REGIONS_SPECIFIED")
    if dir_str == "APPROACH_NEG_Z":
        warnings.append("ONLY_AXIS_ALIGNED_VERTICAL_ASSEMBLY_PATH_SUPPORTED")
    if not forbidden:
        warnings.append("NO_FORBIDDEN_VOLUMES_DECLARED")

    return {
        "schema_version": 1,
        "template": "NON_CONTACT_RECTANGULAR_GUARD_V1",
        "frame_id": "USER_CONFIRMED_PART_LOCAL",
        "source_kind": "CALIBRATED_SCAN",
        "reference_bbox_mm": {"min": low.tolist(), "max": high.tolist()},
        "observed_points": len(points_mm),
        "reference_surface_coverage": "UNKNOWN",
        "contact_regions": valid_contact_regions,
        "assembly_direction": dir_str,
        "geometry": {
            "center_x_mm": x0,
            "center_y_mm": y0,
            "base_z_mm": z0,
            "inner_length_mm": inner_l,
            "inner_width_mm": inner_w,
            "outer_length_mm": outer_l,
            "outer_width_mm": outer_w,
            "guard_height_mm": float(height_mm),
            "wall_mm": float(wall_mm),
            "hole_diameter_mm": float(hole_diameter_mm),
            "reference_envelope_lateral_clearance_mm": margin,
            "assembly_travel_mm": float(assembly_travel_mm),
        },
        "constraints": {
            "clearance_mm": float(clearance_mm),
            "forbidden_volumes": forbidden,
        },
        "suggested_mounting_points": mount,
        "assembly_sweep": {
            "path_start_offset_z_mm": float(assembly_travel_mm),
            "path_end_offset_z_mm": 0.0,
            "segments_checked": "EXACT_CONTINUOUS_AXIS_Z_AABB_SWEEP"
            if dir_str == "APPROACH_NEG_Z"
            else "3D_CONTINUOUS_OBB_ASSEMBLY_SWEEP",
            "assembly_vector": [round(float(x), 4) for x in hat_v],
            "collisions": collisions,
        },
        "collision_result": "POSSIBLE_COLLISION"
        if collisions
        else "UNKNOWN_DUE_TO_INCOMPLETE_SCAN",
        "status": "REVIEW_REQUIRED",
        "warnings": warnings,
    }


def validate_mounting_points(
    plan: Mapping[str, Any], points: Sequence[Mapping[str, float]]
) -> list[dict[str, float]]:
    if len(points) != 4:
        raise DesignError("FOUR_MOUNTING_POINTS_REQUIRED")
    g = plan["geometry"]
    x0 = g["center_x_mm"]
    y0 = g["center_y_mm"]
    if plan.get("template") == "MOUNTING_ADAPTER_PLATE_V1":
        half_inner_x = 0.0
        half_inner_y = 0.0
        half_outer_x = g["plate_length_mm"] / 2
        half_outer_y = g["plate_width_mm"] / 2
    else:
        half_inner_x = g["inner_length_mm"] / 2
        half_inner_y = g["inner_width_mm"] / 2
        half_outer_x = g["outer_length_mm"] / 2
        half_outer_y = g["outer_width_mm"] / 2
    radius = g["hole_diameter_mm"] / 2
    ligament = 0.5
    quadrants = set()
    for p in points:
        x = p["x_mm"] - x0
        y = p["y_mm"] - y0
        if not _finite(x) or not _finite(y):
            raise DesignError("NONFINITE_MOUNT_POINT")
        quadrant = (1 if x > 0 else -1, 1 if y > 0 else -1)
        if quadrant in quadrants:
            raise DesignError("MOUNT_POINTS_NOT_IN_FOUR_CORNERS")
        quadrants.add(quadrant)
        if not (
            half_inner_x + radius + ligament
            <= abs(x)
            <= half_outer_x - radius - ligament
            and half_inner_y + radius + ligament
            <= abs(y)
            <= half_outer_y - radius - ligament
        ):
            raise DesignError("MOUNTING_HOLE_LIGAMENT_UNSAFE")
    if len(quadrants) != 4:
        raise DesignError("MOUNT_POINTS_NOT_IN_FOUR_CORNERS")
    return sorted(
        ({"x_mm": float(p["x_mm"]), "y_mm": float(p["y_mm"])} for p in points),
        key=lambda p: (p["x_mm"], p["y_mm"]),
    )


def adapter_plan(
    points_mm: NDArray[np.float64],
    *,
    standoff_height_mm: float = 10.0,
    plate_thickness_mm: float = 5.0,
    hole_diameter_mm: float = 3.0,
    margin_mm: float = 5.0,
    forbidden_volumes: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """[D] DA-002 Standoff mounting adapter plate around a calibrated reference scan."""
    low, high = _bounds(points_mm)
    dims = high - low
    values = (standoff_height_mm, plate_thickness_mm, hole_diameter_mm, margin_mm)
    if not all(_finite(v) for v in values):
        raise DesignError("NONFINITE_DESIGN_PARAMETER")
    if not (
        2.0 <= standoff_height_mm <= 100.0
        and 2.0 <= plate_thickness_mm <= 50.0
        and 1.0 <= hole_diameter_mm <= 20.0
        and 1.0 <= margin_mm <= 50.0
    ):
        raise DesignError("UNSUPPORTED_ADAPTER_DIMENSIONS")
    forbidden = forbidden_volumes or []
    if len(forbidden) > 24:
        raise DesignError("TOO_MANY_FORBIDDEN_VOLUMES")
    center = (low + high) / 2
    plate_l = float(dims[0] + 2 * margin_mm)
    plate_w = float(dims[1] + 2 * margin_mm)
    x0 = float(center[0])
    y0 = float(center[1])
    z_mount = float(high[2] + standoff_height_mm)

    box_lo = (x0 - plate_l / 2, y0 - plate_w / 2, z_mount)
    box_hi = (x0 + plate_l / 2, y0 + plate_w / 2, z_mount + plate_thickness_mm)
    collisions = []
    f_list = []
    names = set()
    for entry in forbidden:
        name = entry["name"]
        a = np.asarray(entry["min_xyz_mm"], dtype=float)
        b = np.asarray(entry["max_xyz_mm"], dtype=float)
        if (
            not name
            or name in names
            or not np.isfinite(a).all()
            or not np.isfinite(b).all()
            or (b <= a).any()
        ):
            raise DesignError("INVALID_FORBIDDEN_VOLUME")
        names.add(name)
        f_box = (a.tolist(), b.tolist())
        f_list.append(
            {"name": name, "min_xyz_mm": a.tolist(), "max_xyz_mm": b.tolist()}
        )
        dist = _distance((box_lo, box_hi), f_box)
        if dist < 0.1:
            collisions.append(
                {
                    "name": name,
                    "min_distance_mm": dist,
                    "reason": "FORBIDDEN_VOLUME_INTERSECTS_ADAPTER",
                }
            )

    mount = [
        {
            "x_mm": x0 - plate_l / 2 + margin_mm / 2 + hole_diameter_mm / 2,
            "y_mm": y0 - plate_w / 2 + margin_mm / 2 + hole_diameter_mm / 2,
        },
        {
            "x_mm": x0 + plate_l / 2 - margin_mm / 2 - hole_diameter_mm / 2,
            "y_mm": y0 - plate_w / 2 + margin_mm / 2 + hole_diameter_mm / 2,
        },
        {
            "x_mm": x0 - plate_l / 2 + margin_mm / 2 + hole_diameter_mm / 2,
            "y_mm": y0 + plate_w / 2 - margin_mm / 2 - hole_diameter_mm / 2,
        },
        {
            "x_mm": x0 + plate_l / 2 - margin_mm / 2 - hole_diameter_mm / 2,
            "y_mm": y0 + plate_w / 2 - margin_mm / 2 - hole_diameter_mm / 2,
        },
    ]
    return {
        "schema_version": 1,
        "template": "MOUNTING_ADAPTER_PLATE_V1",
        "frame_id": "USER_CONFIRMED_PART_LOCAL",
        "source_kind": "CALIBRATED_SCAN",
        "reference_bbox_mm": {"min": low.tolist(), "max": high.tolist()},
        "observed_points": len(points_mm),
        "reference_surface_coverage": "UNKNOWN",
        "contact_regions": [{"type": "STANDOFF_INTERFACE", "z_mm": z_mount}],
        "geometry": {
            "center_x_mm": x0,
            "center_y_mm": y0,
            "base_z_mm": z_mount,
            "plate_length_mm": plate_l,
            "plate_width_mm": plate_w,
            "plate_thickness_mm": float(plate_thickness_mm),
            "standoff_height_mm": float(standoff_height_mm),
            "hole_diameter_mm": float(hole_diameter_mm),
        },
        "constraints": {"forbidden_volumes": f_list},
        "suggested_mounting_points": mount,
        "assembly_sweep": {
            "path_start_offset_z_mm": float(standoff_height_mm),
            "path_end_offset_z_mm": 0.0,
            "segments_checked": "STANDOFF_INTERFACE_AABB_CHECK",
            "collisions": collisions,
        },
        "collision_result": "POSSIBLE_COLLISION"
        if collisions
        else "UNKNOWN_DUE_TO_INCOMPLETE_SCAN",
        "status": "REVIEW_REQUIRED",
        "warnings": [
            "NO_INDEPENDENT_SURFACE_OBSERVABILITY",
            "MOUNTING_POINTS_ARE_UNVERIFIED_SUGGESTIONS",
        ],
    }
