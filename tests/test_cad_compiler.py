"""Targeted tests for General CAD Compiler and CSG pipeline conforming to Master Spec v10.0 §24 and §23."""
from __future__ import annotations
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.cad_compiler import CadCompiler, CompilerError
from scan2cad_recovery.api import create_app
from scan2cad_recovery.model_manager import CadIrGenerator
pytestmark = pytest.mark.integration


def _execute_python_and_get_volume(py_code: str) -> float:
    """Execute generated CadQuery Python script in isolated subprocess and return solid volume."""
    runner = py_code + "\nimport sys\nprint(float(model.val().Volume()))\n"
    res = subprocess.run([sys.executable, "-c", runner], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, f"Script execution failed: {res.stderr}"
    return float(res.stdout.strip().splitlines()[-1])


def test_cad_compiler_plate_four_holes(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "parameters": {
            "length": 80.0,
            "width": 40.0,
            "thickness": 6.0,
            "hole_diameter": 5.0,
            "pitch_x": 50.0,
            "pitch_y": 24.0,
        },
        "features": [
            {
                "id": "base_plate",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "length", "width": "width", "height": "thickness"},
            },
            {
                "id": "holes",
                "operation": "HOLE_PATTERN",
                "depends_on": ["base_plate"],
                "target": "base_plate",
                "diameter": "hole_diameter",
                "pitch_x": "pitch_x",
                "pitch_y": "pitch_y",
                "depth_mode": "THROUGH",
            },
        ],
        "result_feature_id": "holes",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "cad_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True
    assert (out_dir / "model.step").is_file()
    assert (out_dir / "model.stl").is_file()
    assert (out_dir / "model.py").is_file()
    assert (out_dir / "model.cad.json").is_file()
    assert (out_dir / "validation.json").is_file()

    # Verify generated Python code execution matches compiled solid volume
    py_code = (out_dir / "model.py").read_text(encoding="utf-8")
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4


def test_cad_compiler_exports_torus_segment_with_matching_geometry():
    compiler = CadCompiler(
        {
            "schema_version": 1,
            "units": "mm",
            "parameters": {
                "bend_radius": 50.0,
                "outer_radius": 12.5,
                "inner_radius": 9.5,
                "angle_deg": 90.0,
            },
            "features": [
                {
                    "id": "elbow",
                    "operation": "TORUS_SEGMENT",
                    "parameters": {
                        "bend_radius": "bend_radius",
                        "outer_radius": "outer_radius",
                        "inner_radius": "inner_radius",
                        "angle_deg": "angle_deg",
                    },
                }
            ],
            "result_feature_id": "elbow",
        }
    )

    brep_volume = float(compiler.compile_geometry().val().Volume())
    script_volume = _execute_python_and_get_volume(compiler.generate_python_code())

    assert script_volume == pytest.approx(brep_volume, rel=1e-9)


def test_cad_compiler_maps_hole_faces_to_their_parameter():
    compiler = CadCompiler({
        "schema_version": 1, "units": "mm", "frame_id": "PART_LOCAL",
        "parameters": {"length": 80., "width": 40., "thickness": 6.,
                       "hole_diameter": 5., "pitch_x": 50., "pitch_y": 24.},
        "features": [
            {"id": "base_plate", "operation": "EXTRUDED_RECTANGLE",
             "parameters": {"length": "length", "width": "width", "height": "thickness"}},
            {"id": "holes", "operation": "HOLE_PATTERN", "depends_on": ["base_plate"],
             "target": "base_plate", "diameter": "hole_diameter",
             "pitch_x": "pitch_x", "pitch_y": "pitch_y", "depth_mode": "THROUGH"},
        ],
        "result_feature_id": "holes",
    })

    shape = compiler.compile_geometry().val()
    bindings = compiler.feature_face_bindings(shape)

    assert len(bindings) == 4
    assert len({binding['face_index'] for binding in bindings}) == 4
    assert {binding['feature_id'] for binding in bindings} == {'holes'}
    assert {binding['parameter_key'] for binding in bindings} == {'hole_diameter'}
    assert all(binding['surface_type'] == 'CYLINDER' for binding in bindings)
    ir = deepcopy(compiler.cad_ir)
    ir['features'][1]['diameter'] = 5.
    literal_compiler = CadCompiler(ir)
    literal_compiler.compile_geometry()
    assert literal_compiler.feature_face_bindings() == []


def test_cad_compiler_rejects_non_shape_for_feature_face_bindings():
    import cadquery as cq

    compiler = CadCompiler({})
    compiler.built_solids = {}

    with pytest.raises(CompilerError, match="INVALID_FEATURE_FACE_SHAPE"):
        compiler.feature_face_bindings(cq.Vector(0, 0, 0))


def test_cad_compiler_sleeve_cylinder_cut(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "parameters": {
            "outer_r": 15.0,
            "inner_r": 8.0,
            "height": 30.0,
        },
        "features": [
            {
                "id": "outer_cyl",
                "operation": "CYLINDER",
                "parameters": {"radius": "outer_r", "height": "height"},
            },
            {
                "id": "inner_cyl",
                "operation": "CYLINDER",
                "parameters": {"radius": "inner_r", "height": "height"},
            },
            {
                "id": "bore_cut",
                "operation": "CUT",
                "depends_on": ["outer_cyl", "inner_cyl"],
                "target": "outer_cyl",
                "tool": "inner_cyl",
            },
        ],
        "result_feature_id": "bore_cut",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "sleeve_out"
    report = compiler.export_all(out_dir)
    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4


def test_cad_compiler_mirror(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"arm_l": 20.0, "arm_w": 10.0, "arm_h": 10.0},
        "features": [
            {
                "id": "half_arm",
                "operation": "EXTRUDED_PROFILE",
                "parameters": {
                    "points": [[0.0, 0.0], [20.0, 0.0], [20.0, 10.0], [0.0, 10.0]],
                    "height": "arm_h",
                },
            },
            {
                "id": "symmetric_arm",
                "operation": "MIRROR",
                "depends_on": ["half_arm"],
                "target": "half_arm",
                "parameters": {"plane": "YZ", "union": True},
            },
        ],
        "result_feature_id": "symmetric_arm",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "mirror_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4



def test_cad_compiler_revolve(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"h": 20.0},
        "features": [
            {
                "id": "rev_cone",
                "operation": "REVOLVE",
                "parameters": {
                    "profile": [[5.0, 0.0], [15.0, 0.0], [10.0, 20.0]],
                    "angle_deg": 360.0,
                },
            }
        ],
        "result_feature_id": "rev_cone",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "revolve_out"
    report = compiler.export_all(out_dir)
    assert report["brep_valid"] is True
    assert report["solid_count"] == 1

    shape = compiler.compile_to_brep().val()
    bounds = shape.BoundingBox()
    assert [bounds.xlen, bounds.ylen, bounds.zlen] == pytest.approx([30.0, 30.0, 20.0], abs=0.05)

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4


def test_cad_ir_angle_bracket_compiles_orthogonal_arm_holes(tmp_path):
    parameters = {
        "arm_length_x": 40.0,
        "arm_length_z": 30.0,
        "thickness": 4.0,
        "width": 12.0,
        "hole_diameter": 5.0,
    }
    cad_ir = CadIrGenerator.generate_ir("ANGLE_BRACKET_L", parameters)

    report = CadCompiler(cad_ir).export_all(tmp_path / "angle_bracket")

    expected_volume = (
        (parameters["arm_length_x"] + parameters["arm_length_z"] - parameters["thickness"])
        * parameters["thickness"]
        * parameters["width"]
        - 2 * 3.141592653589793 * (parameters["hole_diameter"] / 2) ** 2
        * parameters["thickness"]
    )
    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True
    assert report["volume_mm3"] == pytest.approx(expected_volume, rel=1e-6)


def test_cad_compiler_mirror(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"arm_l": 20.0, "arm_w": 10.0, "arm_h": 10.0},
        "features": [
            {
                "id": "half_arm",
                "operation": "EXTRUDED_PROFILE",
                "parameters": {
                    "points": [[0.0, 0.0], [20.0, 0.0], [20.0, 10.0], [0.0, 10.0]],
                    "height": "arm_h",
                },
            },
            {
                "id": "symmetric_arm",
                "operation": "MIRROR",
                "depends_on": ["half_arm"],
                "target": "half_arm",
                "parameters": {"plane": "YZ", "union": True},
            },
        ],
        "result_feature_id": "symmetric_arm",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "mirror_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4



def test_cad_compiler_pocket_and_fillet(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {
            "box_l": 50.0,
            "box_w": 40.0,
            "box_h": 20.0,
            "pocket_l": 30.0,
            "pocket_w": 20.0,
            "pocket_d": 5.0,
            "fillet_r": 1.5,
        },
        "features": [
            {
                "id": "base_block",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "box_l", "width": "box_w", "height": "box_h"},
            },
            {
                "id": "recess",
                "operation": "POCKET",
                "depends_on": ["base_block"],
                "target": "base_block",
                "parameters": {"length": "pocket_l", "width": "pocket_w", "depth": "pocket_d", "face": ">Z"},
            },
            {
                "id": "corner_fillet",
                "operation": "FILLET",
                "depends_on": ["recess"],
                "target": "recess",
                "parameters": {"radius": "fillet_r", "selector": "|Z"},
            },
        ],
        "result_feature_id": "corner_fillet",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "pocket_fillet_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    # Standalone Python script execution and volume matching
    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4


def test_cad_compiler_mirror(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"arm_l": 20.0, "arm_w": 10.0, "arm_h": 10.0},
        "features": [
            {
                "id": "half_arm",
                "operation": "EXTRUDED_PROFILE",
                "parameters": {
                    "points": [[0.0, 0.0], [20.0, 0.0], [20.0, 10.0], [0.0, 10.0]],
                    "height": "arm_h",
                },
            },
            {
                "id": "symmetric_arm",
                "operation": "MIRROR",
                "depends_on": ["half_arm"],
                "target": "half_arm",
                "parameters": {"plane": "YZ", "union": True},
            },
        ],
        "result_feature_id": "symmetric_arm",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "mirror_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4



def test_cad_compiler_profile_and_chamfer(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"prism_h": 25.0, "chamfer_l": 1.0},
        "features": [
            {
                "id": "triangle_prism",
                "operation": "EXTRUDED_PROFILE",
                "parameters": {
                    "points": [[0.0, 0.0], [30.0, 0.0], [0.0, 30.0]],
                    "height": "prism_h",
                },
            },
            {
                "id": "top_chamfer",
                "operation": "CHAMFER",
                "depends_on": ["triangle_prism"],
                "target": "triangle_prism",
                "parameters": {"length": "chamfer_l", "selector": ">Z"},
            },
        ],
        "result_feature_id": "top_chamfer",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "profile_chamfer_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4


def test_cad_compiler_mirror(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"arm_l": 20.0, "arm_w": 10.0, "arm_h": 10.0},
        "features": [
            {
                "id": "half_arm",
                "operation": "EXTRUDED_PROFILE",
                "parameters": {
                    "points": [[0.0, 0.0], [20.0, 0.0], [20.0, 10.0], [0.0, 10.0]],
                    "height": "arm_h",
                },
            },
            {
                "id": "symmetric_arm",
                "operation": "MIRROR",
                "depends_on": ["half_arm"],
                "target": "half_arm",
                "parameters": {"plane": "YZ", "union": True},
            },
        ],
        "result_feature_id": "symmetric_arm",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "mirror_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4



def test_cad_compiler_union_and_cut_combination(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {},
        "features": [
            {
                "id": "block_a",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 30.0, "width": 30.0, "height": 10.0},
            },
            {
                "id": "block_b",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 15.0, "width": 15.0, "height": 20.0},
            },
            {
                "id": "union_step",
                "operation": "UNION",
                "depends_on": ["block_a", "block_b"],
                "target": "block_a",
                "tool": "block_b",
            },
            {
                "id": "drill_tool",
                "operation": "CYLINDER",
                "parameters": {"radius": 3.0, "height": 25.0},
            },
            {
                "id": "final_cut",
                "operation": "CUT",
                "depends_on": ["union_step", "drill_tool"],
                "target": "union_step",
                "tool": "drill_tool",
            },
        ],
        "result_feature_id": "final_cut",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "union_cut_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4


def test_cad_compiler_mirror(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"arm_l": 20.0, "arm_w": 10.0, "arm_h": 10.0},
        "features": [
            {
                "id": "half_arm",
                "operation": "EXTRUDED_PROFILE",
                "parameters": {
                    "points": [[0.0, 0.0], [20.0, 0.0], [20.0, 10.0], [0.0, 10.0]],
                    "height": "arm_h",
                },
            },
            {
                "id": "symmetric_arm",
                "operation": "MIRROR",
                "depends_on": ["half_arm"],
                "target": "half_arm",
                "parameters": {"plane": "YZ", "union": True},
            },
        ],
        "result_feature_id": "symmetric_arm",
    }
    compiler = CadCompiler(ir)
    out_dir = tmp_path / "mirror_out"
    report = compiler.export_all(out_dir)

    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_roundtrip_valid"] is True

    py_code = compiler.generate_python_code()
    assert "# Operation" not in py_code
    py_vol = _execute_python_and_get_volume(py_code)
    assert abs(py_vol - report["volume_mm3"]) < 1e-4



