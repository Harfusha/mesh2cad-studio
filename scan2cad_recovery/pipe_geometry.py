"""Hollow cylindrical swept pipe elbow geometry reconstruction (§RE-006).

Supports industrial pipe elbows (DIN 2605, ASME B16.9, ISO 3419):
- Swept circular cross-section along planar circular arc (90-deg or 45-deg bend)
- Centerline bend radius R_bend
- Pipe outer diameter D_outer and inner bore diameter D_inner (wall thickness T_wall)
- Deterministic B-Rep CAD compilation via CadQuery TORUS_SEGMENT
"""

from __future__ import annotations
import math
from typing import Any
import numpy as np

from .cad_compiler import CadCompiler, CompilerError


class PipeGeometryError(ValueError):
    pass


def pipe_elbow_proposal(
    points_mm: np.ndarray,
    *,
    default_angle_deg: float = 90.0,
    default_wall_thickness_mm: float | None = None,
) -> dict[str, Any]:
    """Reconstruct swept pipe elbow from point cloud.

    1. Validates points and centers coordinate system.
    2. Identifies bend plane (XY) and computes transverse pipe diameter.
    3. Estimates centerline bend radius R_bend and pipe outer diameter D_outer.
    4. Synthesizes parametric CAD IR using TORUS_SEGMENT operation.
    5. Compiles to verified OpenCASCADE B-Rep solid.
    """
    pts = np.asarray(points_mm, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 30:
        raise PipeGeometryError("POINTS_MUST_BE_AT_LEAST_30_3D_COORDINATES")
    if not np.isfinite(pts).all():
        raise PipeGeometryError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    low = pts.min(axis=0)
    high = pts.max(axis=0)
    dims = high - low
    if any(d < 1.0 for d in dims):
        raise PipeGeometryError("DEGENERATE_PIPE_DIMENSIONS")

    # Center points in XY
    center = np.mean(pts, axis=0)
    centered = pts - center

    # Align principal axes: the thinnest dimension is typically perpendicular to the bend plane (Z)
    dim_order = np.argsort(dims)  # shortest is dim_order[0]
    z_axis_idx = int(dim_order[0])
    if z_axis_idx != 2:
        perm = [0, 1, 2]
        perm[z_axis_idx], perm[2] = perm[2], perm[z_axis_idx]
        pts = pts[:, perm]
        low = pts.min(axis=0)
        high = pts.max(axis=0)
        dims = high - low

    # Transverse pipe diameter: estimated from Z extent
    d_outer_raw = float(dims[2])
    if d_outer_raw < 3.0:
        raise PipeGeometryError("PIPE_DIAMETER_TOO_SMALL")
    d_outer = round(d_outer_raw, 2)
    r_outer = d_outer / 2.0

    # Centerline bend radius R_bend
    # In an elbow, XY extents are roughly R_bend + D_outer
    mean_xy_extent = (dims[0] + dims[1]) * 0.5
    r_bend_est = max(d_outer * 1.2, mean_xy_extent - r_outer)
    r_bend = round(float(r_bend_est), 2)

    # Wall thickness
    if default_wall_thickness_mm is not None and default_wall_thickness_mm > 0:
        t_wall = round(float(default_wall_thickness_mm), 2)
    else:
        # Standard pipe wall: roughly 10% to 15% of outer diameter, min 1mm
        t_wall = round(max(1.0, min(d_outer * 0.15, d_outer * 0.25)), 2)

    # Ensure inner radius is positive
    r_inner = max(0.5, r_outer - t_wall)
    d_inner = round(2.0 * r_inner, 2)
    t_wall = round(r_outer - r_inner, 2)

    angle_deg = round(float(default_angle_deg), 1)
    if angle_deg not in {30.0, 45.0, 60.0, 90.0, 180.0}:
        angle_deg = 90.0

    parameters: dict[str, Any] = {
        "bend_radius": r_bend,
        "outer_diameter": d_outer,
        "inner_diameter": d_inner,
        "wall_thickness": t_wall,
        "angle_deg": angle_deg,
    }

    features = [
        {
            "id": "swept_elbow_body",
            "operation": "TORUS_SEGMENT",
            "bend_radius": r_bend,
            "outer_radius": r_outer,
            "inner_radius": r_inner,
            "angle_deg": angle_deg,
            "parameters": {
                "bend_radius": r_bend,
                "outer_radius": r_outer,
                "inner_radius": r_inner,
                "angle_deg": angle_deg,
            },
        }
    ]

    cad_ir = {
        "version": "1.0",
        "units": "mm",
        "family": "SWEPT_PIPE_ELBOW",
        "parameters": parameters,
        "features": features,
        "result_feature_id": "swept_elbow_body",
    }

    compiler = CadCompiler(cad_ir)
    solid = compiler.compile_to_brep()
    shape: Any = solid.val()
    if not shape.isValid():
        raise PipeGeometryError("GENERATED_PIPE_ELBOW_BREP_IS_INVALID")

    volume = round(float(shape.Volume()), 4)

    return {
        "family": "SWEPT_PIPE_ELBOW",
        "status": "REVIEW_REQUIRED",
        "parameters": parameters,
        "cad_ir": cad_ir,
        "points_count": len(pts),
        "volume_mm3": volume,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "observations": {
            "bounds_mm": {
                "min": low.tolist(),
                "max": high.tolist(),
                "extents": dims.tolist(),
            },
            "bend_radius": r_bend,
            "outer_diameter": d_outer,
            "inner_diameter": d_inner,
            "wall_thickness": t_wall,
            "angle_deg": angle_deg,
        },
        "not_metrological_certification": True,
    }
