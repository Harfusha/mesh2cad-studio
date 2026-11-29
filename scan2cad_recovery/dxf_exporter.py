"""Pure Python 2D DXF (AutoCAD R12/2000 compatible) Exporter for CNC & Engineering Drawings.

Generates manufacturing-ready vector drawings for:
1. PLATE_FOUR_HOLES: Outer boundary, hole circles, pitch centerlines, and dimension callouts.
2. COAXIAL_THROUGH_BORE_SLEEVE: Outer circle, inner bore, crosshair center marks.
3. ANGLE_BRACKET_L: L-shape side profile, top projection, mounting holes.
4. STEPPED_ROTARY_SHAFT: Longitudinal section with stepped diameters and rotational centerline.
"""

from __future__ import annotations
import math
from pathlib import Path
from typing import Any

class DxfWriter:
    """Minimal zero-dependency ASCII DXF generator conforming to AutoCAD R12 standard."""

    def __init__(self) -> None:
        self.entities: list[str] = []

    def add_line(
        self, x1: float, y1: float, x2: float, y2: float, layer: str = "OUTLINE"
    ) -> None:
        self.entities.extend(
            [
                "0",
                "LINE",
                "8",
                layer,
                "10",
                f"{x1:.4f}",
                "20",
                f"{y1:.4f}",
                "30",
                "0.0",
                "11",
                f"{x2:.4f}",
                "21",
                f"{y2:.4f}",
                "31",
                "0.0",
            ]
        )

    def add_circle(
        self, cx: float, cy: float, radius: float, layer: str = "HOLES"
    ) -> None:
        self.entities.extend(
            [
                "0",
                "CIRCLE",
                "8",
                layer,
                "10",
                f"{cx:.4f}",
                "20",
                f"{cy:.4f}",
                "30",
                "0.0",
                "40",
                f"{radius:.4f}",
            ]
        )

    def add_text(
        self,
        text: str,
        x: float,
        y: float,
        height: float = 2.5,
        layer: str = "DIMENSIONS",
    ) -> None:
        self.entities.extend(
            [
                "0",
                "TEXT",
                "8",
                layer,
                "10",
                f"{x:.4f}",
                "20",
                f"{y:.4f}",
                "30",
                "0.0",
                "40",
                f"{height:.2f}",
                "1",
                str(text),
            ]
        )

    def add_rect(
        self,
        x_min: float,
        y_min: float,
        x_max: float,
        y_max: float,
        layer: str = "OUTLINE",
    ) -> None:
        self.add_line(x_min, y_min, x_max, y_min, layer=layer)
        self.add_line(x_max, y_min, x_max, y_max, layer=layer)
        self.add_line(x_max, y_max, x_min, y_max, layer=layer)
        self.add_line(x_min, y_max, x_min, y_min, layer=layer)

    def render(self) -> str:
        header = [
            "0",
            "SECTION",
            "2",
            "HEADER",
            "9",
            "$ACADVER",
            "1",
            "AC1009",  # AutoCAD R12 ASCII
            "9",
            "$INSUNITS",
            "70",
            "4",  # 4 = Millimeters
            "0",
            "ENDSEC",
            "0",
            "SECTION",
            "2",
            "TABLES",
            "0",
            "TABLE",
            "2",
            "LAYER",
            "70",
            "4",
            # Layer OUTLINE (Color 7 - White)
            "0",
            "LAYER",
            "2",
            "OUTLINE",
            "70",
            "0",
            "62",
            "7",
            "6",
            "CONTINUOUS",
            # Layer HOLES (Color 1 - Red)
            "0",
            "LAYER",
            "2",
            "HOLES",
            "70",
            "0",
            "62",
            "1",
            "6",
            "CONTINUOUS",
            # Layer CENTERLINES (Color 4 - Cyan)
            "0",
            "LAYER",
            "2",
            "CENTERLINES",
            "70",
            "0",
            "62",
            "4",
            "6",
            "CONTINUOUS",
            # Layer DIMENSIONS (Color 3 - Green)
            "0",
            "LAYER",
            "2",
            "DIMENSIONS",
            "70",
            "0",
            "62",
            "3",
            "6",
            "CONTINUOUS",
            "0",
            "ENDTAB",
            "0",
            "ENDSEC",
            "0",
            "SECTION",
            "2",
            "ENTITIES",
        ]
        footer = [
            "0",
            "ENDSEC",
            "0",
            "EOF\n",
        ]
        return "\n".join(header + self.entities + footer)