def test_cad_compiler_dependency_sorting_reverse_order():
    # Define features in reverse order: cut depends on holes depends on base
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"len": 60.0, "wid": 40.0, "thk": 10.0},
        "features": [
            {
                "id": "holes",
                "operation": "HOLE_PATTERN",
                "depends_on": ["base"],
                "target": "base",
                "pitch_x": 30.0,
                "pitch_y": 20.0,
                "diameter": 4.0,
            },
            {
                "id": "base",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "len", "width": "wid", "height": "thk"},
            },
        ],
        "result_feature_id": "holes",
    }
    compiler = CadCompiler(ir)
    solid = compiler.compile_geometry()
    assert solid.val().isValid() is True
    assert len(solid.val().Solids()) == 1


def test_cad_compiler_error_cases():
    # 1. Profile with < 3 points
    ir_bad_prof = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {},
        "features": [
            {"id": "p", "operation": "EXTRUDED_PROFILE", "parameters": {"points": [[0, 0], [10, 0]], "height": 5.0}}
        ],
        "result_feature_id": "p",
    }
    with pytest.raises(CompilerError, match="PROFILE_REQUIRES_AT_LEAST_3_POINTS"):
        CadCompiler(ir_bad_prof).compile_geometry()

    # 2. Cut with missing operands
    ir_bad_cut = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {},
        "features": [
            {"id": "b", "operation": "EXTRUDED_RECTANGLE", "parameters": {"length": 10, "width": 10, "height": 5}},
            {"id": "c", "operation": "CUT", "depends_on": ["b"], "target": "b", "tool": "missing_tool"},
        ],
        "result_feature_id": "c",
    }
    with pytest.raises(CompilerError, match="CUT_OPERANDS_MISSING"):
        CadCompiler(ir_bad_cut).compile_geometry()

    # 3. Pocket target missing
    ir_bad_pocket = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {},
        "features": [
            {"id": "pock", "operation": "POCKET", "target": "nonexistent_target", "parameters": {"depth": 2.0}}
        ],
        "result_feature_id": "pock",
    }
    with pytest.raises(CompilerError, match="POCKET_TARGET_NOT_FOUND"):
        CadCompiler(ir_bad_pocket).compile_geometry()


