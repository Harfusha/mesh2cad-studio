"""Tests for Live CAD Bridge and FreeCAD macro generation."""
from __future__ import annotations

from pathlib import Path
import pytest
from scan2cad_recovery.cad_bridge import FreeCadScriptBridge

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
