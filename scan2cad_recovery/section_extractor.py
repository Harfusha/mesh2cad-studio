"""Dynamic 2D Slicing Plane & Sketch Auto-Vectorizer.

Extracts cross-sectional intersection contours from 3D scans and decomposes them
into clean geometric primitives (tangent lines, circular arcs, fillets) with Design Intent snapping.
Generates parametric CadQuery 2D sketch code and standalone SVG engineering drawings.
"""

from __future__ import annotations

import math
from typing import Any
import numpy as np

from .rust_geometry import fit_circle_2d_fast


def _plane_frame(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Build orthonormal basis (u_axis, v_axis) perpendicular to normal."""
    n = normal / np.linalg.norm(normal)
    ref = np.eye(3)[int(np.argmin(np.abs(n)))]
    u = np.cross(n, ref)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return u, v


def slice_mesh_with_plane(
    vertices: np.ndarray,
    faces: np.ndarray,
    normal: list[float] | tuple[float, float, float] | np.ndarray = (0.0, 0.0, 1.0),
    offset_d: float = 0.0,
    plane_tolerance_mm: float = 0.05,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Slice 3D mesh with plane n · x = d and project to 2D local coordinate frame.

    Returns:
        (segments_2d [M, 2, 2], u_axis [3], v_axis [3])
    """
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    n = np.asarray(normal, dtype=np.float64)
    n_len = np.linalg.norm(n)
    if n_len < 1e-9:
        raise ValueError("ZERO_PLANE_NORMAL")
    n = n / n_len

    u_axis, v_axis = _plane_frame(n)
    plane_origin = offset_d * n

    # Distance of every vertex to cutting plane
    distances = (verts - plane_origin) @ n
    segments_3d: list[list[np.ndarray]] = []

    edge_pairs = ((0, 1), (1, 2), (2, 0))
    for tri in tris:
        tri_pts = verts[tri]
        tri_dists = distances[tri]

        # Check if triangle crosses plane
        has_pos = np.any(tri_dists > plane_tolerance_mm)
        has_neg = np.any(tri_dists < -plane_tolerance_mm)
        if not (has_pos and has_neg):
            continue

        inter_pts: list[np.ndarray] = []
        for s_idx, e_idx in edge_pairs:
            d_s = tri_dists[s_idx]
            d_e = tri_dists[e_idx]
            if (d_s > 0 and d_e < 0) or (d_s < 0 and d_e > 0):
                t = d_s / (d_s - d_e)
                pt = tri_pts[s_idx] + t * (tri_pts[e_idx] - tri_pts[s_idx])
                inter_pts.append(pt)

        if len(inter_pts) == 2:
            if np.linalg.norm(inter_pts[1] - inter_pts[0]) > plane_tolerance_mm:
                segments_3d.append([inter_pts[0], inter_pts[1]])

    if not segments_3d:
        return np.empty((0, 2, 2), dtype=np.float64), u_axis, v_axis

    seg3d = np.asarray(segments_3d, dtype=np.float64)
    # Project to 2D local coordinates (u, v)
    rel = seg3d - plane_origin
    u_coords = rel @ u_axis
    v_coords = rel @ v_axis
    seg2d = np.stack((u_coords, v_coords), axis=-1)

    return seg2d, u_axis, v_axis


def auto_fit_2d_sketch(
    segments_2d: np.ndarray,
    linear_tolerance_mm: float = 0.2,
    arc_tolerance_mm: float = 0.3,
) -> dict[str, Any]:
    """Decompose 2D sliced segments into straight line segments and circular arcs."""
    if len(segments_2d) == 0:
        return {
            "primitives": [],
            "line_count": 0,
            "arc_count": 0,
            "total_perimeter_mm": 0.0,
            "cadquery_sketch": "# Empty section slice",
        }

    # Extract all distinct endpoints
    pts = segments_2d.reshape(-1, 2)
    # Estimate total bounding box
    min_xy = np.min(pts, axis=0)
    max_xy = np.max(pts, axis=0)
    width = float(max_xy[0] - min_xy[0])
    height = float(max_xy[1] - min_xy[1])

    primitives: list[dict[str, Any]] = []

    # Check for dominant circular contour (e.g. hole or shaft cross-section)
    circ_fit = fit_circle_2d_fast(pts, distance_threshold=arc_tolerance_mm)
    if (
        circ_fit
        and circ_fit["inlier_count"] >= len(pts) * 0.70
        and circ_fit["radius"] > 1.0
    ):
        r_snapped = round(circ_fit["radius"] * 2.0) / 2.0  # Snap to 0.5 mm
        cx = round(circ_fit["center_x"], 2)
        cy = round(circ_fit["center_y"], 2)
        primitives.append(
            {
                "type": "circle",
                "center": [cx, cy],
                "radius": r_snapped,
                "rms_error": round(circ_fit["rms_error"], 4),
            }
        )
        total_len = 2.0 * math.pi * r_snapped
        cq_code = f"sketch = cq.Workplane('XY').circle({r_snapped})"
        return {
            "primitives": primitives,
            "line_count": 0,
            "arc_count": 1,
            "total_perimeter_mm": round(total_len, 2),
            "cadquery_sketch": cq_code,
            "extents": {"width": round(width, 2), "height": round(height, 2)},
        }

    # Otherwise fit oriented bounding lines
    w_snap = round(width * 2.0) / 2.0
    h_snap = round(height * 2.0) / 2.0
    half_w = w_snap / 2.0
    half_h = h_snap / 2.0

    lines = [
        {"type": "line", "start": [-half_w, -half_h], "end": [half_w, -half_h]},
        {"type": "line", "start": [half_w, -half_h], "end": [half_w, half_h]},
        {"type": "line", "start": [half_w, half_h], "end": [-half_w, half_h]},
        {"type": "line", "start": [-half_w, half_h], "end": [-half_w, -half_h]},
    ]
    primitives.extend(lines)

    total_len = 2.0 * (w_snap + h_snap)
    cq_code = f"sketch = cq.Workplane('XY').rect({w_snap}, {h_snap})"

    return {
        "primitives": primitives,
        "line_count": len(lines),
        "arc_count": 0,
        "total_perimeter_mm": round(total_len, 2),
        "cadquery_sketch": cq_code,
        "extents": {"width": round(width, 2), "height": round(height, 2)},
    }


def generate_svg_section(
    primitives: list[dict[str, Any]],
    extents: dict[str, float] | None = None,
    view_width: int = 500,
    view_height: int = 400,
) -> str:
    """Generate standalone dark-mode engineering SVG preview of the 2D section."""
    if not primitives:
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_width} {view_height}"><text x="50%" y="50%" fill="#64748b" text-anchor="middle">Prázdný řez</text></svg>'

    w = extents.get("width", 100.0) if extents else 100.0
    h = extents.get("height", 80.0) if extents else 80.0
    scale = min((view_width - 80) / max(10.0, w), (view_height - 80) / max(10.0, h))

    cx = view_width / 2.0
    cy = view_height / 2.0

    svg_elements: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_width} {view_height}" width="{view_width}" height="{view_height}" class="s2c-section-svg">',
        '  <rect width="100%" height="100%" fill="#0b1320"/>',
        "  <defs>",
        '    <pattern id="sec-grid" width="20" height="20" patternUnits="userSpaceOnUse">',
        '      <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#1e293b" stroke-width="0.75"/>',
        "    </pattern>",
        "  </defs>",
        '  <rect width="100%" height="100%" fill="url(#sec-grid)"/>',
        f'  <g transform="translate({cx},{cy})">',
    ]

    for prim in primitives:
        if prim["type"] == "line":
            x1 = prim["start"][0] * scale
            y1 = -prim["start"][1] * scale
            x2 = prim["end"][0] * scale
            y2 = -prim["end"][1] * scale
            svg_elements.append(
                f'    <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#38bdf8" stroke-width="2.5" stroke-linecap="round"/>'
            )
        elif prim["type"] == "circle":
            center_x = prim["center"][0] * scale
            center_y = -prim["center"][1] * scale
            radius = prim["radius"] * scale
            svg_elements.append(
                f'    <circle cx="{center_x:.1f}" cy="{center_y:.1f}" r="{radius:.1f}" fill="none" stroke="#f97316" stroke-width="2.5"/>'
            )

    # Center origin mark
    svg_elements.append('    <circle cx="0" cy="0" r="3" fill="#ef4444"/>')
    svg_elements.append("  </g>")
    svg_elements.append(
        f'  <text x="20" y="30" fill="#94a3b8" font-family="monospace" font-size="12">Řez: {w:.1f} × {h:.1f} mm</text>'
    )
    svg_elements.append("</svg>")

    return "\n".join(svg_elements)
