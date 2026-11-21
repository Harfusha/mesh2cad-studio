"""Tests for cam_toolpath_generator (Pillar 31)."""
from __future__ import annotations

from pathlib import Path
import pytest

from scan2cad_recovery.cam_toolpath_generator import (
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