def test_cad_compiler_cyclic_dependency_rejection():
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"len": 10.0},
        "features": [
            {
                "id": "feat_a",
                "operation": "EXTRUDED_RECTANGLE",
                "depends_on": ["feat_b"],
                "parameters": {"length": "len", "width": 10.0, "height": 5.0},
            },
            {
                "id": "feat_b",
                "operation": "EXTRUDED_RECTANGLE",
                "depends_on": ["feat_a"],
                "parameters": {"length": "len", "width": 10.0, "height": 5.0},
            },
        ],
        "result_feature_id": "feat_b",
    }
    compiler = CadCompiler(ir)
    with pytest.raises(CompilerError, match="CYCLIC_FEATURE_DEPENDENCY"):
        compiler.compile_geometry()


def test_cad_compiler_schema_validation_failures():
    # Negative parameter rejection
    ir_neg = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"bad_param": -5.0},
        "features": [{"id": "box", "operation": "EXTRUDED_RECTANGLE"}],
    }
    with pytest.raises(CompilerError, match="NON_POSITIVE_PARAMETER"):
        CadCompiler(ir_neg).validate_schema()

    # Unsupported operation rejection
    ir_unsupported = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"x": 10.0},
        "features": [{"id": "bad_op", "operation": "MAGIC_SCULPT"}],
    }
    with pytest.raises(CompilerError, match="UNSUPPORTED_OPERATION"):
        CadCompiler(ir_unsupported).validate_schema()


