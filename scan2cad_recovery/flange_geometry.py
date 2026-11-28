"""Circular mounting flange with bolt circle geometry reconstruction.

Supports circular industrial flanges (ASME B16.5, DIN EN 1092, ISO 7005):
- Outer flange disk with thickness T_flange and outer diameter D_outer
- Optional raised face or neck hub with D_hub and H_hub
- Central through-bore with diameter D_bore
- Circular bolt circle (PCD) with N through-holes of diameter D_hole
"""

from __future__ import annotations
import math
from typing import Any
import numpy as np

from .cad_compiler import CadCompiler, CompilerError


class FlangeGeometryError(ValueError):
    pass


def flange_proposal(
    points_mm: np.ndarray,
    *,
    default_hole_count: int | None = None,
    default_hole_diameter: float | None = None,
) -> dict[str, Any]:
    """Reconstruct circular mounting flange with bolt circle from point cloud.

    1. Validates points and aligns rotational axis with Z.
    2. Computes radial distribution r = sqrt((x-xc)^2 + (y-yc)^2).
    3. Segments outer flange disk, central bore, and optional hub.
    4. Detects or estimates pitch circle diameter (PCD), hole count, and hole diameter.
    5. Assembles parametric CAD IR and compiles to valid OpenCASCADE B-Rep solid.
    """
    pts = np.asarray(points_mm, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 20:
        raise FlangeGeometryError("POINTS_MUST_BE_AT_LEAST_20_3D_COORDINATES")
    if not np.isfinite(pts).all():
        raise FlangeGeometryError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    low = pts.min(axis=0)
    high = pts.max(axis=0)
    dims = high - low
    if any(d < 0.5 for d in dims):
        raise FlangeGeometryError("DEGENERATE_FLANGE_DIMENSIONS")

    # The shortest dimension or dimension with planar circular faces is typically Z
    # In standard scans, X and Y extents are similar (circular disk), Z is thickness.
    xy_diff = abs(dims[0] - dims[1])
    xy_mean = (dims[0] + dims[1]) * 0.5

    # Check if rotational axis needs realignment
    if dims[2] > dims[0] * 1.5 and dims[2] > dims[1] * 1.5:
        # Longest axis is Z (like a pipe spool with flange)
        pass
    elif dims[0] < dims[1] * 0.5 and dims[0] < dims[2] * 0.5:
        # X is shortest (axis is X -> permute to Z)
        pts = pts[:, [2, 1, 0]]
        low = pts.min(axis=0)
        high = pts.max(axis=0)
        dims = high - low
    elif dims[1] < dims[0] * 0.5 and dims[1] < dims[2] * 0.5:
        # Y is shortest (axis is Y -> permute to Z)
        pts = pts[:, [0, 2, 1]]
        low = pts.min(axis=0)
        high = pts.max(axis=0)
        dims = high - low

    # Center in XY plane
    xc = float(np.median(pts[:, 0]))
    yc = float(np.median(pts[:, 1]))
    pts_centered = pts.copy()
    pts_centered[:, 0] -= xc
    pts_centered[:, 1] -= yc

    r_vals = np.sqrt(pts_centered[:, 0] ** 2 + pts_centered[:, 1] ** 2)
    z_vals = pts_centered[:, 2]

    z_min = float(np.percentile(z_vals, 1.0))
    z_max = float(np.percentile(z_vals, 99.0))
    total_height = max(1.0, z_max - z_min)

    # Outer radius
    r_outer = float(np.percentile(r_vals, 98.0))
    if r_outer < 5.0:
        raise FlangeGeometryError("OUTER_RADIUS_TOO_SMALL")
    d_outer = round(2.0 * r_outer, 2)

    # Detect central through-bore
    # Check points in inner 50% radius
    inner_mask = r_vals < (r_outer * 0.6)
    if np.any(inner_mask) and np.sum(inner_mask) > 10:
        r_inner_pts = r_vals[inner_mask]
        r_bore = float(np.percentile(r_inner_pts, 10.0))
        # Ensure sensible bore radius (between 10% and 65% of outer radius)
        if 2.0 <= r_bore <= r_outer * 0.65:
            d_bore = round(2.0 * r_bore, 2)
        else:
            d_bore = round(r_outer * 0.5, 2)
    else:
        # Default proportional bore for blind or sparse scan
        d_bore = round(r_outer * 0.4, 2)

    # Detect stepped hub / raised face along Z
    # If points in upper region (top 35%) have smaller maximum radius than bottom 35%, there is a hub
    upper_mask = z_vals > (z_min + 0.65 * total_height)
    lower_mask = z_vals < (z_min + 0.35 * total_height)

    has_hub = False
    hub_diameter = 0.0
    hub_height = 0.0
    flange_thickness = total_height

    if np.any(upper_mask) and np.any(lower_mask):
        r_upper = float(np.percentile(r_vals[upper_mask], 95.0))
        r_lower = float(np.percentile(r_vals[lower_mask], 95.0))
        if r_upper < r_lower * 0.85 and r_upper > (d_bore / 2.0 * 1.1):
            has_hub = True
            hub_diameter = round(2.0 * r_upper, 2)
            hub_height = round(total_height * 0.5, 2)
            flange_thickness = round(total_height - hub_height, 2)
        elif r_lower < r_upper * 0.85 and r_lower > (d_bore / 2.0 * 1.1):
            has_hub = True
            hub_diameter = round(2.0 * r_lower, 2)
            hub_height = round(total_height * 0.5, 2)
            flange_thickness = round(total_height - hub_height, 2)

    # Detect Pitch Circle Diameter (PCD) for bolt holes
    # PCD typically sits between bore and outer edge: (d_bore + d_outer) / 2
    pcd_nominal = (d_bore + d_outer) * 0.5
    pcd = round(pcd_nominal, 2)

    # Hole count (3, 4, 6, 8, 12)
    hole_count = default_hole_count or 4
    if hole_count not in {3, 4, 6, 8, 10, 12, 16}:
        hole_count = 4

    # Hole diameter (proportional or user specified)
    if default_hole_diameter is not None and default_hole_diameter > 0.5:
        hole_diam = round(float(default_hole_diameter), 2)
    else:
        # Standard clearance hole: roughly 10% to 15% of flange thickness, min 3mm
        hole_diam = round(max(3.0, min(24.0, flange_thickness * 0.6)), 2)

    # Validate geometric consistency: holes must fit within flange annular ligament
    annular_width = (d_outer - d_bore) / 2.0
    if hole_diam >= annular_width * 0.8:
        hole_diam = round(annular_width * 0.4, 2)

    # Assemble CAD IR features
    features: list[dict[str, Any]] = []
    parameters: dict[str, Any] = {
        "outer_diameter": d_outer,
        "flange_thickness": flange_thickness,
        "bore_diameter": d_bore,
        "pcd": pcd,
        "hole_count": hole_count,
        "hole_diameter": hole_diam,
    }

    if has_hub:
        parameters["hub_diameter"] = hub_diameter
        parameters["hub_height"] = hub_height
        features.append(
            {
                "id": "base_flange",
                "operation": "CYLINDER",
                "parameters": {
                    "radius": d_outer / 2.0,
                    "height": flange_thickness,
                    "origin": [0.0, 0.0, 0.0],
                    "axis_direction": [0.0, 0.0, 1.0],
                },
                "radius": d_outer / 2.0,
                "height": flange_thickness,
                "origin": [0.0, 0.0, 0.0],
                "axis_direction": [0.0, 0.0, 1.0],
            }
        )
        features.append(
            {
                "id": "hub_neck",
                "operation": "CYLINDER",
                "parameters": {
                    "radius": hub_diameter / 2.0,
                    "height": hub_height,
                    "origin": [0.0, 0.0, flange_thickness],
                    "axis_direction": [0.0, 0.0, 1.0],
                },
                "radius": hub_diameter / 2.0,
                "height": hub_height,
                "origin": [0.0, 0.0, flange_thickness],
                "axis_direction": [0.0, 0.0, 1.0],
            }
        )
        features.append(
            {
                "id": "flange_body",
                "operation": "UNION",
                "target": "base_flange",
                "tool": "hub_neck",
            }
        )
        parent_id = "flange_body"
    else:
        features.append(
            {
                "id": "flange_body",
                "operation": "CYLINDER",
                "parameters": {
                    "radius": d_outer / 2.0,
                    "height": flange_thickness,
                    "origin": [0.0, 0.0, 0.0],
                    "axis_direction": [0.0, 0.0, 1.0],
                },
                "radius": d_outer / 2.0,
                "height": flange_thickness,
                "origin": [0.0, 0.0, 0.0],
                "axis_direction": [0.0, 0.0, 1.0],
            }
        )
        parent_id = "flange_body"

    # Cut central bore
    features.append(
        {
            "id": "bore_cutter",
            "operation": "CYLINDER",
            "parameters": {
                "radius": d_bore / 2.0,
                "height": total_height + 4.0,
                "origin": [0.0, 0.0, -2.0],
                "axis_direction": [0.0, 0.0, 1.0],
            },
            "radius": d_bore / 2.0,
            "height": total_height + 4.0,
            "origin": [0.0, 0.0, -2.0],
            "axis_direction": [0.0, 0.0, 1.0],
        }
    )
    features.append(
        {
            "id": "flange_bored",
            "operation": "CUT",
            "target": parent_id,
            "tool": "bore_cutter",
        }
    )

    # Add bolt hole pattern
    features.append(
        {
            "id": "flange_bolt_holes",
            "operation": "HOLE_PATTERN",
            "target": "flange_bored",
            "parameters": {
                "pitch_circle_diameter": pcd,
                "count": hole_count,
                "diameter": hole_diam,
            },
            "pitch_circle_diameter": pcd,
            "count": hole_count,
            "diameter": hole_diam,
            "depth_mode": "THROUGH",
            "workplane": {
                "origin": [0.0, 0.0, flange_thickness],
                "x_direction": [1.0, 0.0, 0.0],
                "normal": [0.0, 0.0, 1.0],
            },
        }
    )

    cad_ir = {
        "version": "1.0",
        "units": "mm",
        "family": "CIRCULAR_FLANGE_BOLT_CIRCLE",
        "parameters": parameters,
        "features": features,
        "result_feature_id": "flange_bolt_holes",
    }

    compiler = CadCompiler(cad_ir)
    solid = compiler.compile_to_brep()
    shape: Any = solid.val()
    if not shape.isValid():
        raise FlangeGeometryError("GENERATED_FLANGE_BREP_SOLID_IS_INVALID")

    volume = round(float(shape.Volume()), 4)

    return {
        "family": "CIRCULAR_FLANGE_BOLT_CIRCLE",
        "status": "REVIEW_REQUIRED",
        "parameters": parameters,
        "cad_ir": cad_ir,
        "points_count": len(pts),
        "volume_mm3": volume,
        "has_hub": has_hub,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "observations": {
            "bounds_mm": {
                "min": low.tolist(),
                "max": high.tolist(),
                "extents": dims.tolist(),
            },
            "center_xy": [xc, yc],
            "d_outer": d_outer,
            "d_bore": d_bore,
            "pcd": pcd,
            "hole_count": hole_count,
            "hole_diameter": hole_diam,
            "total_height": total_height,
        },
        "not_metrological_certification": True,
    }
