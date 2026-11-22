"""Tests for 2D Multi-View Technical Drawing Generator conforming to ISO 128."""
from __future__ import annotations

from pathlib import Path
import pytest
from scan2cad_recovery.drawing_generator import TechnicalDrawingGenerator

pytestmark = pytest.mark.unit


def test_drawing_generator_from_plate_parameters(tmp_path: Path):
    params = {
        "length": 120.0,
        "width": 80.0,
        "thickness": 12.0,
        "pitch_x": 90.0,
        "pitch_y": 50.0,
        "hole_diameter": 8.0,
    }
    gen = TechnicalDrawingGenerator(params, family="PLATE_FOUR_HOLES")
    dwg = gen.generate_json_drawing("Mounting Baseplate")

    assert dwg["standard"] == "ISO 128 / ISO 5456-2"
    assert dwg["projection"] == "FIRST_ANGLE"
    assert dwg["dimensions_summary"]["length_mm"] == 120.0
    assert dwg["dimensions_summary"]["width_mm"] == 80.0
    assert dwg["dimensions_summary"]["height_mm"] == 12.0
    assert dwg["dimensions_summary"]["holes_count"] == 4
    assert len(dwg["views"]) == 4

    view_names = [v["name"] for v in dwg["views"]]
    assert view_names == ["TOP VIEW", "FRONT VIEW", "RIGHT VIEW", "ISOMETRIC VIEW"]

    # DXF output validation
    dxf_path = tmp_path / "baseplate.dxf"
    dxf_text = gen.render_dxf(dxf_path)
    assert dxf_path.is_file()
    assert "AC1009" in dxf_text
    assert "TOP VIEW" in dxf_text
    assert "FRONT VIEW" in dxf_text
    assert "ISOMETRIC VIEW" in dxf_text
    assert "CIRCLE" in dxf_text

    # SVG output validation
    svg_path = tmp_path / "baseplate.svg"
    svg_text = gen.render_svg(svg_path)
    assert svg_path.is_file()
    assert "<svg" in svg_text and "</svg>" in svg_text
    assert "SCAN2CAD STUDIO" in svg_text
    assert "Mounting Baseplate" in svg_text


def test_drawing_generator_from_cad_ir(tmp_path: Path):
    cad_ir = {
        "version": "1.0",
        "units": "mm",
        "features": [
            {
                "id": "base_block",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 100.0, "width": 60.0, "height": 25.0, "position": [0, 0, 0]},
            },
            {
                "id": "bore_hole",
                "operation": "HOLE",
                "parameters": {"diameter": 15.0, "position": [0, 0, 0]},
            },
        ],
    }
    gen = TechnicalDrawingGenerator(cad_ir)
    dwg = gen.generate_json_drawing("Block With Hole")

    assert dwg["dimensions_summary"]["length_mm"] == 100.0
    assert dwg["dimensions_summary"]["width_mm"] == 60.0
    assert dwg["dimensions_summary"]["height_mm"] == 25.0
    assert dwg["dimensions_summary"]["holes_count"] == 1

    svg_content = gen.render_svg()
    assert "Block With Hole" in svg_content
    assert "TOP VIEW" in svg_content
