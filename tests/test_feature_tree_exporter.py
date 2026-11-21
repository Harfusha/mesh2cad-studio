"""Tests for feature_tree_exporter (Pillar 27)."""
from __future__ import annotations

from pathlib import Path
import pytest

from scan2cad_recovery.feature_tree_exporter import (
    generate_freecad_script,
    generate_cadquery_script,
    generate_openscad_script,
    export_feature_tree_scripts,
)

pytestmark = pytest.mark.unit


def test_generate_flange_scripts():
    params = {
        "outer_diameter": 120.0,
        "thickness": 15.0,
        "bore_diameter": 40.0,
        "pcd": 90.0,
        "hole_count": 4,
        "hole_diameter": 12.0,
    }
    fc = generate_freecad_script("CIRCULAR_FLANGE_BOLT_CIRCLE", params)
    assert "OUTER_DIAMETER = 120.0000" in fc
    assert "PartDesign" in fc
    assert "FlangeBase" in fc

    cq = generate_cadquery_script("CIRCULAR_FLANGE_BOLT_CIRCLE", params)
    assert "import cadquery as cq" in cq
    assert "polarArray" in cq

    scad = generate_openscad_script("CIRCULAR_FLANGE_BOLT_CIRCLE", params)
    assert "difference()" in scad
    assert "rotate([0, 0, i * 360 / 4])" in scad


def test_generate_shaft_scripts():
    params = {"diameter": 25.0, "length": 100.0}
    fc = generate_freecad_script("CYLINDRICAL_SHAFT", params)
    assert "Shaft" in fc

    cq = generate_cadquery_script("CYLINDRICAL_SHAFT", params)
    assert "circle(12.5000)" in cq

    scad = generate_openscad_script("CYLINDRICAL_SHAFT", params)
    assert "cylinder(d=25.0000" in scad


def test_export_feature_tree_scripts_files(tmp_path: Path):
    params = {"outer_diameter": 40.0, "inner_diameter": 20.0, "height": 50.0}
    paths = export_feature_tree_scripts("HOLLOW_CYLINDER", params, tmp_path, base_name="sleeve_test")
    assert Path(paths["freecad"]).is_file()
    assert Path(paths["cadquery"]).is_file()
    assert Path(paths["openscad"]).is_file()
    assert Path(paths["freecad"]).read_text(encoding="utf-8").startswith("#")
