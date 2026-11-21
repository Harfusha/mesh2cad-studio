"""Fail-closed manufacturing export until toolpaths use validated geometry."""
from __future__ import annotations

from pathlib import Path
from typing import Any


def generate_cnc_roughing_toolpath(
    extents: tuple[float, float, float],
    tool_diameter_mm: float = 6.0,
    stepdown_mm: float = 2.5,
    spindle_rpm: int = 6000,
    feedrate_mm_min: int = 1200,
) -> dict[str, Any]:
    """Reject extent-only CNC paths; bounds cannot establish safe stock removal."""
    raise ValueError("MESH_REQUIRED_FOR_SAFE_TOOLPATH")


def generate_3d_print_gcode(
    extents: tuple[float, float, float],
    layer_height_mm: float = 0.20,
    print_speed_mm_s: float = 60.0,
    bed_temp_c: int = 60,
    nozzle_temp_c: int = 210,
) -> dict[str, Any]:
    """Reject extent-only print paths; bounds cannot represent the scanned part."""
    raise ValueError("MESH_REQUIRED_FOR_SAFE_TOOLPATH")


def export_manufacturing_gcode(
    extents: tuple[float, float, float],
    output_dir: Path | str,
    base_name: str = "part_manufacturing",
) -> dict[str, str]:
    """Refuse unsafe G-code export from dimensions alone."""
    raise ValueError("MESH_REQUIRED_FOR_SAFE_TOOLPATH")