def test_cli_compile_cad_ir(tmp_path):
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"length": 50.0, "width": 30.0, "height": 5.0},
        "features": [
            {
                "id": "base",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "length", "width": "width", "height": "height"},
            }
        ],
        "result_feature_id": "base",
    }
    ir_file = tmp_path / "model.cad.json"
    ir_file.write_text(json.dumps(ir), encoding="utf-8")
    out_dir = tmp_path / "cli_out"

    cmd = [
        sys.executable,
        "-m",
        "scan2cad_recovery.cli",
        str(ir_file),
        "--output",
        str(out_dir),
        "--confirm-cad",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode == 0, f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert (out_dir / "model.step").is_file()
    assert (out_dir / "validation.json").is_file()


def test_api_cad_compile_endpoint(tmp_path):
    ws = tmp_path / "workspace"
    tok = "b" * 32
    app = create_app(ws, token=tok)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})

    r_proj = client.post("/api/v1/projects", json={"name": "Compiler API Test"})
    assert r_proj.status_code == 201
    pid = r_proj.json()["id"]

    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"length": 60.0, "width": 40.0, "height": 8.0},
        "features": [
            {
                "id": "box",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "length", "width": "width", "height": "height"},
            }
        ],
        "result_feature_id": "box",
    }

    r_compile = client.post(
        f"/api/v1/projects/{pid}/cad/compile",
        json={
            "expected_revision": 0,
            "cad_ir": ir,
            "user_confirmed": True,
        },
    )
    assert r_compile.status_code == 201, r_compile.text
    data = r_compile.json()
    assert "candidate_id" in data
    assert "artifacts" in data
    assert "model.step" in data["artifacts"]
    assert "model.stl" in data["artifacts"]
    assert "model.py" in data["artifacts"]
    assert data["validation"]["brep_valid"] is True
    assert data["validation"]["step_roundtrip_valid"] is True

    # A fresh project can compile and revise a saved recipe without any scan asset.
    with app.state.project_store.connect() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM assets WHERE project_id=?", (pid,)
        ).fetchone()[0] == 0
    first_step = client.get(
        f"/api/v1/projects/{pid}/artifacts/{data['artifacts']['model.step']['id']}"
    )
    assert first_step.status_code == 200

    revised_ir = {
        **ir,
        "parameters": {**ir["parameters"], "length": 90.0},
    }
    revised = client.post(
        f"/api/v1/projects/{pid}/cad/compile",
        json={
            "expected_revision": data["revision"],
            "cad_ir": revised_ir,
            "user_confirmed": True,
        },
    )
    assert revised.status_code == 201, revised.text
    revised_data = revised.json()
    assert revised_data["validation"]["brep_valid"] is True
    assert revised_data["validation"]["step_roundtrip_valid"] is True
    revised_step = client.get(
        f"/api/v1/projects/{pid}/artifacts/"
        f"{revised_data['artifacts']['model.step']['id']}"
    )
    assert revised_step.status_code == 200
    assert revised_step.content != first_step.content
    revised_cad = client.get(
        f"/api/v1/projects/{pid}/artifacts/"
        f"{revised_data['artifacts']['model.cad.json']['id']}"
    )
    assert revised_cad.status_code == 200
    assert revised_cad.json()["parameters"]["length"] == 90.0


