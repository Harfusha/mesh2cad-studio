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
        "family": "PLATE_FOUR_HOLES",
        "parameters": {
            "length": 100.0,
            "width": 60.0,
            "thickness": 25.0,
            "pitch_x": 70.0,
            "pitch_y": 40.0,
            "hole_diameter": 15.0,
        },
    }
    gen = TechnicalDrawingGenerator(cad_ir, family=cad_ir["family"])
    dwg = gen.generate_json_drawing("Block With Hole")

    assert dwg["dimensions_summary"]["length_mm"] == 100.0
    assert dwg["dimensions_summary"]["width_mm"] == 60.0
    assert dwg["dimensions_summary"]["height_mm"] == 25.0
    assert dwg["dimensions_summary"]["holes_count"] == 4

    svg_content = gen.render_svg()
    assert "Block With Hole" in svg_content
    assert "TOP VIEW" in svg_content


def test_sleeve_top_view_has_concentric_circular_outlines():
    generator = TechnicalDrawingGenerator(
        {"outer_radius": 15.0, "bore_radius": 6.0, "height": 16.0},
        family="COAXIAL_THROUGH_BORE_SLEEVE",
    )
    top = generator.generate_json_drawing()["views"][0]

    assert top["outline"] == []
    assert top["outline_circles"] == [{"x": 0.0, "y": 0.0, "radius": 15.0}]
    assert top["circles"] == [{"x": 0.0, "y": 0.0, "radius": 6.0}]
    drawing = generator.generate_json_drawing()
    assert drawing["views"][3]["status"] == "NOT_GENERATED"
    assert drawing["views"][3]["outline"] == []


def test_drawing_rejects_missing_family_and_unsupported_geometry():
    with pytest.raises(ValueError, match="DRAWING_FAMILY_UNSUPPORTED"):
        TechnicalDrawingGenerator({"length": 100.0, "width": 50.0, "thickness": 10.0})


@pytest.mark.parametrize("thickness", [0.2, 0.5, 0.99, 1.0, 1.01])
def test_thin_plate_drawings_preserve_physical_thickness(tmp_path: Path, thickness: float):
    generator = TechnicalDrawingGenerator(
        {
            "length": 80.0,
            "width": 40.0,
            "thickness": thickness,
            "pitch_x": 60.0,
            "pitch_y": 20.0,
            "hole_diameter": 5.0,
        },
        family="PLATE_FOUR_HOLES",
    )

    drawing = generator.generate_json_drawing()
    assert drawing["dimensions_summary"]["height_mm"] == thickness

    svg_path = tmp_path / f"plate-{thickness}.svg"
    svg = generator.render_svg(svg_path)
    assert svg_path.is_file()
    assert f"80.000 × 40.000 × {thickness:.3f} mm" in svg

    pdf_path = tmp_path / f"plate-{thickness}.pdf"
    pdf = generator.render_pdf(pdf_path)
    assert pdf_path.is_file()
    assert f"{thickness:.2f} mm".encode("ascii") in pdf

    dxf_path = tmp_path / f"plate-{thickness}.dxf"
    dxf = generator.render_dxf(dxf_path)
    assert dxf_path.is_file()
    assert f"{thickness:.4f}" in dxf


def test_vector_pdf_contains_iso_dimensions_section_and_title_block(tmp_path: Path):
    params = {
        "length": 120.0,
        "width": 80.0,
        "thickness": 12.0,
        "pitch_x": 90.0,
        "pitch_y": 50.0,
        "hole_diameter": 8.0,
    }
    metadata = {
        "project_name": "Scan2CAD Studio",
        "revision": "B",
        "material": "Al 6061-T6",
        "scale": "1:2",
    }
    generator = TechnicalDrawingGenerator(
        params,
        family="PLATE_FOUR_HOLES",
        part_name="Mounting Baseplate",
        metadata=metadata,
    )

    drawing = generator.generate_json_drawing()
    assert drawing["title_block"]["project_name"] == "Scan2CAD Studio"
    assert drawing["title_block"]["revision"] == "B"
    assert drawing["title_block"]["material"] == "Al 6061-T6"
    assert drawing["title_block"]["scale"] == "1:2"
    dimensions = drawing["views"][0]["dimensions"]
    diameter_dimensions = [item for item in dimensions if item["type"] == "DIAMETER"]
    assert any(item["value_mm"] == 8.0 for item in diameter_dimensions)
    assert all(
        isinstance(item.get("label_offset_y_mm"), (int, float))
        and (
            10.0
            <= abs(item["y"] * 0.5 + item["label_offset_y_mm"])
            <= 17.0
        )
        for item in diameter_dimensions
    )
    pitches = [item for item in dimensions if item["type"] == "PITCH"]
    assert {item["axis"] for item in pitches} == {"X", "Y"}
    assert drawing["views"][3]["section"]["status"] == "PARAMETRIC_SECTION"
    assert len(drawing["views"][3]["section"]["cutouts"]) == 2

    output = tmp_path / "baseplate.pdf"
    pdf_bytes = generator.render_pdf(output)
    assert output.is_file()
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"ISOMETRIC SECTION" in pdf_bytes
    assert b"ISO 129-1" in pdf_bytes
    assert b"ISO 2768-m" in pdf_bytes
    assert b"PITCH X 90.00 mm" in pdf_bytes
    assert b"PITCH Y 50.00 mm" in pdf_bytes
    assert b"8.00 mm" in pdf_bytes
    assert b"12.00 mm" in pdf_bytes
    assert b"/Subtype /Image" not in pdf_bytes
