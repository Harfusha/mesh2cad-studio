"""Fail-closed manufacturing export for explicitly validated toolpaths."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import re
from typing import Any


@dataclass
class ToolpathMove:
    """One absolute-coordinate move in millimeters."""

    x_mm: float
    y_mm: float
    z_mm: float
    motion: str
    feedrate_mm_min: float | None = None


@dataclass
class ValidatedToolpath:
    """Moves tied to source geometry and an external validation receipt."""

    moves: tuple[ToolpathMove, ...]
    machine_bounds_mm: tuple[float, float, float, float, float, float]
    geometry_sha256: str
    validation_receipt_sha256: str
    tool_number: int
    spindle_rpm: int
    max_feedrate_mm_min: float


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


_POSTPROCESSORS = {
    "grbl": (".gcode", "GRBL"),
    "linuxcnc": (".ngc", "LinuxCNC"),
    "heidenhain": (".H", "Heidenhain Klartext"),
    "fanuc": (".NC", "Fanuc"),
}
_SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
_PROGRAM_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _is_finite_number(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def _validate_toolpath(toolpath: ValidatedToolpath) -> None:
    if (
        not isinstance(toolpath.geometry_sha256, str)
        or not _SHA256_PATTERN.fullmatch(toolpath.geometry_sha256)
        or not isinstance(toolpath.validation_receipt_sha256, str)
        or not _SHA256_PATTERN.fullmatch(toolpath.validation_receipt_sha256)
    ):
        raise ValueError("VALIDATED_GEOMETRY_RECEIPT_REQUIRED")
    if not isinstance(toolpath.moves, tuple) or not toolpath.moves:
        raise ValueError("TOOLPATH_MOVES_REQUIRED")
    if (
        not isinstance(toolpath.machine_bounds_mm, tuple)
        or len(toolpath.machine_bounds_mm) != 6
        or not all(_is_finite_number(value) for value in toolpath.machine_bounds_mm)
    ):
        raise ValueError("INVALID_MACHINE_BOUNDS")
    min_x, max_x, min_y, max_y, min_z, max_z = toolpath.machine_bounds_mm
    if min_x > max_x or min_y > max_y or min_z > max_z:
        raise ValueError("INVALID_MACHINE_BOUNDS")
    if (
        isinstance(toolpath.tool_number, bool)
        or not isinstance(toolpath.tool_number, int)
        or not 1 <= toolpath.tool_number <= 999
    ):
        raise ValueError("INVALID_TOOL_NUMBER")
    if (
        isinstance(toolpath.spindle_rpm, bool)
        or not isinstance(toolpath.spindle_rpm, int)
        or not 1 <= toolpath.spindle_rpm <= 100000
    ):
        raise ValueError("INVALID_SPINDLE_SPEED")
    if (
        not _is_finite_number(toolpath.max_feedrate_mm_min)
        or toolpath.max_feedrate_mm_min <= 0
    ):
        raise ValueError("INVALID_MAX_FEEDRATE")

    for move in toolpath.moves:
        if not isinstance(move, ToolpathMove) or move.motion not in {"rapid", "linear"}:
            raise ValueError("INVALID_TOOLPATH_MOVE")
        coordinates = (move.x_mm, move.y_mm, move.z_mm)
        if not all(_is_finite_number(value) for value in coordinates):
            raise ValueError("INVALID_TOOLPATH_COORDINATE")
        if not (
            min_x <= move.x_mm <= max_x
            and min_y <= move.y_mm <= max_y
            and min_z <= move.z_mm <= max_z
        ):
            raise ValueError("TOOLPATH_MOVE_OUTSIDE_MACHINE_BOUNDS")
        if move.motion == "linear":
            if (
                move.feedrate_mm_min is None
                or not _is_finite_number(move.feedrate_mm_min)
                or move.feedrate_mm_min <= 0
                or move.feedrate_mm_min > toolpath.max_feedrate_mm_min
            ):
                raise ValueError("INVALID_TOOLPATH_FEEDRATE")


def _number(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


def _move_words(move: ToolpathMove) -> str:
    return f"X{_number(move.x_mm)} Y{_number(move.y_mm)} Z{_number(move.z_mm)}"


def _iso_lines(toolpath: ValidatedToolpath, name: str, *, linuxcnc: bool) -> list[str]:
    lines = ["G21", "G17", "G90", "G94"]
    if linuxcnc:
        lines.extend((f"T{toolpath.tool_number} M6", f"S{toolpath.spindle_rpm} M3"))
    else:
        lines.append(f"S{toolpath.spindle_rpm} M3")
    for move in toolpath.moves:
        code = "G0" if move.motion == "rapid" else "G1"
        suffix = (
            "" if move.motion == "rapid" else f" F{_number(move.feedrate_mm_min or 0)}"
        )
        lines.append(f"{code} {_move_words(move)}{suffix}")
    lines.extend(("M5", "M30"))
    if linuxcnc:
        return ["%", f"({name})", *lines, "%"]
    return [f"({name})", *lines]


def _serialize(toolpath: ValidatedToolpath, postprocessor: str, name: str) -> str:
    if postprocessor == "grbl":
        lines = _iso_lines(toolpath, name, linuxcnc=False)
    elif postprocessor == "linuxcnc":
        lines = _iso_lines(toolpath, name, linuxcnc=True)
    elif postprocessor == "fanuc":
        lines = ["%", "O0001 (" + name.upper() + ")", "G21 G17 G90 G94", "G40 G49 G80"]
        lines.extend((f"T{toolpath.tool_number} M6", f"S{toolpath.spindle_rpm} M3"))
        for move in toolpath.moves:
            code = "G0" if move.motion == "rapid" else "G1"
            suffix = (
                ""
                if move.motion == "rapid"
                else f" F{_number(move.feedrate_mm_min or 0)}"
            )
            lines.append(f"{code} {_move_words(move)}{suffix}")
        lines.extend(("M5", "M30", "%"))
    else:
        min_x, max_x, min_y, max_y, min_z, max_z = toolpath.machine_bounds_mm
        lines = [
            f"BEGIN PGM {name.upper()} MM",
            f"BLK FORM 0.1 Z X{_number(min_x)} Y{_number(min_y)} Z{_number(min_z)}",
            f"BLK FORM 0.2 X{_number(max_x)} Y{_number(max_y)} Z{_number(max_z)}",
            f"TOOL CALL {toolpath.tool_number} Z S{toolpath.spindle_rpm}",
        ]
        for move in toolpath.moves:
            feed = (
                "FMAX"
                if move.motion == "rapid"
                else f"F{_number(move.feedrate_mm_min or 0)}"
            )
            lines.append(f"L {_move_words(move)} R0 {feed}")
        lines.extend(("M5", f"END PGM {name.upper()} MM"))
    return "\n".join(lines) + "\n"


def export_manufacturing_gcode(
    extents: tuple[float, float, float] | ValidatedToolpath,
    output_dir: Path | str,
    base_name: str = "part_manufacturing",
    postprocessor: str = "grbl",
) -> dict[str, str]:
    """Serialize a validated path; dimensions-only input remains fail-closed."""
    if not isinstance(extents, ValidatedToolpath):
        raise ValueError("MESH_REQUIRED_FOR_SAFE_TOOLPATH")
    if postprocessor not in _POSTPROCESSORS:
        raise ValueError("UNKNOWN_POSTPROCESSOR")
    if not _PROGRAM_NAME_PATTERN.fullmatch(base_name or ""):
        raise ValueError("INVALID_PROGRAM_NAME")
    _validate_toolpath(extents)

    suffix, _label = _POSTPROCESSORS[postprocessor]
    content = _serialize(extents, postprocessor, base_name)
    output_path = Path(output_dir) / f"{base_name}{suffix}"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="ascii", newline="\n")
    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return {"path": str(output_path), "postprocessor": postprocessor, "sha256": digest}