def test_cad_compiler_positioned_features_and_cut(tmp_path):
    """Features with position/translation parameter are faithfully compiled and exported to Python."""
    ir = {
        "schema_version": 1,
        "units": "mm",
        "parameters": {"plate_l": 100.0, "plate_w": 80.0, "plate_h": 10.0, "hole_r": 8.0, "hole_h": 20.0},
        "features": [
            {
                "id": "base",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "plate_l", "width": "plate_w", "height": "plate_h"},
            },
            {
                "id": "cutter",
                "operation": "CYLINDER",
                "parameters": {"radius": "hole_r", "height": "hole_h", "position": [15.0, 15.0, -5.0]},
            },
            {
                "id": "cut_plate",
                "operation": "CUT",
                "target": "base",
                "tool": "cutter",
            },
        ],
        "result_feature_id": "cut_plate",
    }
    compiler = CadCompiler(ir)
    solid = compiler.compile_geometry()
    shape = solid.val()
    assert shape.isValid() is True
    vol_compiler = float(shape.Volume())

    # Python standalone script test
    py_code = compiler.generate_python_code()
    vol_script = _execute_python_and_get_volume(py_code)
    assert abs(vol_compiler - vol_script) < 1e-4

    # Export test
    out_dir = tmp_path / "cad_out"
    artifacts = compiler.export_all(out_dir)
    assert (out_dir / "model.step").is_file()
    assert (out_dir / "model.stl").is_file()
    assert (out_dir / "model.py").is_file()
    assert artifacts["brep_valid"] is True


