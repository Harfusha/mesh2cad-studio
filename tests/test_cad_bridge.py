"""Tests for Live CAD Bridge and FreeCAD macro generation."""
from __future__ import annotations

from pathlib import Path
import json
import pytest
from scan2cad_recovery.cad_bridge import FreeCadScriptBridge
from scan2cad_recovery.cad_worker import build as build_plate

pytestmark = pytest.mark.unit


def test_freecad_script_from_plate_parameters(tmp_path: Path):
    params = {
        "length": 100.0,
        "width": 50.0,
        "thickness": 10.0,
        "pitch_x": 80.0,
        "pitch_y": 30.0,
        "hole_diameter": 6.0,
    }
    bridge = FreeCadScriptBridge(params, family="PLATE_FOUR_HOLES")
    script = bridge.generate_freecad_script("Test_Baseplate")

    assert "import FreeCAD as App" in script
    assert "import Part" in script
    assert "Part.makeBox(100.0000, 50.0000, 10.0000" in script
    assert "Part.makeCylinder" in script
    assert "solids[0].cut" in script
    assert "Scan2Cad_Parametric_Part" in script

    # Verify python syntax compiles cleanly
    compiled = compile(script, "<string>", "exec")
    assert compiled is not None

    out_file = tmp_path / "macro.py"
    bridge.export_script(out_file)
    assert out_file.is_file()
    assert len(out_file.read_text(encoding="utf-8")) > 200


def test_freecad_script_from_cad_ir():
    cad_ir = {
        "features": [
            {
                "id": "main_block",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 60.0, "width": 40.0, "height": 15.0, "position": [0, 0, 0]},
            },
            {
                "id": "pin_cylinder",
                "operation": "CYLINDER",
                "parameters": {"radius": 8.0, "height": 30.0, "position": [10, 10, 0]},
            },
            {
                "id": "center_hole",
                "operation": "HOLE",
                "parameters": {"diameter": 10.0, "position": [0, 0, 0], "depth": 20.0},
            },
        ]
    }
    bridge = FreeCadScriptBridge(cad_ir)
    script = bridge.generate_freecad_script("Complex_Part")

    assert "main_block" in script
    assert "pin_cylinder" in script
    assert "center_hole" in script
    assert "Part.makeBox(60.0000, 40.0000, 15.0000" in script
    assert "Part.makeCylinder(8.0000, 30.0000" in script

    # Verify python syntax compiles cleanly
    compiled = compile(script, "<string>", "exec")
    assert compiled is not None


def test_freecad_bridge_resolves_parameter_links_and_rejects_unknown_geometry():
    cad_ir = {
        "family": "PLATE_FOUR_HOLES",
        "parameters": {"length": {"value": 60.0}},
        "features": [{
            "id": "plate", "operation": "BOX",
            "parameters": {"length": "length", "width": 40, "height": 5},
        }],
    }
    script = FreeCadScriptBridge(cad_ir, family="PLATE_FOUR_HOLES").generate_freecad_script()
    assert "Part.makeBox(60.0000, 40.0000, 5.0000" in script

    unsupported = FreeCadScriptBridge(
        {"features": [{"operation": "TORUS_SEGMENT", "parameters": {}}]},
        family="SWEPT_PIPE_ELBOW",
    )
    with pytest.raises(ValueError, match="OPERATION_UNSUPPORTED"):
        unsupported.generate_freecad_script()


def test_freecad_bridge_compiles_plate_hole_pattern_links():
    cad_ir = {
        "family": "PLATE_FOUR_HOLES",
        "parameters": {"length": {"value": 60.0}},
        "features": [
            {"id": "base", "operation": "EXTRUDED_RECTANGLE", "parameters": {
                "length": 60, "width": 40, "height": 5,
            }},
            {"id": "holes", "operation": "HOLE_PATTERN", "target": "base",
             "parameters": {"diameter": 5, "pitch_x": 40, "pitch_y": 20},
             "depth_mode": "THROUGH"},
        ],
    }
    script = FreeCadScriptBridge(cad_ir, family="PLATE_FOUR_HOLES").generate_freecad_script()
    assert "for hx, hy in ((-20.0, -10.0), (-20.0, 10.0), (20.0, -10.0), (20.0, 10.0))" in script
    assert "solids[0] = solids[0].cut" in script
    assert compile(script, "<string>", "exec")


def test_freecad_bridge_never_invents_missing_plate_dimensions():
    with pytest.raises(ValueError, match="PARAMETERS_UNAVAILABLE"):
        FreeCadScriptBridge({}, family="GENERAL_ARBITRARY").generate_freecad_script()


def test_freecad_bridge_compiles_the_cad_workers_plate_ir(tmp_path: Path):
    output = tmp_path / "plate"
    build_plate(
        {
            "length": 60,
            "width": 40,
            "thickness": 5,
            "hole_diameter": 5,
            "pitch_x": 40,
            "pitch_y": 20,
        },
        output,
    )
    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))

    script = FreeCadScriptBridge(cad_ir, family="PLATE_FOUR_HOLES").generate_freecad_script()

    assert "solids[0] = solids[0].cut" in script
    assert compile(script, "<string>", "exec")
