"""Engineering 2D Multi-View Technical Drawing Generator conforming to ISO 128 / ISO 5456.

Generates manufacturing-ready multi-view orthogonal projections (Top, Front, Right, Isometric)
with dimensioning callouts, centerlines, title block, and dual SVG/DXF export.
"""

from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path
from typing import Any, TypedDict

from scan2cad_recovery.dxf_exporter import DxfWriter, _val
from scan2cad_recovery.dxf_exporter import validate_cad_drawing_parameters
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


class _DrawingHole(TypedDict):
    x: float
    y: float
    radius: float


class _DrawingBounds(TypedDict):
    length: float
    width: float
    height: float
    holes: list[_DrawingHole]
    outline_circles: list[_DrawingHole]


class TechnicalDrawingGenerator:
    """Generate drawings for supported, explicitly parameterized CAD families."""

    def __init__(
        self,
        cad_ir_or_params: dict[str, Any],
        family: str | None = None,
        part_name: str = "Scan2Cad Part",
        metadata: dict[str, str] | None = None,
    ) -> None:
        if family not in {"PLATE_FOUR_HOLES", "COAXIAL_THROUGH_BORE_SLEEVE"}:
            raise ValueError("DRAWING_FAMILY_UNSUPPORTED")
        parameters = cad_ir_or_params.get("parameters", cad_ir_or_params)
        if not isinstance(parameters, dict):
            raise ValueError("CAD_DRAWING_PARAMETERS_UNAVAILABLE")
        validate_cad_drawing_parameters(family, parameters)
        self.data = cad_ir_or_params
        self.family = family
        self.part_name = part_name
        self.metadata = dict(metadata or {})
        self.bounds: _DrawingBounds = self._extract_bounds()

    def _extract_bounds(self) -> _DrawingBounds:
        """Determine 3D bounding envelope and key geometric entities."""
        params = self.data.get("parameters", self.data)
        if self.family == "PLATE_FOUR_HOLES":
            length, width, height = (
                _val(params["length"]),
                _val(params["width"]),
                _val(params["thickness"]),
            )
            radius = _val(params["hole_diameter"]) / 2
            px, py = _val(params["pitch_x"]), _val(params["pitch_y"])
            holes: list[_DrawingHole] = [
                {"x": x, "y": y, "radius": radius}
                for x in (-px / 2, px / 2)
                for y in (-py / 2, py / 2)
            ]
            outline_circles: list[_DrawingHole] = []
        else:
            radius = _val(params["outer_radius"])
            length = width = radius * 2
            height = _val(params["height"])
            holes = [{"x": 0.0, "y": 0.0, "radius": _val(params["bore_radius"])}]
            outline_circles = [{"x": 0.0, "y": 0.0, "radius": radius}]

        return {
            "length": length,
            "width": width,
            "height": height,
            "holes": holes,
            "outline_circles": outline_circles,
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
        title_block = {
            "project_name": self.metadata.get("project_name", "Scan2CAD Studio"),
            "part_name": title,
            "revision": self.metadata.get("revision", "Not specified"),
            "material": self.metadata.get("material", "Not specified"),
            "scale": self.metadata.get("scale", "Auto-fit"),
            "tolerance": self.metadata.get("tolerance", "ISO 2768-m"),
        }

        # View 1: TOP VIEW (XY plane, centered around 0,0)
        top_view: dict[str, Any] = {
            "name": "TOP VIEW",
            "plane": "XY",
            "outline": [] if self.family == "COAXIAL_THROUGH_BORE_SLEEVE" else [
                {"x1": -l / 2, "y1": -w / 2, "x2": l / 2, "y2": -w / 2},
                {"x1": l / 2, "y1": -w / 2, "x2": l / 2, "y2": w / 2},
                {"x1": l / 2, "y1": w / 2, "x2": -l / 2, "y2": w / 2},
                {"x1": -l / 2, "y1": w / 2, "x2": -l / 2, "y2": -w / 2},
            ],
            "circles": holes,
            "outline_circles": self.bounds["outline_circles"],
            "centerlines": [
                {"x1": -l / 2 - 5, "y1": 0.0, "x2": l / 2 + 5, "y2": 0.0},
                {"x1": 0.0, "y1": -w / 2 - 5, "x2": 0.0, "y2": w / 2 + 5},
            ],
            "dimensions": ([
                {
                    "type": "DIAMETER",
                    "value_mm": l,
                    "label": f"Ø{l:.2f} mm",
                    "x": 0.0,
                    "y": 0.0,
                    "label_offset_y_mm": w / 2 + 5.0,
                }
            ] if self.family == "COAXIAL_THROUGH_BORE_SLEEVE" else [
                {
                    "type": "LINEAR_HORIZONTAL",
                    "val": l,
                    "label": f"{l:.2f} mm",
                    "y_offset": w / 2 + 10,
                },
                {
                    "type": "LINEAR_VERTICAL",
                    "val": w,
                    "label": f"{w:.2f} mm",
                    "x_offset": l / 2 + 10,
                },
            ]),
        }
        hole_diameters = sorted({round(2.0 * hole["radius"], 3) for hole in holes})
        for diameter in hole_diameters:
            hole = next(
                item for item in holes if round(2.0 * item["radius"], 3) == diameter
            )
            top_view["dimensions"].append(
                {
                    "type": "DIAMETER",
                    "value_mm": diameter,
                    "label": f"Ø{diameter:.2f} mm",
                    "x": hole["x"],
                    "y": hole["y"],
                    "label_offset_y_mm": 3.0 if hole["y"] >= 0 else -3.0,
                }
            )

        for axis in ("X", "Y"):
            coordinates = sorted(
                {round(hole["x" if axis == "X" else "y"], 3) for hole in holes}
            )
            if len(coordinates) < 2:
                continue
            gaps = [b - a for a, b in zip(coordinates, coordinates[1:])]
            pitch = min(gaps)
            if any(
                not math.isclose(gap, pitch, rel_tol=0.0, abs_tol=0.01) for gap in gaps
            ):
                continue
            first_hole = min(holes, key=lambda hole: hole["x" if axis == "X" else "y"])
            last_hole = max(holes, key=lambda hole: hole["x" if axis == "X" else "y"])
            top_view["dimensions"].append(
                {
                    "type": "PITCH",
                    "axis": axis,
                    "value_mm": pitch,
                    "start": [first_hole["x"], first_hole["y"]],
                    "end": [last_hole["x"], last_hole["y"]],
                    "label": f"PITCH {axis} {pitch:.2f} mm",
                }
            )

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
                {
                    "x1": hole["x"] - hole["radius"],
                    "y1": 0.0,
                    "x2": hole["x"] - hole["radius"],
                    "y2": h,
                }
                for hole in holes
            ]
            + [
                {
                    "x1": hole["x"] + hole["radius"],
                    "y1": 0.0,
                    "x2": hole["x"] + hole["radius"],
                    "y2": h,
                }
                for hole in holes
            ],
            "centerlines": [
                {"x1": hole["x"], "y1": -2.0, "x2": hole["x"], "y2": h + 2.0}
                for hole in holes
            ],
            "dimensions": [
                {
                    "type": "LINEAR_VERTICAL",
                    "val": h,
                    "label": f"{h:.2f} mm",
                    "x_offset": l / 2 + 10,
                },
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
            "hidden_lines": [
                {"x1": -hole["radius"], "y1": 0.0, "x2": -hole["radius"], "y2": h},
                {"x1": hole["radius"], "y1": 0.0, "x2": hole["radius"], "y2": h},
            ] if self.family == "COAXIAL_THROUGH_BORE_SLEEVE" else [],
            "centerlines": [
                {"x1": 0.0, "y1": -2.0, "x2": 0.0, "y2": h + 2.0},
            ],
            "dimensions": [
                {
                    "type": "LINEAR_HORIZONTAL",
                    "val": w,
                    "label": f"{w:.2f} mm",
                    "y_offset": -8.0,
                },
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

        iso_view: dict[str, Any] = {
            "name": "ISOMETRIC VIEW",
            "plane": "ISO_30_30",
            "status": "NOT_GENERATED" if self.family == "COAXIAL_THROUGH_BORE_SLEEVE" else "GENERATED",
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
        if self.family == "COAXIAL_THROUGH_BORE_SLEEVE":
            iso_view["outline"] = []
        supported_families = {
            "PLATE_FOUR_HOLES",
        }
        if len(holes) >= 2:
            hole_pairs = [
                (first, second)
                for index, first in enumerate(holes)
                for second in holes[index + 1 :]
            ]
            first_hole, second_hole = max(
                hole_pairs,
                key=lambda pair: abs(
                    (pair[1]["x"] - pair[0]["x"]) - (pair[1]["y"] - pair[0]["y"])
                ),
            )
            direction_x = second_hole["x"] - first_hole["x"]
            direction_y = second_hole["y"] - first_hole["y"]
            direction_length = math.hypot(direction_x, direction_y)
            origin_x = (first_hole["x"] + second_hole["x"]) / 2
            origin_y = (first_hole["y"] + second_hole["y"]) / 2
            direction_x /= direction_length
            direction_y /= direction_length
        else:
            origin_x = holes[0]["x"] if holes else 0.0
            origin_y = holes[0]["y"] if holes else 0.0
            direction_x = l / math.hypot(l, w)
            direction_y = -w / math.hypot(l, w)
        intersections = []
        if abs(direction_x) > 1e-9:
            for edge_x in (-l / 2, l / 2):
                parameter = (edge_x - origin_x) / direction_x
                edge_y = origin_y + parameter * direction_y
                if -w / 2 - 1e-9 <= edge_y <= w / 2 + 1e-9:
                    intersections.append((parameter, edge_x, edge_y))
        if abs(direction_y) > 1e-9:
            for edge_y in (-w / 2, w / 2):
                parameter = (edge_y - origin_y) / direction_y
                edge_x = origin_x + parameter * direction_x
                if -l / 2 - 1e-9 <= edge_x <= l / 2 + 1e-9:
                    intersections.append((parameter, edge_x, edge_y))
        intersections.sort(key=lambda item: item[0])
        start_x, start_y = intersections[0][1:]
        end_x, end_y = intersections[-1][1:]
        section_start = iso_pt(start_x, start_y, 0.0)
        section_end = iso_pt(end_x, end_y, 0.0)
        section_top_start = iso_pt(start_x, start_y, h)
        section_top_end = iso_pt(end_x, end_y, h)
        section_hatches = []
        for index in range(1, 24):
            t = index / 24.0
            t_end = min(1.0, t + 0.035)
            section_hatches.append(
                {
                    "x1": section_start[0] + (section_end[0] - section_start[0]) * t,
                    "y1": section_start[1] + (section_end[1] - section_start[1]) * t,
                    "x2": section_top_start[0]
                    + (section_top_end[0] - section_top_start[0]) * t_end,
                    "y2": section_top_start[1]
                    + (section_top_end[1] - section_top_start[1]) * t_end,
                }
            )
        section_length = math.hypot(end_x - start_x, end_y - start_y)
        section_cutouts = []
        for hole in holes:
            signed_distance = direction_x * (hole["y"] - origin_y) - direction_y * (
                hole["x"] - origin_x
            )
            distance = abs(signed_distance)
            if distance > hole["radius"]:
                continue
            along = (hole["x"] - start_x) * direction_x + (
                hole["y"] - start_y
            ) * direction_y
            half_width = math.sqrt(max(0.0, hole["radius"] ** 2 - distance**2))
            t0 = max(0.0, (along - half_width) / section_length)
            t1 = min(1.0, (along + half_width) / section_length)
            cutout_points = []
            for t, z in ((t0, 0.0), (t1, 0.0), (t1, h), (t0, h)):
                point_x = start_x + (end_x - start_x) * t
                point_y = start_y + (end_y - start_y) * t
                projected_x, projected_y = iso_pt(point_x, point_y, z)
                cutout_points.append({"x": projected_x, "y": projected_y})
            section_cutouts.append(cutout_points)
        iso_view["section"] = {
            "status": "PARAMETRIC_SECTION"
            if self.family in supported_families
            else "ENVELOPE_ONLY_UNVERIFIED",
            "plane": "DIAGONAL_XY",
            "cut_face": [
                {"x": section_start[0], "y": section_start[1]},
                {"x": section_end[0], "y": section_end[1]},
                {"x": section_top_end[0], "y": section_top_end[1]},
                {"x": section_top_start[0], "y": section_top_start[1]},
            ],
            "hatch_lines": section_hatches,
            "cutouts": section_cutouts,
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
            "title_block": title_block,
            "views": [top_view, front_view, side_view, iso_view],
        }

    def render_dxf(
        self, output_path: Path | None = None, part_name: str | None = None
    ) -> str:
        """Render complete multi-view drawing layout into AutoCAD R12 DXF."""
        dwg = self.generate_json_drawing(part_name)
        writer = DxfWriter()

        # Layout view center offsets on sheet (in mm)
        spacing_x = self.bounds["length"] + 40.0
        spacing_y = max(self.bounds["width"], self.bounds["height"]) + 40.0

        # TOP VIEW at (0, spacing_y)
        for line in dwg["views"][0]["outline"]:
            writer.add_line(
                line["x1"],
                line["y1"] + spacing_y,
                line["x2"],
                line["y2"] + spacing_y,
                "OUTLINE",
            )
        for circle in dwg["views"][0].get("circles", []):
            writer.add_circle(
                circle["x"], circle["y"] + spacing_y, circle["radius"], "HOLES"
            )
        for circle in dwg["views"][0].get("outline_circles", []):
            writer.add_circle(
                circle["x"], circle["y"] + spacing_y, circle["radius"], "OUTLINE"
            )
        for cl in dwg["views"][0].get("centerlines", []):
            writer.add_line(
                cl["x1"],
                cl["y1"] + spacing_y,
                cl["x2"],
                cl["y2"] + spacing_y,
                "CENTERLINES",
            )
        writer.add_text(
            "TOP VIEW",
            -self.bounds["length"] / 2,
            spacing_y - self.bounds["width"] / 2 - 8.0,
            3.5,
            "DIMENSIONS",
        )

        # FRONT VIEW at (0, 0)
        for line in dwg["views"][1]["outline"]:
            writer.add_line(line["x1"], line["y1"], line["x2"], line["y2"], "OUTLINE")
        for line in dwg["views"][1].get("hidden_lines", []):
            writer.add_line(line["x1"], line["y1"], line["x2"], line["y2"], "HOLES")
        for cl in dwg["views"][1].get("centerlines", []):
            writer.add_line(cl["x1"], cl["y1"], cl["x2"], cl["y2"], "CENTERLINES")
        writer.add_text(
            "FRONT VIEW", -self.bounds["length"] / 2, -8.0, 3.5, "DIMENSIONS"
        )

        # RIGHT VIEW at (spacing_x, 0)
        for line in dwg["views"][2]["outline"]:
            writer.add_line(
                line["x1"] + spacing_x,
                line["y1"],
                line["x2"] + spacing_x,
                line["y2"],
                "OUTLINE",
            )
        for cl in dwg["views"][2].get("centerlines", []):
            writer.add_line(
                cl["x1"] + spacing_x,
                cl["y1"],
                cl["x2"] + spacing_x,
                cl["y2"],
                "CENTERLINES",
            )
        writer.add_text(
            "RIGHT VIEW", spacing_x - self.bounds["width"] / 2, -8.0, 3.5, "DIMENSIONS"
        )

        # ISOMETRIC VIEW at (spacing_x, spacing_y)
        for line in dwg["views"][3]["outline"]:
            writer.add_line(
                line["x1"] + spacing_x,
                line["y1"] + spacing_y,
                line["x2"] + spacing_x,
                line["y2"] + spacing_y,
                "OUTLINE",
            )
        writer.add_text(
            "ISOMETRIC VIEW",
            spacing_x - self.bounds["length"] / 4,
            spacing_y - self.bounds["width"] / 2 - 8.0,
            3.5,
            "DIMENSIONS",
        )

        # Sheet Border and Title Block
        margin = 15.0
        x_min = -self.bounds["length"] / 2 - 25.0
        y_min = -25.0
        x_max = spacing_x + max(self.bounds["length"], self.bounds["width"]) + 25.0
        y_max = spacing_y + self.bounds["width"] / 2 + 25.0
        writer.add_rect(x_min, y_min, x_max, y_max, "OUTLINE")
        writer.add_rect(
            x_min + margin, y_min + margin, x_max - margin, y_max - margin, "OUTLINE"
        )

        # Title Block in bottom right
        tb_w, tb_h = 130.0, 25.0
        tb_x, tb_y = x_max - margin - tb_w, y_min + margin
        writer.add_rect(tb_x, tb_y, tb_x + tb_w, tb_y + tb_h, "OUTLINE")
        writer.add_text(
            "SCAN2CAD STUDIO - 2D DRAWING", tb_x + 3, tb_y + 18, 3.0, "DIMENSIONS"
        )
        writer.add_text(f"PART: {dwg['title']}", tb_x + 3, tb_y + 11, 2.5, "DIMENSIONS")
        writer.add_text(
            f"SCALE 1:1  |  TOLERANCE: ISO 2768-m",
            tb_x + 3,
            tb_y + 4,
            2.0,
            "DIMENSIONS",
        )

        dxf_content = writer.render()
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(dxf_content, encoding="ascii")
        return dxf_content

    def render_svg(
        self, output_path: Path | None = None, part_name: str | None = None
    ) -> str:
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
            "  <defs>",
            "    <style>",
            "      .border { stroke: #1a202c; stroke-width: 2.0; fill: none; }",
            "      .outline { stroke: #2b6cb0; stroke-width: 1.8; fill: none; stroke-linecap: round; stroke-linejoin: round; }",
            "      .hidden { stroke: #718096; stroke-width: 1.0; stroke-dasharray: 4,4; fill: none; }",
            "      .centerline { stroke: #e53e3e; stroke-width: 0.9; stroke-dasharray: 10,3,2,3; fill: none; }",
            "      .dim-line { stroke: #38a169; stroke-width: 1.0; fill: none; }",
            '      .text-title { font-family: "Segoe UI", sans-serif; font-size: 14px; font-weight: bold; fill: #1a202c; }',
            '      .text-label { font-family: "Segoe UI", sans-serif; font-size: 11px; fill: #4a5568; }',
            '      .text-dim { font-family: "Segoe UI", sans-serif; font-size: 10px; font-weight: bold; fill: #276749; text-anchor: middle; }',
            "    </style>",
            "  </defs>",
            '  <rect width="100%" height="100%" fill="#ffffff" />',
            f'  <rect x="20" y="20" width="{width_px - 40}" height="{height_px - 40}" class="border" />',
            f'  <rect x="30" y="30" width="{width_px - 60}" height="{height_px - 60}" class="border" stroke-width="1.0" />',
        ]

        # Draw Top View
        top_offset_y = spacing_y
        for l_seg in dwg["views"][0]["outline"]:
            p1 = to_screen(l_seg["x1"], l_seg["y1"] + top_offset_y)
            p2 = to_screen(l_seg["x2"], l_seg["y2"] + top_offset_y)
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />'
            )
        for c_ent in dwg["views"][0].get("circles", []):
            cp = to_screen(c_ent["x"], c_ent["y"] + top_offset_y)
            r_px = round(c_ent["radius"] * scale, 1)
            svg_lines.append(
                f'  <circle cx="{cp[0]}" cy="{cp[1]}" r="{r_px}" class="outline" fill="#ebf8ff" />'
            )
        for c_ent in dwg["views"][0].get("outline_circles", []):
            cp = to_screen(c_ent["x"], c_ent["y"] + top_offset_y)
            r_px = round(c_ent["radius"] * scale, 1)
            svg_lines.append(
                f'  <circle cx="{cp[0]}" cy="{cp[1]}" r="{r_px}" class="outline" />'
            )
        for cl in dwg["views"][0].get("centerlines", []):
            p1 = to_screen(cl["x1"], cl["y1"] + top_offset_y)
            p2 = to_screen(cl["x2"], cl["y2"] + top_offset_y)
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="centerline" />'
            )
        tp = to_screen(-l / 2, top_offset_y - w / 2 - 8.0)
        svg_lines.append(
            f'  <text x="{tp[0]}" y="{tp[1]}" class="text-title">TOP VIEW</text>'
        )

        # Draw Front View
        for l_seg in dwg["views"][1]["outline"]:
            p1 = to_screen(l_seg["x1"], l_seg["y1"])
            p2 = to_screen(l_seg["x2"], l_seg["y2"])
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />'
            )
        for l_seg in dwg["views"][1].get("hidden_lines", []):
            p1 = to_screen(l_seg["x1"], l_seg["y1"])
            p2 = to_screen(l_seg["x2"], l_seg["y2"])
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="hidden" />'
            )
        for cl in dwg["views"][1].get("centerlines", []):
            p1 = to_screen(cl["x1"], cl["y1"])
            p2 = to_screen(cl["x2"], cl["y2"])
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="centerline" />'
            )
        fp = to_screen(-l / 2, -8.0)
        svg_lines.append(
            f'  <text x="{fp[0]}" y="{fp[1]}" class="text-title">FRONT VIEW</text>'
        )

        # Draw Right View
        for l_seg in dwg["views"][2]["outline"]:
            p1 = to_screen(l_seg["x1"] + spacing_x, l_seg["y1"])
            p2 = to_screen(l_seg["x2"] + spacing_x, l_seg["y2"])
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />'
            )
        for cl in dwg["views"][2].get("centerlines", []):
            p1 = to_screen(cl["x1"] + spacing_x, cl["y1"])
            p2 = to_screen(cl["x2"] + spacing_x, cl["y2"])
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="centerline" />'
            )
        rp = to_screen(spacing_x - w / 2, -8.0)
        svg_lines.append(
            f'  <text x="{rp[0]}" y="{rp[1]}" class="text-title">RIGHT VIEW</text>'
        )

        # Draw Isometric View
        for l_seg in dwg["views"][3]["outline"]:
            p1 = to_screen(l_seg["x1"] + spacing_x, l_seg["y1"] + top_offset_y)
            p2 = to_screen(l_seg["x2"] + spacing_x, l_seg["y2"] + top_offset_y)
            svg_lines.append(
                f'  <line x1="{p1[0]}" y1="{p1[1]}" x2="{p2[0]}" y2="{p2[1]}" class="outline" />'
            )
        ip = to_screen(spacing_x - l / 4, top_offset_y - w / 2 - 8.0)
        svg_lines.append(
            f'  <text x="{ip[0]}" y="{ip[1]}" class="text-title">ISOMETRIC VIEW</text>'
        )

        # Title block
        tb_x, tb_y = width_px - 320, height_px - 100
        svg_lines.extend(
            [
                f'  <g transform="translate({tb_x}, {tb_y})">',
                '    <rect width="280" height="65" fill="#f7fafc" stroke="#2d3748" stroke-width="1.5" />',
                '    <text x="10" y="20" class="text-title">SCAN2CAD STUDIO</text>',
                f'    <text x="10" y="38" class="text-label">TITLE: {dwg["title"]}</text>',
                f'    <text x="10" y="54" class="text-label">DIMENSIONS: {l:.3f} × {w:.3f} × {h:.3f} mm | ISO 2768-m</text>',
                "  </g>",
                "</svg>",
            ]
        )

        svg_content = "\n".join(svg_lines)
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(svg_content, encoding="utf-8")
        return svg_content

    def render_pdf(
        self, output_path: Path | None = None, part_name: str | None = None
    ) -> bytes:
        """Render the drawing as a vector A3 landscape PDF."""
        dwg = self.generate_json_drawing(part_name)
        page_width, page_height = landscape(A3)
        buffer = BytesIO()
        pdf = canvas.Canvas(
            buffer, pagesize=(page_width, page_height), pageCompression=0, invariant=1
        )
        pdf.setTitle(str(dwg["title"]))
        pdf.setAuthor(str(dwg["title_block"]["project_name"]))
        pdf.setSubject("ISO 128 / ISO 129-1 technical drawing")
        sheet_width = page_width / mm
        sheet_height = page_height / mm
        length = self.bounds["length"]
        width = self.bounds["width"]
        height = self.bounds["height"]
        iso_width = math.cos(math.radians(30)) * (length + width)
        iso_height = height + math.sin(math.radians(30)) * (length + width)
        fit_scale = min(
            1.0,
            170.0 / max(length, width, 1.0),
            180.0 / max(iso_width, 1.0),
            130.0 / max(iso_height, 1.0),
        )
        scale_label = str(dwg["title_block"]["scale"])
        if scale_label == "Auto-fit":
            denominator = max(1, math.ceil(1.0 / fit_scale))
            scale_factor = 1.0 / denominator
            scale_label = f"1:{denominator}"
            dwg["title_block"]["scale"] = scale_label
        else:
            try:
                numerator_text, denominator_text = scale_label.split(":", 1)
                scale_factor = float(numerator_text) / float(denominator_text)
            except (ValueError, ZeroDivisionError) as exc:
                raise ValueError("DRAWING_SCALE_MUST_BE_POSITIVE_RATIO") from exc
            if not math.isfinite(scale_factor) or scale_factor <= 0:
                raise ValueError("DRAWING_SCALE_MUST_BE_POSITIVE_RATIO")
            if scale_factor > fit_scale:
                raise ValueError("DRAWING_SCALE_DOES_NOT_FIT_A3_SHEET")

        def point(
            x: float, y: float, origin_x: float, origin_y: float
        ) -> tuple[float, float]:
            return (origin_x + x * scale_factor) * mm, (
                origin_y + y * scale_factor
            ) * mm

        def line(x1: float, y1: float, x2: float, y2: float) -> None:
            pdf.line(x1 * mm, y1 * mm, x2 * mm, y2 * mm)

        def arrow(x: float, y: float, direction: float) -> None:
            size = 1.8
            angle = math.radians(direction)
            back_x = x - size * math.cos(angle)
            back_y = y - size * math.sin(angle)
            side_x = size * 0.45 * math.sin(angle)
            side_y = size * 0.45 * math.cos(angle)
            path = pdf.beginPath()
            path.moveTo(x * mm, y * mm)
            path.lineTo((back_x + side_x) * mm, (back_y - side_y) * mm)
            path.lineTo((back_x - side_x) * mm, (back_y + side_y) * mm)
            path.close()
            pdf.drawPath(path, stroke=0, fill=1)

        def text(x: float, y: float, value: str, size: float = 2.8) -> None:
            pdf.setFont("Helvetica", size * mm)
            pdf.drawString(
                x * mm, y * mm, value.encode("cp1252", "replace").decode("cp1252")
            )

        def draw_outline(
            view: dict[str, Any], origin_x: float, origin_y: float
        ) -> None:
            for segment in view.get("outline", []):
                x1, y1 = point(segment["x1"], segment["y1"], origin_x, origin_y)
                x2, y2 = point(segment["x2"], segment["y2"], origin_x, origin_y)
                pdf.line(x1, y1, x2, y2)
            for circle in view.get("outline_circles", []):
                cx, cy = point(circle["x"], circle["y"], origin_x, origin_y)
                pdf.circle(cx, cy, circle["radius"] * scale_factor * mm, stroke=1, fill=0)
            for circle in view.get("circles", []):
                cx, cy = point(circle["x"], circle["y"], origin_x, origin_y)
                pdf.circle(cx, cy, circle["radius"] * scale_factor * mm, stroke=1, fill=0)
            for segment in view.get("hidden_lines", []):
                pdf.saveState()
                pdf.setDash(1.2 * mm, 1.0 * mm)
                x1, y1 = point(segment["x1"], segment["y1"], origin_x, origin_y)
                x2, y2 = point(segment["x2"], segment["y2"], origin_x, origin_y)
                pdf.line(x1, y1, x2, y2)
                pdf.restoreState()
            for centerline in view.get("centerlines", []):
                pdf.saveState()
                pdf.setDash([4 * mm, 1 * mm, 0.8 * mm, 1 * mm], 0)
                x1, y1 = point(centerline["x1"], centerline["y1"], origin_x, origin_y)
                x2, y2 = point(centerline["x2"], centerline["y2"], origin_x, origin_y)
                pdf.line(x1, y1, x2, y2)
                pdf.restoreState()

        def draw_linear_dimension(
            x1: float, y1: float, x2: float, y2: float, label: str, horizontal: bool
        ) -> None:
            pdf.saveState()
            pdf.setLineWidth(0.25 * mm)
            if horizontal:
                line(x1, y1, x1, y2)
                line(x2, y1, x2, y2)
                line(x1, y2, x2, y2)
                arrow(x1, y2, 0)
                arrow(x2, y2, 180)
                text((x1 + x2) / 2 - len(label) * 0.8, y2 + 1.2, label, 2.5)
            else:
                line(x1, y1, x2, y1)
                line(x1, y2, x2, y2)
                line(x2, y1, x2, y2)
                arrow(x2, y1, 90)
                arrow(x2, y2, -90)
                pdf.saveState()
                pdf.translate((x2 - 2.0) * mm, ((y1 + y2) / 2) * mm)
                pdf.rotate(90)
                pdf.setFont("Helvetica", 2.4 * mm)
                pdf.drawCentredString(0, 0, label)
                pdf.restoreState()
            pdf.restoreState()

        # Sheet frame and title.
        pdf.setLineWidth(0.35 * mm)
        pdf.rect(10 * mm, 10 * mm, (sheet_width - 20) * mm, (sheet_height - 20) * mm)
        text(15, sheet_height - 19, "SCAN2CAD STUDIO | TECHNICAL DRAWING", 4.0)

        # First-angle orthographic views and their visible feature lines.
        top_origin = (105.0, 205.0)
        front_origin = (105.0, 72.0)
        right_origin = (300.0, 72.0)
        iso_origin = (300.0, 203.0)
        draw_outline(dwg["views"][0], *top_origin)
        draw_outline(dwg["views"][1], *front_origin)
        draw_outline(dwg["views"][2], *right_origin)
        text(
            top_origin[0] - length * scale_factor / 2,
            top_origin[1] + width * scale_factor / 2 + 14,
            "TOP VIEW",
        )
        text(
            front_origin[0] - length * scale_factor / 2,
            front_origin[1] - 8,
            "FRONT VIEW",
        )
        text(
            right_origin[0] - width * scale_factor / 2,
            right_origin[1] - 8,
            "RIGHT VIEW",
        )

        # Overall dimensions and one representative callout per hole diameter.
        draw_linear_dimension(
            top_origin[0] - length / 2 * scale_factor,
            top_origin[1] + width / 2 * scale_factor,
            top_origin[0] + length / 2 * scale_factor,
            top_origin[1] + width / 2 * scale_factor + 7,
            f"{length:.2f} mm",
            True,
        )
        draw_linear_dimension(
            top_origin[0] - length / 2 * scale_factor,
            top_origin[1] - width / 2 * scale_factor,
            top_origin[0] - length / 2 * scale_factor - 9,
            top_origin[1] + width / 2 * scale_factor,
            f"{width:.2f} mm",
            False,
        )
        draw_linear_dimension(
            front_origin[0] + length * scale_factor / 2,
            front_origin[1],
            front_origin[0] + length * scale_factor / 2 + 9,
            front_origin[1] + height * scale_factor,
            f"{height:.2f} mm",
            False,
        )
        top_dimensions = dwg["views"][0]["dimensions"]
        for dimension in top_dimensions:
            if dimension["type"] == "DIAMETER":
                cx = top_origin[0] + dimension["x"] * scale_factor
                cy = top_origin[1] + dimension["y"] * scale_factor
                label_y = cy + dimension["label_offset_y_mm"]
                label = dimension["label"]
                line(cx, cy, cx + 13, label_y)
                text(cx + 14, label_y, label, 2.5)
            elif dimension["type"] == "PITCH" and dimension["axis"] == "X":
                first = dimension["start"]
                last = dimension["end"]
                x1 = top_origin[0] + first[0] * scale_factor
                x2 = top_origin[0] + last[0] * scale_factor
                y = top_origin[1] - width * scale_factor / 2 - 7
                draw_linear_dimension(x1, y - 2, x2, y, dimension["label"], True)
            elif dimension["type"] == "PITCH" and dimension["axis"] == "Y":
                first = dimension["start"]
                last = dimension["end"]
                x1 = top_origin[0] + first[0] * scale_factor
                x2 = top_origin[0] + length * scale_factor / 2 + 10
                y1 = top_origin[1] + first[1] * scale_factor
                y2 = top_origin[1] + last[1] * scale_factor
                draw_linear_dimension(x1, y1, x2, y2, dimension["label"], False)
        text(15, 19, "DIMENSIONS IN mm | ISO 129-1 | ISO 2768-m", 2.8)

        # Isometric section view: the cut face and hatch are vector paths.
        iso_view = dwg["views"][3]
        iso_points = [
            (segment["x1"], segment["y1"]) for segment in iso_view["outline"]
        ] + [(segment["x2"], segment["y2"]) for segment in iso_view["outline"]]
        iso_center_x = (
            min(p[0] for p in iso_points) + max(p[0] for p in iso_points)
        ) / 2
        iso_center_y = (
            min(p[1] for p in iso_points) + max(p[1] for p in iso_points)
        ) / 2
        iso_offset_x = iso_origin[0] - iso_center_x * scale_factor
        iso_offset_y = iso_origin[1] - iso_center_y * scale_factor
        cut_face = iso_view["section"]["cut_face"]
        cut_path = pdf.beginPath()
        for index, vertex in enumerate(cut_face):
            x, y = point(vertex["x"], vertex["y"], iso_offset_x, iso_offset_y)
            if index == 0:
                cut_path.moveTo(x, y)
            else:
                cut_path.lineTo(x, y)
        cut_path.close()
        pdf.saveState()
        pdf.setFillColorRGB(0.93, 0.93, 0.93)
        pdf.drawPath(cut_path, stroke=1, fill=1)
        pdf.clipPath(cut_path, stroke=0, fill=0)
        pdf.setStrokeColorRGB(0.25, 0.25, 0.25)
        pdf.setLineWidth(0.2 * mm)
        for hatch in iso_view["section"]["hatch_lines"]:
            x1, y1 = point(hatch["x1"], hatch["y1"], iso_offset_x, iso_offset_y)
            x2, y2 = point(hatch["x2"], hatch["y2"], iso_offset_x, iso_offset_y)
            pdf.line(x1, y1, x2, y2)
        pdf.setFillColorRGB(1, 1, 1)
        pdf.setStrokeColorRGB(0.05, 0.05, 0.05)
        for cutout in iso_view["section"].get("cutouts", []):
            cutout_path = pdf.beginPath()
            for index, vertex in enumerate(cutout):
                x, y = point(vertex["x"], vertex["y"], iso_offset_x, iso_offset_y)
                if index == 0:
                    cutout_path.moveTo(x, y)
                else:
                    cutout_path.lineTo(x, y)
            cutout_path.close()
            pdf.drawPath(cutout_path, stroke=1, fill=1)
        pdf.restoreState()
        pdf.setStrokeColorRGB(0.05, 0.05, 0.05)
        draw_outline(iso_view, iso_offset_x, iso_offset_y)
        text(
            iso_origin[0] - iso_width * scale_factor / 2,
            iso_origin[1] + iso_height * scale_factor / 2 + 6,
            "ISOMETRIC SECTION A-A",
        )
        section_status = iso_view["section"]["status"]
        text(
            iso_origin[0] - iso_width * scale_factor / 2,
            39,
            section_status.replace("_", " "),
            2.2,
        )

        # Project title block. Missing user metadata stays visibly unspecified.
        block_x, block_y, block_w, block_h = 220.0, 10.0, 190.0, 28.0
        pdf.setLineWidth(0.3 * mm)
        pdf.rect(block_x * mm, block_y * mm, block_w * mm, block_h * mm)
        block = dwg["title_block"]
        text(block_x + 3, block_y + 21, str(block["project_name"]), 3.2)
        text(block_x + 3, block_y + 14, f"PART: {block['part_name']}", 2.8)
        text(
            block_x + 3,
            block_y + 6,
            f"REV: {block['revision']}  |  MATERIAL: {block['material']}",
            2.5,
        )
        text(block_x + 113, block_y + 14, f"SCALE: {block['scale']}", 2.5)
        text(block_x + 113, block_y + 6, f"TOLERANCE: {block['tolerance']}", 2.3)

        pdf.showPage()
        pdf.save()
        pdf_bytes = buffer.getvalue()
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(pdf_bytes)
        return pdf_bytes