def test_cad_compiler_bspline_extrusion(tmp_path):
    ir = {
        "version": "1.0",
        "units": "mm",
        "parameters": {
            "extrude_h": 10.0,
        },
        "features": [
            {
                "id": "organic_lobe",
                "operation": "BSPLINE_EXTRUSION",
                "parameters": {
                    "points": [
                        [0.0, 0.0],
                        [15.0, 5.0],
                        [25.0, 20.0],
                        [10.0, 30.0],
                        [-5.0, 15.0],
                    ],
                    "height": "extrude_h",
                    "periodic": True,
                },
            }
        ],
        "result_feature_id": "organic_lobe",
    }
    compiler = CadCompiler(ir)
    solid = compiler.compile_geometry()
    shape = solid.val()
    assert shape.isValid() is True
    assert len(shape.Solids()) == 1
    vol_compiler = float(shape.Volume())
    assert vol_compiler > 0

    py_code = compiler.generate_python_code()
    vol_script = _execute_python_and_get_volume(py_code)
    assert abs(vol_compiler - vol_script) < 1e-4

    out_dir = tmp_path / "bspline_out"
    artifacts = compiler.export_all(out_dir)
    assert (out_dir / "model.step").is_file()
    assert artifacts["brep_valid"] is True


def test_cad_worker_build_from_script(tmp_path):
    from scan2cad_recovery.cad_worker import build_from_script
    script = """import cadquery as cq
model = cq.Workplane('XY').box(50.0, 30.0, 10.0, centered=(True, True, False)).faces('>Z').hole(10.0)
"""
    script_path = tmp_path / "test_model.py"
    script_path.write_text(script, encoding="utf-8")
    out_dir = tmp_path / "script_out"
    report = build_from_script(script_path, out_dir)
    assert report["brep_valid"] is True
    assert (out_dir / "model.step").is_file()
    assert (out_dir / "model.stl").is_file()
    assert (out_dir / "model.py").read_text(encoding="utf-8") == script
    expected_vol = 50.0 * 30.0 * 10.0 - 3.141592653589793 * (5.0 ** 2) * 10.0
    assert report["volume_mm3"] == pytest.approx(expected_vol, rel=1e-4)


def test_api_cad_compile_script_endpoint(tmp_path):
    ws = tmp_path / "workspace"
    tok = "c" * 32
    app = create_app(ws, token=tok)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})

    r_proj = client.post("/api/v1/projects", json={"name": "Script Compiler Test"})
    assert r_proj.status_code == 201
    pid = r_proj.json()["id"]

    script = """import cadquery as cq
model = cq.Workplane('XY').box(40.0, 20.0, 8.0)
"""
    res = client.post(
        f"/api/v1/projects/{pid}/cad/compile-script",
        json={
            "expected_revision": 0,
            "script_code": script,
            "user_confirmed": True,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert "candidate_id" in data
    assert data["revision"] == 1
    assert "model.step" in data["artifacts"]
    assert "model.py" in data["artifacts"]


def test_api_cad_compile_script_requires_explicit_consent_before_worker(tmp_path, monkeypatch):
    from scan2cad_recovery import api

    token = "consent-test-token-0123456789abcdef"
    client = TestClient(create_app(tmp_path / "workspace", token=token), base_url="http://127.0.0.1",
                        headers={"Authorization": f"Bearer {token}"})
    pid = client.post("/api/v1/projects", json={"name": "Consent test"}).json()["id"]
    calls = []

    def worker_must_not_start(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("raw script worker started without explicit user confirmation")

    monkeypatch.setattr(api.subprocess, "run", worker_must_not_start)
    response = client.post(f"/api/v1/projects/{pid}/cad/compile-script", json={
        "expected_revision": 0,
        "script_code": "model = 1",
    })

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CAD_CONFIRMATION_REQUIRED"
    assert calls == []


def test_api_cad_compile_script_checks_project_revision_before_worker(tmp_path, monkeypatch):
    from scan2cad_recovery import api

    token = "revision-test-token-0123456789abcdef"
    client = TestClient(create_app(tmp_path / "workspace", token=token), base_url="http://127.0.0.1",
                        headers={"Authorization": f"Bearer {token}"})
    pid = client.post("/api/v1/projects", json={"name": "Revision test"}).json()["id"]
    calls = []

    def worker_must_not_start(*args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args=args[0], returncode=1, stdout="", stderr="unexpected worker")

    monkeypatch.setattr(api.subprocess, "run", worker_must_not_start)
    response = client.post(f"/api/v1/projects/{pid}/cad/compile-script", json={
        "expected_revision": 99,
        "script_code": "model = 1",
        "user_confirmed": True,
    })

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROJECT_REVISION_CONFLICT"
    assert calls == []

