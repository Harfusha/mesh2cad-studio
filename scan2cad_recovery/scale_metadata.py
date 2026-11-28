"""Conservative physical-unit detection from explicit scan header declarations."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path


_HEADER_LIMIT = 65_536
_UNIT_ALIASES = {
    "mm": ("mm", 1.0),
    "millimeter": ("mm", 1.0),
    "millimeters": ("mm", 1.0),
    "millimetre": ("mm", 1.0),
    "millimetres": ("mm", 1.0),
    "cm": ("cm", 10.0),
    "centimeter": ("cm", 10.0),
    "centimeters": ("cm", 10.0),
    "centimetre": ("cm", 10.0),
    "centimetres": ("cm", 10.0),
    "m": ("m", 1000.0),
    "meter": ("m", 1000.0),
    "meters": ("m", 1000.0),
    "metre": ("m", 1000.0),
    "metres": ("m", 1000.0),
    "in": ("in", 25.4),
    "inch": ("in", 25.4),
    "inches": ("in", 25.4),
}
_DECLARATION = re.compile(
    r"^(?:length[ _-]*)?units?\s*(?::|=|\s)\s*([a-z]+)\s*$",
    re.IGNORECASE,
)
_ESTIMATE_WORDS = re.compile(
    r"\b(?:approx\w*|estimate\w*|odhad\w*|pribliz\w*|cca)\b", re.IGNORECASE
)


def reference_is_estimated(reference: str) -> bool:
    """Detect explicit estimate language that must not be stored as calibration."""
    normalized = unicodedata.normalize("NFKD", reference.casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return bool(_ESTIMATE_WORDS.search(normalized))


def detect_declared_units(data: bytes, kind: str) -> dict[str, str | float] | None:
    """Return a scale only for one unambiguous, explicit PLY/OBJ header declaration.

    Geometry dimensions and arbitrary STL headers are never used to guess units.
    """
    kind = kind.lower().lstrip(".")
    if kind not in {"ply", "obj"} or not data:
        return None

    header = data[:_HEADER_LIMIT].decode("utf-8", errors="ignore")
    declarations: list[tuple[str, str]] = []
    for line in header.splitlines():
        stripped = line.strip()
        if kind == "ply":
            if stripped.lower() == "end_header":
                break
            if not stripped.lower().startswith("comment "):
                continue
            statement = stripped[len("comment ") :].strip()
            source = "PLY header"
        else:
            if not stripped:
                continue
            if not stripped.startswith("#"):
                break
            statement = stripped[1:].strip()
            source = "OBJ header"

        match = _DECLARATION.fullmatch(statement)
        if not match:
            continue
        alias = match.group(1).lower()
        resolved = _UNIT_ALIASES.get(alias)
        if resolved:
            declarations.append((resolved[0], stripped))

    if not declarations or len({unit for unit, _ in declarations}) != 1:
        return None

    unit, declaration = declarations[0]
    _, scale = _UNIT_ALIASES[
        next(alias for alias, resolved in _UNIT_ALIASES.items() if resolved[0] == unit)
    ]
    return {
        "unit": unit,
        "scale_mm_per_source_unit": scale,
        "declaration": declaration,
        "source": source,
    }


def detect_declared_units_file(path: Path, kind: str) -> dict[str, str | float] | None:
    """Inspect only the bounded header needed for explicit unit declarations."""
    if kind.lower().lstrip(".") not in {"ply", "obj"}:
        return None
    with path.open("rb") as source:
        header = source.read(_HEADER_LIMIT)
    return detect_declared_units(header, kind)
