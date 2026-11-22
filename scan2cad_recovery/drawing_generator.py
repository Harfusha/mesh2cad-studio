"""Engineering 2D Multi-View Technical Drawing Generator conforming to ISO 128 / ISO 5456.

Generates manufacturing-ready multi-view orthogonal projections (Top, Front, Right, Isometric)
with dimensioning callouts, centerlines, title block, and dual SVG/DXF export.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from scan2cad_recovery.dxf_exporter import DxfWriter, _val


class TechnicalDrawingGenerator:
    """Generates standard engineering 2D drawings from CAD IR or parametric features."""

    def __init__(self, cad_ir_or_params: dict[str, Any], family: str = "GENERAL_ARBITRARY", part_name: str = "Scan2Cad Part") -> None:
        self.data = cad_ir_or_params
        self.family = family
        self.part_name = part_name
        self.bounds = self._extract_bounds()

    def _extract_bounds(self) -> dict[str, float]:
        """Determine 3D bounding envelope and key geometric entities."""
        # Check if parameters dict is passed directly
        params = self.data.get("parameters", self.data)
        features = self.data.get("features", [])

        # Direct parameter parsing
        length = _val(params.get("length") or params.get("dx") or params.get("outer_radius", 0) * 2 or 50.0)
        width = _val(params.get("width") or params.get("dy") or params.get("outer_radius", 0) * 2 or 50.0)
        height = _val(params.get("height") or params.get("dz") or params.get("thickness") or 10.0)

        # Inspect features if CAD IR
        holes: list[dict[str, float]] = []
        if features:
            xs, ys, zs = [], [], []
            for f in features:
                p = f.get("parameters", {})
                op = f.get("operation", "")
                if op in ("EXTRUDED_RECTANGLE", "BOX"):
                    l = _val(p.get("length", p.get("dx", 10.0)))
                    w = _val(p.get("width", p.get("dy", 10.0)))
                    h = _val(p.get("height", p.get("dz", 5.0)))
                    pos = p.get("position", [0, 0, 0])
                    xs.extend([pos[0] - l / 2, pos[0] + l / 2])
                    ys.extend([pos[1] - w / 2, pos[1] + w / 2])
                    zs.extend([pos[2], pos[2] + h])
                elif op == "CYLINDER":
                    r = _val(p.get("radius", 5.0))
                    h = _val(p.get("height", 10.0))
                    pos = p.get("position", [0, 0, 0])
                    xs.extend([pos[0] - r, pos[0] + r])
                    ys.extend([pos[1] - r, pos[1] + r])
                    zs.extend([pos[2], pos[2] + h])
                elif "HOLE" in op:
                    pos = p.get("position", [0, 0, 0])
                    r = _val(p.get("radius", p.get("diameter", 5.0) / 2))
                    holes.append({"x": pos[0], "y": pos[1], "radius": r})

            if xs and ys and zs:
                length = max(xs) - min(xs)
                width = max(ys) - min(ys)
                height = max(zs) - min(zs)

        # If plate holes specified
        px = _val(params.get("pitch_x", 0.0))
        py = _val(params.get("pitch_y", 0.0))
        hd = _val(params.get("hole_diameter", 0.0))
        if px > 0 and py > 0 and hd > 0 and not holes:
            r = hd / 2.0
            holes = [
                {"x": -px / 2, "y": -py / 2, "radius": r},
                {"x": px / 2, "y": -py / 2, "radius": r},
                {"x": -px / 2, "y": py / 2, "radius": r},
                {"x": px / 2, "y": py / 2, "radius": r},
            ]

        # Inner bore (for sleeves/bushings)
        bore_r = _val(params.get("bore_radius", 0.0))
        if bore_r > 0 and not holes:
            holes.append({"x": 0.0, "y": 0.0, "radius": bore_r})

        return {
            "length": max(length, 1.0),
            "width": max(width, 1.0),
            "height": max(height, 1.0),
            "holes": holes,
        }

    def generate_json_drawing(self, part_name: str | None = None) -> dict[str, Any]:
        """Generate structured 2D drawing model with 4 views and annotations."""
        if part_name is not None:
            self.part_name = part_name
        title = self.part_name
        l = self.bounds["length"]
        w = self.bounds["width"]
        h = self.bounds["height"]
        holes = self.bounds["holes"]

        # View 1: TOP VIEW (XY plane, centered around 0,0)
        top_view = {
            "name": "TOP VIEW",
            "plane": "XY",
            "outline": [
                {"x1": -l / 2, "y1": -w / 2, "x2": l / 2, "y2": -w / 2},
                {"x1": l / 2, "y1": -w / 2, "x2": l / 2, "y2": w / 2},
                {"x1": l / 2, "y1": w / 2, "x2": -l / 2, "y2": w / 2},
                {"x1": -l / 2, "y1": w / 2, "x2": -l / 2, "y2": -w / 2},
            ],
            "circles": holes,
            "centerlines": [
                {"x1": -l / 2 - 5, "y1": 0.0, "x2": l / 2 + 5, "y2": 0.0},
                {"x1": 0.0, "y1": -w / 2 - 5, "x2": 0.0, "y2": w / 2 + 5},
            ],
            "dimensions": [
                {"type": "LINEAR_HORIZONTAL", "val": l, "label": f"{l:.2f} mm", "y_offset": w / 2 + 10},
                {"type": "LINEAR_VERTICAL", "val": w, "label": f"{w:.2f} mm", "x_offset": l / 2 + 10},
            ],
        }

        # View 2: FRONT VIEW (XZ plane)
        front_view = {
            "name": "FRONT VIEW",
            "plane": "XZ",
            "outline": [
                {"x1": -l / 2, "y1": 0.0, "x2": l / 2, "y2": 0.0},
                {"x1": l / 2, "y1": 0.0, "x2": l / 2, "y2": h},
                {"x1": l / 2, "y1": h, "x2": -l / 2, "y2": h},
                {"x1": -l / 2, "y1": h, "x2": -l / 2, "y2": 0.0},
            ],
            "hidden_lines": [
                {"x1": hole["x"] - hole["radius"], "y1": 0.0, "x2": hole["x"] - hole["radius"], "y2": h}
                for hole in holes
            ] + [
                {"x1": hole["x"] + hole["radius"], "y1": 0.0, "x2": hole["x"] + hole["radius"], "y2": h}
                for hole in holes
            ],
            "centerlines": [
                {"x1": hole["x"], "y1": -2.0, "x2": hole["x"], "y2": h + 2.0}
                for hole in holes
            ],
            "dimensions": [
                {"type": "LINEAR_VERTICAL", "val": h, "label": f"{h:.2f} mm", "x_offset": l / 2 + 10},
            ],
        }

        # View 3: RIGHT SIDE VIEW (YZ plane)
        side_view = {
            "name": "RIGHT VIEW",
            "plane": "YZ",
            "outline": [
                {"x1": -w / 2, "y1": 0.0, "x2": w / 2, "y2": 0.0},
                {"x1": w / 2, "y1": 0.0, "x2": w / 2, "y2": h},
                {"x1": w / 2, "y1": h, "x2": -w / 2, "y2": h},
                {"x1": -w / 2, "y1": h, "x2": -w / 2, "y2": 0.0},
            ],
            "hidden_lines": [],
            "centerlines": [
                {"x1": 0.0, "y1": -2.0, "x2": 0.0, "y2": h + 2.0},
            ],
            "dimensions": [
                {"type": "LINEAR_HORIZONTAL", "val": w, "label": f"{w:.2f} mm", "y_offset": -8.0},
            ],
        }

        # View 4: ISOMETRIC AXONOMETRIC VIEW
        # Projected isometric coordinates: u = (x - y)*cos(30), v = (x + y)*sin(30) + z
        cos30 = math.cos(math.radians(30))
        sin30 = math.sin(math.radians(30))

        def iso_pt(x: float, y: float, z: float) -> tuple[float, float]:
            return ((x - y) * cos30, (x + y) * sin30 + z)

        # 8 corners of bounding box
        c000 = iso_pt(-l / 2, -w / 2, 0)
        c100 = iso_pt(l / 2, -w / 2, 0)
        c110 = iso_pt(l / 2, w / 2, 0)
        c010 = iso_pt(-l / 2, w / 2, 0)
        c001 = iso_pt(-l / 2, -w / 2, h)
        c101 = iso_pt(l / 2, -w / 2, h)
        c111 = iso_pt(l / 2, w / 2, h)
        c011 = iso_pt(-l / 2, w / 2, h)

        iso_view = {
            "name": "ISOMETRIC VIEW",
            "plane": "ISO_30_30",
            "outline": [
                {"x1": c000[0], "y1": c000[1], "x2": c100[0], "y2": c100[1]},
                {"x1": c100[0], "y1": c100[1], "x2": c110[0], "y2": c110[1]},
                {"x1": c100[0], "y1": c100[1], "x2": c101[0], "y2": c101[1]},
                {"x1": c001[0], "y1": c001[1], "x2": c101[0], "y2": c101[1]},
                {"x1": c101[0], "y1": c101[1], "x2": c111[0], "y2": c111[1]},
                {"x1": c111[0], "y1": c111[1], "x2": c011[0], "y2": c011[1]},
                {"x1": c011[0], "y1": c011[1], "x2": c001[0], "y2": c001[1]},
                {"x1": c000[0], "y1": c000[1], "x2": c001[0], "y2": c001[1]},
                {"x1": c110[0], "y1": c110[1], "x2": c111[0], "y2": c111[1]},
            ],
        }

        return {
            "standard": "ISO 128 / ISO 5456-2",
            "projection": "FIRST_ANGLE",
            "title": title,
            "units": "mm",
            "sheet_size": "A3_LANDSCAPE",
            "dimensions_summary": {
                "length_mm": round(l, 3),
                "width_mm": round(w, 3),
                "height_mm": round(h, 3),
                "holes_count": len(holes),
            },
            "views": [top_view, front_view, side_view, iso_view],
        }

    def render_dxf(self, output_path: Path | None = None, part_name: str | None = None) -> str:
        """Render complete multi-view drawing layout into AutoCAD R12 DXF."""
        dwg = self.generate_json_drawing(part_name)
        writer = DxfWriter()

        # Layout view center offsets on sheet (in mm)
        spacing_x = self.bounds["length"] + 40.0
        spacing_y = max(self.bounds["width"], self.bounds["height"]) + 40.0

        # TOP VIEW at (0, spacing_y)
        for line in dwg["views"][0]["outline"]:
            writer.add_line(line["x1"], line["y1"] + spacing_y, line["x2"], line["y2"] + spacing_y, "OUTLINE")
        for circle in dwg["views"][0].get("circles", []):
            writer.add_circle(circle["x"], circle["y"] + spacing_y, circle["radius"], "HOLES")
        for cl in dwg["views"][0].get("centerlines", []):
            writer.add_line(cl["x1"], cl["y1"] + spacing_y, cl["x2"], cl["y2"] + spacing_y, "CENTERLINES")
        writer.add_text("TOP VIEW", -self.bounds["length"] / 2, spacing_y - self.bounds["width"] / 2 - 8.0, 3.5, "DIMENSIONS")

        # FRONT VIEW at (0, 0)
        for line in dwg["views"][1]["outline"]:
            writer.add_line(line["x1"], line["y1"], line["x2"], line["y2"], "OUTLINE")
        for line in dwg["views"][1].get("hidden_lines", []):
            writer.add_line(line["x1"], line["y1"], line["x2"], line["y2"], "HOLES")
        for cl in dwg["views"][1].get("centerlines", []):
            writer.add_line(cl["x1"], cl["y1"], cl["x2"], cl["y2"], "CENTERLINES")
        writer.add_text("FRONT VIEW", -self.bounds["length"] / 2, -8.0, 3.5, "DIMENSIONS")

        # RIGHT VIEW at (spacing_x, 0)
        for line in dwg["views"][2]["outline"]:
            writer.add_line(line["x1"] + spacing_x, line["y1"], line["x2"] + spacing_x, line["y2"], "OUTLINE")
        for cl in dwg["views"][2].get("centerlines", []):
            writer.add_line(cl["x1"] + spacing_x, cl["y1"], cl["x2"] + spacing_x, cl["y2"], "CENTERLINES")
        writer.add_text("RIGHT VIEW", spacing_x - self.bounds["width"] / 2, -8.0, 3.5, "DIMENSIONS")

        # ISOMETRIC VIEW at (spacing_x, spacing_y)
        for line in dwg["views"][3]["outline"]:
            writer.add_line(line["x1"] + spacing_x, line["y1"] + spacing_y, line["x2"] + spacing_x, line["y2"] + spacing_y, "OUTLINE")
        writer.add_text("ISOMETRIC VIEW", spacing_x - self.bounds["length"] / 4, spacing_y - self.bounds["width"] / 2 - 8.0, 3.5, "DIMENSIONS")

        # Sheet Border and Title Block
        margin = 15.0
        x_min = -self.bounds["length"] / 2 - 25.0
        y_min = -25.0
        x_max = spacing_x + max(self.bounds["length"], self.bounds["width"]) + 25.0
        y_max = spacing_y + self.bounds["width"] / 2 + 25.0
        writer.add_rect(x_min, y_min, x_max, y_max, "OUTLINE")
        writer.add_rect(x_min + margin, y_min + margin, x_max - margin, y_max - margin, "OUTLINE")

        # Title Block in bottom right
        tb_w, tb_h = 130.0, 25.0
        tb_x, tb_y = x_max - margin - tb_w, y_min + margin
        writer.add_rect(tb_x, tb_y, tb_x + tb_w, tb_y + tb_h, "OUTLINE")
        writer.add_text("SCAN2CAD STUDIO - 2D DRAWING", tb_x + 3, tb_y + 18, 3.0, "DIMENSIONS")
        writer.add_text(f"PART: {dwg['title']}", tb_x + 3, tb_y + 11, 2.5, "DIMENSIONS")
        writer.add_text(f"SCALE 1:1  |  TOLERANCE: ISO 2768-m", tb_x + 3, tb_y + 4, 2.0, "DIMENSIONS")

        dxf_content = writer.render()
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(dxf_content, encoding="ascii")
        return dxf_content

    def render_svg(self, output_path: Path | None = None, part_name: str | None = None) -> str:
        """Render high-resolution vector SVG drawing sheet with ISO style."""
        dwg = self.generate_json_drawing(part_name)
        width_px = 1200
        height_px = 800

        # Calculate bounding box in mm to fit viewport
        l = self.bounds["length"]
        w = self.bounds["width"]
        h = self.bounds["height"]

        spacing_x = l + 40.0
        spacing_y = max(w, h) + 40.0

        world_w = spacing_x + max(l, w) + 60.0
        world_h = spacing_y + w / 2 + h + 60.0
        scale = min(width_px / world_w, height_px / world_h) * 0.85

        def to_screen(x: float, y: float) -> tuple[float, float]:
            sx = 100.0 + (x + l / 2 + 20.0) * scale
            sy = height_px - 80.0 - (y + 20.0) * scale
            return (round(sx, 1), round(sy, 1))

        svg_lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_px} {height_px}" width="100%" height="100%">',
            '  <defs>',
            '    <style>',
            '      .border { stroke: #1a202c; stroke-width: 2.0; fill: none; }',
            '      .outline { stroke: #2b6cb0; stroke-width: 1.8; fill: none; stroke-linecap: round; stroke-linejoin: round; }',
            '      .hidden { stroke: #718096; stroke-width: 1.0; stroke-dasharray: 4,4; fill: none; }',
            '      .centerline { stroke: #e53e3e; stroke-width: 0.9; stroke-dasharray: 10,3,2,3; fill: none; }',
            '      .dim-line { stroke: #38a169; stroke-width: 1.0; fill: none; }',
            '      .text-title { font-family: "Segoe UI", sans-serif; font-size: 14px; font-weight: bold; fill: #1a202c; }',
            '      .text-label { font-family: "Segoe UI", sans-serif; font-size: 11px; fill: #4a5568; }',
            '      .text-dim { font-family: "Segoe UI", sans-serif; font-size: 10px; font-weight: bold; fill: #276749; text-anchor: middle; }',
            '    </style>',
            '  </defs>',
            '  <rect width="100%" height="100%" fill="#ffffff" />',
            f'  <rect x="20" y="20" width="{width_px - 40}" height="{height_px - 40}" class="border" />',
            f'  <rect x="30" y="30" width="{width_px - 60}" height="{height_px - 60}" class="border" stroke-width="1.0" />',
        ]

        # Draw Top View
        top_offset_y = spacing_y
        for l_seg in dwg["views"][0]["outline"]:
            p1 = to_screen(l_seg["x1"], l_seg["y1"] + top_offset_y)
            p2 = to_screen(l_seg["x2"], l_seg["y2"] + top_offset_y)
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />')
        for c_ent in dwg["views"][0].get("circles", []):
            cp = to_screen(c_ent["x"], c_ent["y"] + top_offset_y)
            r_px = round(c_ent["radius"] * scale, 1)
            svg_lines.append(f'  <circle cx="{cp[0]}" cy="{cp[1]}" r="{r_px}" class="outline" fill="#ebf8ff" />')
        for cl in dwg["views"][0].get("centerlines", []):
            p1 = to_screen(cl["x1"], cl["y1"] + top_offset_y)
            p2 = to_screen(cl["x2"], cl["y2"] + top_offset_y)
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="centerline" />')
        tp = to_screen(-l / 2, top_offset_y - w / 2 - 8.0)
        svg_lines.append(f'  <text x="{tp[0]}" y="{tp[1]}" class="text-title">TOP VIEW</text>')

        # Draw Front View
        for l_seg in dwg["views"][1]["outline"]:
            p1 = to_screen(l_seg["x1"], l_seg["y1"])
            p2 = to_screen(l_seg["x2"], l_seg["y2"])
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />')
        for l_seg in dwg["views"][1].get("hidden_lines", []):
            p1 = to_screen(l_seg["x1"], l_seg["y1"])
            p2 = to_screen(l_seg["x2"], l_seg["y2"])
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="hidden" />')
        for cl in dwg["views"][1].get("centerlines", []):
            p1 = to_screen(cl["x1"], cl["y1"])
            p2 = to_screen(cl["x2"], cl["y2"])
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="centerline" />')
        fp = to_screen(-l / 2, -8.0)
        svg_lines.append(f'  <text x="{fp[0]}" y="{fp[1]}" class="text-title">FRONT VIEW</text>')

        # Draw Right View
        for l_seg in dwg["views"][2]["outline"]:
            p1 = to_screen(l_seg["x1"] + spacing_x, l_seg["y1"])
            p2 = to_screen(l_seg["x2"] + spacing_x, l_seg["y2"])
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />')
        for cl in dwg["views"][2].get("centerlines", []):
            p1 = to_screen(cl["x1"] + spacing_x, cl["y1"])
            p2 = to_screen(cl["x2"] + spacing_x, cl["y2"])
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="centerline" />')
        rp = to_screen(spacing_x - w / 2, -8.0)
        svg_lines.append(f'  <text x="{rp[0]}" y="{rp[1]}" class="text-title">RIGHT VIEW</text>')

        # Draw Isometric View
        for l_seg in dwg["views"][3]["outline"]:
            p1 = to_screen(l_seg["x1"] + spacing_x, l_seg["y1"] + top_offset_y)
            p2 = to_screen(l_seg["x2"] + spacing_x, l_seg["y2"] + top_offset_y)
            svg_lines.append(f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />')
        ip = to_screen(spacing_x - l / 4, top_offset_y - w / 2 - 8.0)
        svg_lines.append(f'  <text x="{ip[0]}" y="{ip[1]}" class="text-title">ISOMETRIC VIEW</text>')

        # Title block
        tb_x, tb_y = width_px - 320, height_px - 100
        svg_lines.extend([
            f'  <g transform="translate({tb_x}, {tb_y})">',
            '    <rect width="280" height="65" fill="#f7fafc" stroke="#2d3748" stroke-width="1.5" />',
            '    <text x="10" y="20" class="text-title">SCAN2CAD STUDIO</text>',
            f'    <text x="10" y="38" class="text-label">TITLE: {dwg["title"]}</text>',
            f'    <text x="10" y="54" class="text-label">DIMENSIONS: {l:.1f} × {w:.1f} × {h:.1f} mm | ISO 2768-m</text>',
            '  </g>',
            '</svg>',
        ])

        svg_content = "\n".join(svg_lines)
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(svg_content, encoding="utf-8")
        return svg_content
