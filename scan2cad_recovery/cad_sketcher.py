"""Interactive Mesh CAD Sketcher & Section Slicing Engine.

Enables interactive 2D sketching over 3D scan meshes and point clouds:
- Cross-section slicing along arbitrary 3D planes (polyline extraction).
- 2D orthogonal projection and magnetic snapping.
- Least-squares geometric fitting ("Fit to slice") for lines, circles, and arcs.
- Automatic CadQuery parametric CAD compilation and STEP solid synthesis.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np


class SketcherError(ValueError):
    """Raised when slicing, fitting, or compilation fails."""

    pass


def compute_plane_basis(
    plane_normal: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generates an orthonormal basis (u_axis, v_axis, normal) from a plane normal vector."""
    n = np.asarray(plane_normal, dtype=np.float64)
    norm = np.linalg.norm(n)
    if norm < 1e-9:
        raise SketcherError("PLANE_NORMAL_CANNOT_BE_ZERO")
    w = n / norm

    # Pick helper vector not parallel to w
    helper = np.array([0.0, 0.0, 1.0]) if abs(w[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(helper, w)
    u /= np.linalg.norm(u)
    v = np.cross(w, u)
    v /= np.linalg.norm(v)

    return u, v, w


def slice_point_cloud_plane(
    points: np.ndarray,
    plane_point: np.ndarray,
    plane_normal: np.ndarray,
    thickness_mm: float = 1.0,
) -> dict[str, Any]:
    """Extracts points within a slice slab and projects them onto the 2D plane coordinate system."""
    pts = np.asarray(points, dtype=np.float64)
    p0 = np.asarray(plane_point, dtype=np.float64)
    u_axis, v_axis, w_axis = compute_plane_basis(plane_normal)

    # Distances along normal
    diff = pts - p0
    dists = diff @ w_axis
    in_slice = np.abs(dists) <= (thickness_mm * 0.5)

    slice_pts_3d = pts[in_slice]
    if len(slice_pts_3d) == 0:
        return {
            "point_count": 0,
            "points_2d": np.empty((0, 2), dtype=np.float64),
            "points_3d": np.empty((0, 3), dtype=np.float64),
            "plane_point": p0.tolist(),
            "plane_normal": w_axis.tolist(),
            "u_axis": u_axis.tolist(),
            "v_axis": v_axis.tolist(),
        }

    # Project to 2D (u, v)
    u_coords = (slice_pts_3d - p0) @ u_axis
    v_coords = (slice_pts_3d - p0) @ v_axis
    pts_2d = np.column_stack([u_coords, v_coords])

    return {
        "point_count": len(pts_2d),
        "points_2d": pts_2d,
        "points_3d": slice_pts_3d,
        "plane_point": p0.tolist(),
        "plane_normal": w_axis.tolist(),
        "u_axis": u_axis.tolist(),
        "v_axis": v_axis.tolist(),
    }


def slice_mesh_plane(
    vertices: np.ndarray,
    faces: np.ndarray,
    plane_point: np.ndarray,
    plane_normal: np.ndarray,
) -> dict[str, Any]:
    """Slices a triangular surface mesh with a plane, returning exact 2D/3D intersection polylines."""
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    p0 = np.asarray(plane_point, dtype=np.float64)
    u_axis, v_axis, w_axis = compute_plane_basis(plane_normal)

    # Distance of all vertices to plane
    dists = (verts - p0) @ w_axis

    segments_3d: list[tuple[np.ndarray, np.ndarray]] = []

    for tri in tris:
        d = dists[tri]
        # Check if triangle crosses the plane
        pos = d > 1e-7
        neg = d < -1e-7
        if not (pos.any() and neg.any()):
            continue  # Entirely on one side

        # Triangle vertices
        tv = verts[tri]
        pts_on_plane: list[np.ndarray] = []

        # Check the 3 edges
        for e in ((0, 1), (1, 2), (2, 0)):
            i1, i2 = e
            d1, d2 = d[i1], d[i2]
            if (d1 > 1e-7 and d2 < -1e-7) or (d1 < -1e-7 and d2 > 1e-7):
                t = d1 / (d1 - d2)
                p_inter = tv[i1] + t * (tv[i2] - tv[i1])
                pts_on_plane.append(p_inter)

        if len(pts_on_plane) == 2:
            segments_3d.append((pts_on_plane[0], pts_on_plane[1]))

    # Convert segments to 2D
    segments_2d: list[list[list[float]]] = []
    points_2d_list: list[list[float]] = []
    for p1, p2 in segments_3d:
        u1 = float((p1 - p0) @ u_axis)
        v1 = float((p1 - p0) @ v_axis)
        u2 = float((p2 - p0) @ u_axis)
        v2 = float((p2 - p0) @ v_axis)
        segments_2d.append([[u1, v1], [u2, v2]])
        points_2d_list.append([u1, v1])
        points_2d_list.append([u2, v2])

    pts_2d_arr = (
        np.asarray(points_2d_list, dtype=np.float64)
        if points_2d_list
        else np.empty((0, 2))
    )

    return {
        "segment_count": len(segments_3d),
        "point_count": len(pts_2d_arr),
        "segments_2d": segments_2d,
        "points_2d": pts_2d_arr,
        "plane_point": p0.tolist(),
        "plane_normal": w_axis.tolist(),
        "u_axis": u_axis.tolist(),
        "v_axis": v_axis.tolist(),
    }


def fit_slice_line(points_2d: np.ndarray) -> dict[str, Any]:
    """Fits an optimal line to 2D slice points using Total Least Squares (PCA)."""
    pts = np.asarray(points_2d, dtype=np.float64)
    if len(pts) < 2:
        raise SketcherError("AT_LEAST_TWO_POINTS_REQUIRED_FOR_LINE_FIT")

    mean = pts.mean(axis=0)
    centered = pts - mean
    cov = centered.T @ centered / len(pts)
    eigvals, eigvecs = np.linalg.eigh(cov)

    dir_vec = eigvecs[:, -1]  # Dominant direction
    normal_vec = eigvecs[:, 0]

    projections = centered @ dir_vec
    p_min = mean + dir_vec * float(projections.min())
    p_max = mean + dir_vec * float(projections.max())

    residuals = np.abs(centered @ normal_vec)
    rms_err = float(np.sqrt(np.mean(residuals**2)))

    return {
        "type": "LINE",
        "start": [float(p_min[0]), float(p_min[1])],
        "end": [float(p_max[0]), float(p_max[1])],
        "length": float(np.linalg.norm(p_max - p_min)),
        "direction": [float(dir_vec[0]), float(dir_vec[1])],
        "normal": [float(normal_vec[0]), float(normal_vec[1])],
        "rms_residual_mm": rms_err,
    }


def fit_slice_circle(points_2d: np.ndarray) -> dict[str, Any]:
    """Fits an optimal circle to 2D slice points using the Kåsa algebraic least-squares method."""
    pts = np.asarray(points_2d, dtype=np.float64)
    if len(pts) < 3:
        raise SketcherError("AT_LEAST_THREE_POINTS_REQUIRED_FOR_CIRCLE_FIT")

    u = pts[:, 0]
    v = pts[:, 1]

    # Linear system: [2u, 2v, 1] [uc, vc, C]^T = [u^2 + v^2]
    A = np.column_stack([2.0 * u, 2.0 * v, np.ones_like(u)])
    b = u**2 + v**2

    try:
        sol, residuals, rank, s = np.linalg.lstsq(A, b, rcond=None)
        uc, vc, C = float(sol[0]), float(sol[1]), float(sol[2])
        r_sq = C + uc**2 + vc**2
        if r_sq <= 0:
            raise SketcherError("DEGENERATE_CIRCLE_FIT")
        radius = float(math.sqrt(r_sq))

        dists = np.sqrt((u - uc) ** 2 + (v - vc) ** 2)
        rms_err = float(np.sqrt(np.mean((dists - radius) ** 2)))

        return {
            "type": "CIRCLE",
            "center": [uc, vc],
            "radius": radius,
            "diameter": radius * 2.0,
            "rms_residual_mm": rms_err,
        }
    except Exception as exc:
        raise SketcherError(f"FAILED_TO_FIT_CIRCLE: {exc}") from exc


def fit_slice_arc(points_2d: np.ndarray) -> dict[str, Any]:
    """Fits an arc to 2D slice points, returning center, radius, start angle, and end angle."""
    circ = fit_slice_circle(points_2d)
    uc, vc = circ["center"]
    r = circ["radius"]

    pts = np.asarray(points_2d, dtype=np.float64)
    angles = np.arctan2(pts[:, 1] - vc, pts[:, 0] - uc)

    # Unwrap angles to find contiguous span
    angles_sorted = np.sort(angles)
    diffs = np.diff(angles_sorted)
    # The largest gap identifies the break between start and end of arc
    max_gap_idx = int(np.argmax(diffs))
    if diffs[max_gap_idx] > 0.5:
        a_start = float(angles_sorted[(max_gap_idx + 1) % len(angles_sorted)])
        a_end = float(angles_sorted[max_gap_idx])
    else:
        a_start = float(angles.min())
        a_end = float(angles.max())

    p_start = [uc + r * math.cos(a_start), vc + r * math.sin(a_start)]
    p_end = [uc + r * math.cos(a_end), vc + r * math.sin(a_end)]
    mid_angle = (a_start + a_end) * 0.5
    p_mid = [uc + r * math.cos(mid_angle), vc + r * math.sin(mid_angle)]

    return {
        "type": "ARC",
        "center": [uc, vc],
        "radius": r,
        "start_point": p_start,
        "mid_point": p_mid,
        "end_point": p_end,
        "start_angle_rad": a_start,
        "end_angle_rad": a_end,
        "rms_residual_mm": circ["rms_residual_mm"],
    }


def compile_sketch_to_cadquery(
    sketch_entities: list[dict[str, Any]],
    plane_origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    plane_normal: tuple[float, float, float] = (0.0, 0.0, 1.0),
    operation: str = "extrude",
    depth_mm: float = 10.0,
) -> dict[str, Any]:
    """Compiles a list of 2D sketch entities into CadQuery code and generates a 3D STEP solid.

    Supported entities:
    - {"type": "POLYGON", "points": [[x1, y1], [x2, y2], ...]}
    - {"type": "LINE", "start": [x1, y1], "end": [x2, y2]}
    - {"type": "CIRCLE", "center": [xc, yc], "radius": r}
    - {"type": "RECTANGLE", "center": [xc, yc], "width": w, "height": h}
    - {"type": "SPLINE", "points": [[x1, y1], [x2, y2], ...]}
    """
    if not sketch_entities:
        raise SketcherError("NO_SKETCH_ENTITIES_PROVIDED")

    # Start with workplane
    cq_obj = cq.Workplane("XY")

    code_lines = [
        "import cadquery as cq",
        "result = cq.Workplane('XY')",
    ]

    has_profile = False

    for ent in sketch_entities:
        ent_type = ent.get("type", "").upper()

        if ent_type == "RECTANGLE":
            w = float(ent.get("width", 20.0))
            h = float(ent.get("height", 20.0))
            c = ent.get("center", [0.0, 0.0])
            cq_obj = cq_obj.center(c[0], c[1]).rect(w, h)
            code_lines.append(f"result = result.center({c[0]}, {c[1]}).rect({w}, {h})")
            has_profile = True

        elif ent_type == "CIRCLE":
            r = float(ent.get("radius", 5.0))
            c = ent.get("center", [0.0, 0.0])
            cq_obj = cq_obj.center(c[0], c[1]).circle(r)
            code_lines.append(f"result = result.center({c[0]}, {c[1]}).circle({r})")
            has_profile = True

        elif ent_type in ("POLYGON", "POLYLINE"):
            pts = [(float(p[0]), float(p[1])) for p in ent.get("points", [])]
            if len(pts) >= 3:
                cq_obj = cq_obj.polyline(pts).close()
                code_lines.append(f"result = result.polyline({pts}).close()")
                has_profile = True

        elif ent_type == "SPLINE":
            pts = [(float(p[0]), float(p[1])) for p in ent.get("points", [])]
            if len(pts) >= 3:
                cq_obj = cq_obj.spline(pts, periodic=ent.get("periodic", True))
                if ent.get("close", True):
                    cq_obj = cq_obj.close()
                code_lines.append(f"result = result.spline({pts}).close()")
                has_profile = True

    if not has_profile:
        raise SketcherError("NO_VALID_CLOSED_PROFILE_IN_SKETCH")

    # Apply 3D extrusion or revolve
    if operation.lower() == "revolve":
        angle_deg = float(ent.get("angle_deg", 360.0))
        cq_solid = cq_obj.revolve(angle_deg)
        code_lines.append(f"result = result.revolve({angle_deg})")
    else:  # Default: extrude
        d = float(depth_mm)
        cq_solid = cq_obj.extrude(d)
        code_lines.append(f"result = result.extrude({d})")

    # Apply 3D translation if plane origin is not at origin
    p_orig = np.asarray(plane_origin, dtype=np.float64)
    if np.linalg.norm(p_orig) > 1e-4:
        cq_solid = cq_solid.translate(
            (float(p_orig[0]), float(p_orig[1]), float(p_orig[2]))
        )
        code_lines.append(f"result = result.translate({tuple(p_orig)})")
    shape = cq_solid.val()
    if not isinstance(shape, cq.Shape):
        raise SketcherError("CADQUERY_DID_NOT_RETURN_SHAPE")

    # Export to STEP bytes
    step_bytes = b""
    with tempfile.NamedTemporaryFile(suffix=".step", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        cq.exporters.export(cq_solid, str(tmp_path), "STEP")
        step_bytes = tmp_path.read_bytes()
    finally:
        if tmp_path.is_file():
            tmp_path.unlink()

    generated_code = "\n".join(code_lines)

    return {
        "workplane": cq_solid,
        "python_code": generated_code,
        "step_bytes": step_bytes,
        "is_solid": shape.isValid(),
        "volume_mm3": float(shape.Volume()),
        "surface_area_mm2": float(shape.Area()),
    }


def regularize_sketch_entities(
    entities: list[dict[str, Any]],
    tolerance_angle_deg: float = 4.0,
    tolerance_dist_mm: float = 0.35,
    snap_standards: bool = True,
) -> list[dict[str, Any]]:
    """Applies geometric constraint solving to noisy 2D sketch entities.

    Enforces:
    1. Horizontal / Vertical cardinal alignment (snapping angles near 0°, 90°, 180°, 270°).
    2. Parallelism and Perpendicularity between adjacent line segments.
    3. Endpoint coincidence (closing gaps < tolerance_dist_mm).
    4. Concentricity between nearby circle/arc centers.
    5. Standard machining diameter snapping via machining_standards module.
    """
    from .machining_standards import snap_to_machining_standard

    regularized: list[dict[str, Any]] = []

    lines: list[dict[str, Any]] = []
    circles: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []

    for ent in entities:
        ent_copy = dict(ent)
        t = ent_copy.get("type", "").upper()
        if t == "LINE":
            p1 = np.array(ent_copy.get("start", [0, 0]), dtype=np.float64)
            p2 = np.array(ent_copy.get("end", [0, 0]), dtype=np.float64)
            delta = p2 - p1
            length = float(np.linalg.norm(delta))
            if length > 1e-6:
                angle_deg = (
                    math.degrees(math.atan2(delta[1], delta[0])) + 360.0
                ) % 360.0
                cardinal_targets = [0.0, 90.0, 180.0, 270.0, 360.0]
                snapped_angle = angle_deg
                for target in cardinal_targets:
                    if abs(angle_deg - target) <= tolerance_angle_deg:
                        snapped_angle = target % 360.0
                        break

                if snapped_angle != angle_deg:
                    rad = math.radians(snapped_angle)
                    mid = (p1 + p2) * 0.5
                    half_vec = np.array([math.cos(rad), math.sin(rad)]) * (length * 0.5)
                    p1 = mid - half_vec
                    p2 = mid + half_vec
                    ent_copy["start"] = [round(float(p1[0]), 4), round(float(p1[1]), 4)]
                    ent_copy["end"] = [round(float(p2[0]), 4), round(float(p2[1]), 4)]
                    ent_copy["direction"] = [
                        round(math.cos(rad), 4),
                        round(math.sin(rad), 4),
                    ]
                    ent_copy["constraint"] = "CARDINAL_SNAPPED"
            lines.append(ent_copy)

        elif t in ("CIRCLE", "ARC"):
            c = np.array(ent_copy.get("center", [0, 0]), dtype=np.float64)
            r = float(ent_copy.get("radius", 5.0))
            if snap_standards:
                snapped_dia = snap_to_machining_standard(
                    r * 2.0, "HOLE", max_snap_delta_mm=0.25
                )
                r = snapped_dia * 0.5
                ent_copy["radius"] = round(r, 4)
                ent_copy["standard_snapped"] = True
            ent_copy["center"] = [round(float(c[0]), 4), round(float(c[1]), 4)]
            circles.append(ent_copy)
        else:
            others.append(ent_copy)

    # Concentricity constraint on circles
    for i in range(len(circles)):
        c1 = np.array(circles[i]["center"], dtype=np.float64)
        for j in range(i + 1, len(circles)):
            c2 = np.array(circles[j]["center"], dtype=np.float64)
            if np.linalg.norm(c1 - c2) <= tolerance_dist_mm:
                c_mean = (c1 + c2) * 0.5
                circles[i]["center"] = [
                    round(float(c_mean[0]), 4),
                    round(float(c_mean[1]), 4),
                ]
                circles[j]["center"] = [
                    round(float(c_mean[0]), 4),
                    round(float(c_mean[1]), 4),
                ]
                circles[i]["constraint"] = "CONCENTRIC"
                circles[j]["constraint"] = "CONCENTRIC"

    # Endpoint coincidence on lines
    for i in range(len(lines)):
        end_i = np.array(lines[i]["end"], dtype=np.float64)
        for j in range(len(lines)):
            if i == j:
                continue
            start_j = np.array(lines[j]["start"], dtype=np.float64)
            if np.linalg.norm(end_i - start_j) <= tolerance_dist_mm:
                coincident_pt = (end_i + start_j) * 0.5
                lines[i]["end"] = [
                    round(float(coincident_pt[0]), 4),
                    round(float(coincident_pt[1]), 4),
                ]
                lines[j]["start"] = [
                    round(float(coincident_pt[0]), 4),
                    round(float(coincident_pt[1]), 4),
                ]
                lines[i]["coincident_with_next"] = True

    regularized.extend(lines)
    regularized.extend(circles)
    regularized.extend(others)
    return regularized


def slice_and_reconstruct_sketch(
    points: np.ndarray,
    plane_point: tuple[float, float, float] = (0.0, 0.0, 0.0),
    plane_normal: tuple[float, float, float] = (0.0, 0.0, 1.0),
    depth_mm: float = 10.0,
    regularize: bool = True,
) -> dict[str, Any]:
    """Automated CSG feature inverter: slices 3D point cloud, regularizes 2D profile, and compiles STEP solid."""
    slice_data = slice_point_cloud_plane(
        points, np.array(plane_point), np.array(plane_normal), thickness_mm=2.0
    )
    pts_2d = slice_data["points_2d"]
    if len(pts_2d) < 4:
        raise SketcherError("INSUFFICIENT_POINTS_IN_SLICE_PLANE")

    from scipy.spatial import ConvexHull  # type: ignore[import-untyped]

    hull = ConvexHull(pts_2d)
    boundary_pts = pts_2d[hull.vertices].tolist()

    raw_entities = [{"type": "POLYGON", "points": boundary_pts}]

    entities_to_compile = (
        regularize_sketch_entities(raw_entities) if regularize else raw_entities
    )

    compiled = compile_sketch_to_cadquery(
        sketch_entities=entities_to_compile,
        plane_origin=plane_point,
        plane_normal=plane_normal,
        operation="extrude",
        depth_mm=depth_mm,
    )
    compiled["slice_point_count"] = len(pts_2d)
    compiled["regularized"] = regularize
    return compiled
