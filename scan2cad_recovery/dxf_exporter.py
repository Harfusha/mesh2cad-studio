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

    def __init__(self):
        self.entities: list[str] = []

    def add_line(self, x1: float, y1: float, x2: float, y2: float, layer: str = "OUTLINE"):
        self.entities.extend([
            "0", "LINE",
            "8", layer,
            "10", f"{x1:.4f}",
            "20", f"{y1:.4f}",
            "30", "0.0",
            "11", f"{x2:.4f}",
            "21", f"{y2:.4f}",
            "31", "0.0",
        ])

    def add_circle(self, cx: float, cy: float, radius: float, layer: str = "HOLES"):
        self.entities.extend([
            "0", "CIRCLE",
            "8", layer,
            "10", f"{cx:.4f}",
            "20", f"{cy:.4f}",
            "30", "0.0",
            "40", f"{radius:.4f}",
        ])

    def add_text(self, text: str, x: float, y: float, height: float = 2.5, layer: str = "DIMENSIONS"):
        self.entities.extend([
            "0", "TEXT",
            "8", layer,
            "10", f"{x:.4f}",
            "20", f"{y:.4f}",
            "30", "0.0",
            "40", f"{height:.2f}",
            "1", str(text),
        ])

    def add_rect(self, x_min: float, y_min: float, x_max: float, y_max: float, layer: str = "OUTLINE"):
        self.add_line(x_min, y_min, x_max, y_min, layer=layer)
        self.add_line(x_max, y_min, x_max, y_max, layer=layer)
        self.add_line(x_max, y_max, x_min, y_max, layer=layer)
        self.add_line(x_min, y_max, x_min, y_min, layer=layer)

    def render(self) -> str:
        header = [
            "0", "SECTION",
            "2", "HEADER",
            "9", "$ACADVER",
            "1", "AC1009",  # AutoCAD R12 ASCII
            "9", "$INSUNITS",
            "70", "4",      # 4 = Millimeters
            "0", "ENDSEC",
            "0", "SECTION",
            "2", "TABLES",
            "0", "TABLE",
            "2", "LAYER",
            "70", "4",
            # Layer OUTLINE (Color 7 - White)
            "0", "LAYER", "2", "OUTLINE", "70", "0", "62", "7", "6", "CONTINUOUS",
            # Layer HOLES (Color 1 - Red)
            "0", "LAYER", "2", "HOLES", "70", "0", "62", "1", "6", "CONTINUOUS",
            # Layer CENTERLINES (Color 4 - Cyan)
            "0", "LAYER", "2", "CENTERLINES", "70", "0", "62", "4", "6", "CONTINUOUS",
            # Layer DIMENSIONS (Color 3 - Green)
            "0", "LAYER", "2", "DIMENSIONS", "70", "0", "62", "3", "6", "CONTINUOUS",
            "0", "ENDTAB",
            "0", "ENDSEC",
            "0", "SECTION",
            "2", "ENTITIES",
        ]
        footer = [
            "0", "ENDSEC",
            "0", "EOF\n",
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


def export_cad_to_dxf(family: str, parameters: dict[str, Any], output_path: Path) -> Path:
    """Generate 2D DXF vector drawing from reconstructed CAD parameters."""
    writer = DxfWriter()

    if family == "PLATE_FOUR_HOLES":
        l = _val(parameters.get("length"), 80.0)
        w = _val(parameters.get("width"), 40.0)
        px = _val(parameters.get("pitch_x"), 50.0)
        py = _val(parameters.get("pitch_y"), 24.0)
        hd = _val(parameters.get("hole_diameter"), 5.0)
        t = _val(parameters.get("thickness"), 5.0)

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
        writer.add_text(f"PLATE {l:.1f} x {w:.1f} x {t:.1f} mm", -l / 2, -w / 2 - 6.0, height=2.8)
        writer.add_text(f"4x DIA {hd:.1f} mm, PITCH {px:.1f} x {py:.1f}", -l / 2, -w / 2 - 11.0, height=2.2)

    elif family == "COAXIAL_THROUGH_BORE_SLEEVE":
        r_out = _val(parameters.get("outer_radius"), 15.0)
        r_bore = _val(parameters.get("bore_radius"), 6.0)
        h = _val(parameters.get("height"), 20.0)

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
        writer.add_text(f"SLEEVE OD={2*r_out:.1f} ID={2*r_bore:.1f} H={h:.1f} mm", -r_out, -r_out - 6.0, height=2.5)

    elif family == "ANGLE_BRACKET_L":
        arm_x = _val(parameters.get("arm_length_x"), 50.0)
        arm_z = _val(parameters.get("arm_length_z"), 40.0)
        width = _val(parameters.get("width"), 30.0)
        th = _val(parameters.get("thickness"), 5.0)
        hd = _val(parameters.get("hole_diameter"), 4.0)

        # Side L-profile
        writer.add_line(0.0, 0.0, arm_x, 0.0, layer="OUTLINE")
        writer.add_line(arm_x, 0.0, arm_x, th, layer="OUTLINE")
        writer.add_line(arm_x, th, th, th, layer="OUTLINE")
        writer.add_line(th, th, th, arm_z, layer="OUTLINE")
        writer.add_line(th, arm_z, 0.0, arm_z, layer="OUTLINE")
        writer.add_line(0.0, arm_z, 0.0, 0.0, layer="OUTLINE")

        # Annotations
        writer.add_text(f"L-BRACKET {arm_x:.1f}x{arm_z:.1f}x{width:.1f} t={th:.1f}", 0.0, -6.0, height=2.5)

    elif family == "STEPPED_ROTARY_SHAFT":
        steps = parameters.get("steps", [])
        if not steps:
            steps = [{"diameter": 20.0, "length": 30.0}, {"diameter": 15.0, "length": 40.0}]

        # Front longitudinal view
        curr_x = 0.0
        max_d = max(_val(s.get("diameter") if isinstance(s, dict) else s, 10.0) for s in steps) if steps else 20.0
        for s in steps:
            if isinstance(s, dict):
                d = _val(s.get("diameter"), 10.0)
                slen = _val(s.get("length"), 10.0)
            else:
                d = 10.0
                slen = 10.0
            writer.add_rect(curr_x, -d / 2, curr_x + slen, d / 2, layer="OUTLINE")
            curr_x += slen

        # Centerline along axis
        writer.add_line(-5.0, 0.0, curr_x + 5.0, 0.0, layer="CENTERLINES")
        writer.add_text(f"STEPPED SHAFT L_TOTAL={curr_x:.1f} mm", 0.0, -max_d / 2 - 8.0, height=2.5)

    else:
        # Generic bounding box profile
        l = _val(parameters.get("length"), 50.0)
        w = _val(parameters.get("width"), 50.0)
        writer.add_rect(-l / 2, -w / 2, l / 2, w / 2, layer="OUTLINE")
        writer.add_text(f"PART {family}", -l / 2, -w / 2 - 6.0, height=2.5)

    dxf_content = writer.render()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dxf_content, encoding="ascii", newline="\n")
    return output_path
