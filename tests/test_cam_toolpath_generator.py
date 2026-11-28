"""Tests for cam_toolpath_generator (Pillar 31)."""

from __future__ import annotations

from pathlib import Path
import pytest

from scan2cad_recovery.cam_toolpath_generator import (
    ToolpathMove,
    ValidatedToolpath,
    generate_cnc_roughing_toolpath,
    generate_3d_print_gcode,
    export_manufacturing_gcode,
)

pytestmark = pytest.mark.unit


def test_extent_only_cnc_path_is_rejected():
    with pytest.raises(ValueError, match="MESH_REQUIRED_FOR_SAFE_TOOLPATH"):
        generate_cnc_roughing_toolpath((100.0, 50.0, 25.0))


def test_extent_only_print_path_is_rejected():
    with pytest.raises(ValueError, match="MESH_REQUIRED_FOR_SAFE_TOOLPATH"):
        generate_3d_print_gcode((60.0, 40.0, 20.0))


def test_extent_only_export_creates_no_files(tmp_path: Path):
    with pytest.raises(ValueError, match="MESH_REQUIRED_FOR_SAFE_TOOLPATH"):
        export_manufacturing_gcode((40.0, 40.0, 10.0), tmp_path, base_name="test_part")
    assert list(tmp_path.iterdir()) == []


def _validated_toolpath() -> ValidatedToolpath:
    return ValidatedToolpath(
        moves=(
            ToolpathMove(0.0, 0.0, 10.0, motion="rapid"),
            ToolpathMove(10.0, 0.0, 0.0, motion="linear", feedrate_mm_min=500.0),
            ToolpathMove(10.0, 0.0, 10.0, motion="rapid"),
        ),
        machine_bounds_mm=(-50.0, 50.0, -50.0, 50.0, -10.0, 50.0),
        geometry_sha256="a" * 64,
        validation_receipt_sha256="b" * 64,
        tool_number=1,
        spindle_rpm=6000,
        max_feedrate_mm_min=1200.0,
    )


@pytest.mark.parametrize(
    ("postprocessor", "suffix", "required_text"),
    [
        ("grbl", ".gcode", "G21"),
        ("linuxcnc", ".ngc", "M6"),
        ("heidenhain", ".H", "BEGIN PGM PART MM"),
        ("fanuc", ".NC", "O0001 (PART)"),
    ],
)
def test_validated_toolpath_exports_selectable_controller_formats(
    tmp_path: Path, postprocessor: str, suffix: str, required_text: str
):
    result = export_manufacturing_gcode(
        _validated_toolpath(), tmp_path, base_name="part", postprocessor=postprocessor
    )
    output_path = Path(result["path"])
    assert output_path.suffix == suffix
    assert result["postprocessor"] == postprocessor
    assert required_text in output_path.read_text(encoding="ascii")


def test_postprocessor_rejects_unbounded_or_unproven_toolpaths(tmp_path: Path):
    unsafe = _validated_toolpath()
    unsafe.moves = (
        ToolpathMove(500.0, 0.0, 0.0, motion="linear", feedrate_mm_min=500.0),
    )
    with pytest.raises(ValueError, match="TOOLPATH_MOVE_OUTSIDE_MACHINE_BOUNDS"):
        export_manufacturing_gcode(unsafe, tmp_path, postprocessor="grbl")
    assert list(tmp_path.iterdir()) == []

    missing_receipt = _validated_toolpath()
    missing_receipt.validation_receipt_sha256 = ""
    with pytest.raises(ValueError, match="VALIDATED_GEOMETRY_RECEIPT_REQUIRED"):
        export_manufacturing_gcode(missing_receipt, tmp_path, postprocessor="grbl")
    assert list(tmp_path.iterdir()) == []


def test_postprocessor_rejects_program_name_injection(tmp_path: Path):
    with pytest.raises(ValueError, match="INVALID_PROGRAM_NAME"):
        export_manufacturing_gcode(
            _validated_toolpath(),
            tmp_path,
            base_name="part\nM30",
            postprocessor="fanuc",
        )
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("toolpath", "error"),
    [
        (
            ValidatedToolpath(
                moves=(ToolpathMove(float("nan"), 0, 0, motion="rapid"),),
                machine_bounds_mm=(-50, 50, -50, 50, -10, 50),
                geometry_sha256="a" * 64,
                validation_receipt_sha256="b" * 64,
                tool_number=1,
                spindle_rpm=6000,
                max_feedrate_mm_min=1200,
            ),
            "INVALID_TOOLPATH_COORDINATE",
        ),
        (
            ValidatedToolpath(
                moves=(
                    ToolpathMove(
                        0, 0, 0, motion="linear", feedrate_mm_min=float("nan")
                    ),
                ),
                machine_bounds_mm=(-50, 50, -50, 50, -10, 50),
                geometry_sha256="a" * 64,
                validation_receipt_sha256="b" * 64,
                tool_number=1,
                spindle_rpm=6000,
                max_feedrate_mm_min=1200,
            ),
            "INVALID_TOOLPATH_FEEDRATE",
        ),
    ],
)
def test_postprocessor_rejects_nonfinite_moves_before_writing(
    tmp_path: Path, toolpath: ValidatedToolpath, error: str
):
    with pytest.raises(ValueError, match=error):
        export_manufacturing_gcode(toolpath, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_postprocessor_rejects_unknown_controller(tmp_path: Path):
    with pytest.raises(ValueError, match="UNKNOWN_POSTPROCESSOR"):
        export_manufacturing_gcode(
            _validated_toolpath(), tmp_path, postprocessor="unknown"
        )
    assert list(tmp_path.iterdir()) == []