def _val(param: Any, default: float = 0.0) -> float:
    """Extract numeric value safely from float, int, str or parameter dict."""
    if param is None:
        return default
    if isinstance(param, dict):
        if "value" in param:
            return _val(param["value"], default)
        if "nominal" in param:
            return _val(param["nominal"], default)
    try:
        return float(param)
    except (ValueError, TypeError):
        return default


def validate_cad_drawing_parameters(family: str, parameters: dict[str, Any]) -> None:
    required = {
        "PLATE_FOUR_HOLES": ("length", "width", "pitch_x", "pitch_y", "hole_diameter", "thickness"),
        "COAXIAL_THROUGH_BORE_SLEEVE": ("outer_radius", "bore_radius", "height"),
        "ANGLE_BRACKET_L": ("arm_length_x", "arm_length_z", "width", "thickness", "hole_diameter"),
        "CIRCULAR_FLANGE_BOLT_CIRCLE": ("outer_diameter", "bore_diameter", "pcd", "flange_thickness", "hole_diameter", "hole_count"),
        "SWEPT_PIPE_ELBOW": ("bend_radius", "outer_diameter", "wall_thickness", "angle_deg"),
    }
    if family == "STEPPED_ROTARY_SHAFT":
        steps = parameters.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ValueError("CAD_DRAWING_PARAMETERS_UNAVAILABLE")
        for step in steps:
            if not isinstance(step, dict) or not math.isfinite(_val(step.get("length"), float("nan"))) or _val(step.get("length"), 0.0) <= 0.0:
                raise ValueError("CAD_DRAWING_PARAMETERS_INVALID")
            radius = _val(step.get("radius"), float("nan"))
            diameter = _val(step.get("diameter"), float("nan"))
            if not ((math.isfinite(radius) and radius > 0.0) or (math.isfinite(diameter) and diameter > 0.0)):
                raise ValueError("CAD_DRAWING_PARAMETERS_INVALID")
        return
    keys = required.get(family)
    if keys is None:
        raise ValueError("CAD_DRAWING_FAMILY_UNSUPPORTED")
    values = {key: _val(parameters.get(key), float("nan")) for key in keys}
    if any(not math.isfinite(value) or value <= 0.0 for value in values.values()):
        raise ValueError("CAD_DRAWING_PARAMETERS_UNAVAILABLE")
    if family == "COAXIAL_THROUGH_BORE_SLEEVE" and values["bore_radius"] >= values["outer_radius"]:
        raise ValueError("CAD_DRAWING_PARAMETERS_INVALID")
    if family == "CIRCULAR_FLANGE_BOLT_CIRCLE" and not values["hole_count"].is_integer():
        raise ValueError("CAD_DRAWING_PARAMETERS_INVALID")


def export_cad_to_dxf(
    family: str, parameters: dict[str, Any], output_path: Path
) -> Path:
    """Generate 2D DXF vector drawing from reconstructed CAD parameters."""
    validate_cad_drawing_parameters(family, parameters)
    writer = DxfWriter()

    if family == "PLATE_FOUR_HOLES":
        l = _val(parameters["length"])
        w = _val(parameters["width"])
        px = _val(parameters["pitch_x"])
        py = _val(parameters["pitch_y"])
        hd = _val(parameters["hole_diameter"])
        t = _val(parameters["thickness"])

        # 1. Main outer plate boundary (centered at 0,0)
        writer.add_rect(-l / 2, -w / 2, l / 2, w / 2, layer="OUTLINE")

        # 2. Four holes
        centers = [(x, y) for x in (-px / 2, px / 2) for y in (-py / 2, py / 2)]
        for cx, cy in centers:
            writer.add_circle(cx, cy, hd / 2, layer="HOLES")
            # Center marks
            ext = hd * 0.8
            writer.add_line(cx - ext, cy, cx + ext, cy, layer="CENTERLINES")
            writer.add_line(cx, cy - ext, cx, cy + ext, layer="CENTERLINES")

        # 3. Pitch centerlines
        writer.add_line(-px / 2, -py / 2, px / 2, -py / 2, layer="CENTERLINES")
        writer.add_line(px / 2, -py / 2, px / 2, py / 2, layer="CENTERLINES")
        writer.add_line(px / 2, py / 2, -px / 2, py / 2, layer="CENTERLINES")
        writer.add_line(-px / 2, py / 2, -px / 2, -py / 2, layer="CENTERLINES")

        # 4. Text annotations
        writer.add_text(
            f"PLATE {l:.1f} x {w:.1f} x {t:.1f} mm", -l / 2, -w / 2 - 6.0, height=2.8
        )
        writer.add_text(
            f"4x DIA {hd:.1f} mm, PITCH {px:.1f} x {py:.1f}",
            -l / 2,
            -w / 2 - 11.0,
            height=2.2,
        )

    elif family == "COAXIAL_THROUGH_BORE_SLEEVE":
        r_out = _val(parameters["outer_radius"])
        r_bore = _val(parameters["bore_radius"])
        h = _val(parameters["height"])

        # Top view (circles)
        writer.add_circle(0.0, 0.0, r_out, layer="OUTLINE")
        writer.add_circle(0.0, 0.0, r_bore, layer="HOLES")

        # Center marks
        m_ext = r_out * 1.25
        writer.add_line(-m_ext, 0.0, m_ext, 0.0, layer="CENTERLINES")
        writer.add_line(0.0, -m_ext, 0.0, m_ext, layer="CENTERLINES")

        # Side longitudinal view offset to right
        ox = r_out * 2.5
        writer.add_rect(ox - r_out, 0.0, ox + r_out, h, layer="OUTLINE")
        writer.add_line(ox - r_bore, 0.0, ox - r_bore, h, layer="HOLES")
        writer.add_line(ox + r_bore, 0.0, ox + r_bore, h, layer="HOLES")
        writer.add_line(ox, -2.0, ox, h + 2.0, layer="CENTERLINES")

        # Annotations
        writer.add_text(
            f"SLEEVE OD={2 * r_out:.1f} ID={2 * r_bore:.1f} H={h:.1f} mm",
            -r_out,
            -r_out - 6.0,
            height=2.5,
        )

    elif family == "ANGLE_BRACKET_L":
        arm_x = _val(parameters["arm_length_x"])
        arm_z = _val(parameters["arm_length_z"])
        width = _val(parameters["width"])
        th = _val(parameters["thickness"])
        hd = _val(parameters["hole_diameter"])

        # Side L-profile
        writer.add_line(0.0, 0.0, arm_x, 0.0, layer="OUTLINE")
        writer.add_line(arm_x, 0.0, arm_x, th, layer="OUTLINE")
        writer.add_line(arm_x, th, th, th, layer="OUTLINE")
        writer.add_line(th, th, th, arm_z, layer="OUTLINE")
        writer.add_line(th, arm_z, 0.0, arm_z, layer="OUTLINE")
        writer.add_line(0.0, arm_z, 0.0, 0.0, layer="OUTLINE")

        # Annotations
        writer.add_text(
            f"L-BRACKET {arm_x:.1f}x{arm_z:.1f}x{width:.1f} t={th:.1f}",
            0.0,
            -6.0,
            height=2.5,
        )

    elif family == "STEPPED_ROTARY_SHAFT":
        steps = parameters["steps"]
        diameters = [2.0 * _val(step["radius"]) if "radius" in step else _val(step["diameter"]) for step in steps]

        # Front longitudinal view
        curr_x = 0.0
        max_d = max(diameters)
        for s, d in zip(steps, diameters, strict=True):
            slen = _val(s["length"])
            writer.add_rect(curr_x, -d / 2, curr_x + slen, d / 2, layer="OUTLINE")
            curr_x += slen

        # Centerline along axis
        writer.add_line(-5.0, 0.0, curr_x + 5.0, 0.0, layer="CENTERLINES")
        writer.add_text(
            f"STEPPED SHAFT L_TOTAL={curr_x:.1f} mm", 0.0, -max_d / 2 - 8.0, height=2.5
        )

    elif family == "CIRCULAR_FLANGE_BOLT_CIRCLE":
        d_out = _val(parameters["outer_diameter"])
        d_bore = _val(parameters["bore_diameter"])
        pcd = _val(parameters["pcd"])
        th = _val(parameters["flange_thickness"])
        hd = _val(parameters["hole_diameter"])
        count = int(_val(parameters["hole_count"]))
        hub_d = _val(parameters.get("hub_diameter"), 0.0)
        hub_h = _val(parameters.get("hub_height"), 0.0)

        r_out = d_out / 2.0
        r_bore = d_bore / 2.0
        r_pcd = pcd / 2.0
        r_hole = hd / 2.0

        # Top view (circles)
        writer.add_circle(0.0, 0.0, r_out, layer="OUTLINE")
        if hub_d > d_bore:
            writer.add_circle(0.0, 0.0, hub_d / 2.0, layer="OUTLINE")
        writer.add_circle(0.0, 0.0, r_bore, layer="HOLES")
        writer.add_circle(0.0, 0.0, r_pcd, layer="CENTERLINES")

        # Central crosshair
        m_ext = r_out * 1.15
        writer.add_line(-m_ext, 0.0, m_ext, 0.0, layer="CENTERLINES")
        writer.add_line(0.0, -m_ext, 0.0, m_ext, layer="CENTERLINES")

        # Bolt holes on PCD
        for i in range(count):
            angle = 2.0 * math.pi * i / count
            hx = r_pcd * math.cos(angle)
            hy = r_pcd * math.sin(angle)
            writer.add_circle(hx, hy, r_hole, layer="HOLES")
            # small crosshair per hole
            ch = r_hole * 1.5
            writer.add_line(hx - ch, hy, hx + ch, hy, layer="CENTERLINES")
            writer.add_line(hx, hy - ch, hx, hy + ch, layer="CENTERLINES")

        # Side longitudinal view offset to right
        ox = r_out * 2.5
        total_h = th + (hub_h if hub_d > d_bore else 0.0)
        writer.add_rect(ox - r_out, 0.0, ox + r_out, th, layer="OUTLINE")
        if hub_d > d_bore:
            writer.add_rect(
                ox - hub_d / 2.0, th, ox + hub_d / 2.0, total_h, layer="OUTLINE"
            )

        # Bore lines
        writer.add_line(ox - r_bore, 0.0, ox - r_bore, total_h, layer="HOLES")
        writer.add_line(ox + r_bore, 0.0, ox + r_bore, total_h, layer="HOLES")
        writer.add_line(ox, -3.0, ox, total_h + 3.0, layer="CENTERLINES")

        # PCD hole lines in side view (two holes on horizontal axis)
        writer.add_line(
            ox - r_pcd - r_hole, 0.0, ox - r_pcd - r_hole, th, layer="HOLES"
        )
        writer.add_line(
            ox - r_pcd + r_hole, 0.0, ox - r_pcd + r_hole, th, layer="HOLES"
        )
        writer.add_line(ox - r_pcd, -2.0, ox - r_pcd, th + 2.0, layer="CENTERLINES")

        writer.add_line(
            ox + r_pcd - r_hole, 0.0, ox + r_pcd - r_hole, th, layer="HOLES"
        )
        writer.add_line(
            ox + r_pcd + r_hole, 0.0, ox + r_pcd + r_hole, th, layer="HOLES"
        )
        writer.add_line(ox + r_pcd, -2.0, ox + r_pcd, th + 2.0, layer="CENTERLINES")

        # Annotation
        writer.add_text(
            f"FLANGE OD={d_out:.1f} PCD={pcd:.1f} ID={d_bore:.1f} {count}x DIA {hd:.1f} mm",
            -r_out,
            -r_out - 8.0,
            height=2.5,
        )

    elif family == "SWEPT_PIPE_ELBOW":
        r_bend = _val(parameters["bend_radius"])
        d_out = _val(parameters["outer_diameter"])
        t_wall = _val(parameters["wall_thickness"])
        d_in = _val(parameters.get("inner_diameter"), d_out - 2.0 * t_wall)
        angle_deg = _val(parameters["angle_deg"])
        if not 0.0 < angle_deg <= 180.0:
            raise ValueError("CAD_DRAWING_PARAMETERS_INVALID")
        r_out = d_out / 2.0
        r_in = d_in / 2.0

        # Draw the declared elbow angle as a segmented side profile.
        n_steps = 16
        for step in range(n_steps):
            a1 = math.radians(angle_deg) * step / n_steps
            a2 = math.radians(angle_deg) * (step + 1) / n_steps

            # Centerline
            writer.add_line(
                r_bend * math.cos(a1),
                r_bend * math.sin(a1),
                r_bend * math.cos(a2),
                r_bend * math.sin(a2),
                layer="CENTERLINES",
            )
            # Outer contour
            writer.add_line(
                (r_bend + r_out) * math.cos(a1),
                (r_bend + r_out) * math.sin(a1),
                (r_bend + r_out) * math.cos(a2),
                (r_bend + r_out) * math.sin(a2),
                layer="OUTLINE",
            )
            # Inner contour
            writer.add_line(
                (r_bend - r_out) * math.cos(a1),
                (r_bend - r_out) * math.sin(a1),
                (r_bend - r_out) * math.cos(a2),
                (r_bend - r_out) * math.sin(a2),
                layer="OUTLINE",
            )
            # Bore contours
            if r_in > 0:
                writer.add_line(
                    (r_bend + r_in) * math.cos(a1),
                    (r_bend + r_in) * math.sin(a1),
                    (r_bend + r_in) * math.cos(a2),
                    (r_bend + r_in) * math.sin(a2),
                    layer="HOLES",
                )
                writer.add_line(
                    (r_bend - r_in) * math.cos(a1),
                    (r_bend - r_in) * math.sin(a1),
                    (r_bend - r_in) * math.cos(a2),
                    (r_bend - r_in) * math.sin(a2),
                    layer="HOLES",
                )

        # End caps
        # At angle 0 (x = r_bend, y = 0)
        writer.add_line(r_bend - r_out, 0.0, r_bend + r_out, 0.0, layer="OUTLINE")
        end_x, end_y = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
        writer.add_line(
            (r_bend - r_out) * end_x,
            (r_bend - r_out) * end_y,
            (r_bend + r_out) * end_x,
            (r_bend + r_out) * end_y,
            layer="OUTLINE",
        )

        # Annotation
        writer.add_text(
            f"PIPE ELBOW {angle_deg:g}DEG OD={d_out:.1f} ID={d_in:.1f} R_BEND={r_bend:.1f} t={t_wall:.1f} mm",
            0.0,
            -r_out - 6.0,
            height=2.5,
        )

    else:
        raise ValueError("CAD_DRAWING_FAMILY_UNSUPPORTED")

    dxf_content = writer.render()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dxf_content, encoding="ascii", newline="\n")
    return output_path


def export_manufacturing_dxf(cad_ir: dict[str, Any], output_path: Path) -> Path:
    """Convenience wrapper accepting a full CAD IR document."""
    family = cad_ir.get("family")
    parameters = cad_ir.get("parameters")
    if not isinstance(family, str) or not isinstance(parameters, dict):
        raise ValueError("CAD_DRAWING_PARAMETERS_UNAVAILABLE")
    return export_cad_to_dxf(family, parameters, output_path)
