from scan2cad_recovery.scale_metadata import detect_declared_units, reference_is_estimated
import pytest
pytestmark = pytest.mark.unit


def test_estimated_reference_language_is_never_physical_calibration():
    assert reference_is_estimated("user-stated-approximate-overall-dimensions-138x58x11-mm")
    assert reference_is_estimated("odhad rozměru z fotografie")
    assert not reference_is_estimated("průměr změřený posuvným měřítkem 8 mm")


def test_detects_explicit_units_from_ply_header():
    data = (
        b"ply\nformat binary_little_endian 1.0\ncomment units: millimeters\n"
        b"element vertex 1\nproperty float x\nproperty float y\nproperty float z\n"
        b"end_header\n"
    ) + b"\x00\x00\x80?\x00\x00\x00@\x00\x00@@"

    assert detect_declared_units(data, "ply") == {
        "unit": "mm",
        "scale_mm_per_source_unit": 1.0,
        "declaration": "comment units: millimeters",
        "source": "PLY header",
    }


def test_detects_explicit_units_from_obj_leading_comment():
    data = b"# units = inches\nv 0 0 0\nv 1 0 0\n"

    result = detect_declared_units(data, "obj")

    assert result is not None
    assert result["unit"] == "in"
    assert result["scale_mm_per_source_unit"] == 25.4
    assert result["source"] == "OBJ header"


def test_does_not_guess_units_from_geometry_or_prose():
    assert detect_declared_units(b"ply\ncomment scanned in mm\nend_header\n", "ply") is None
    assert detect_declared_units(b"# model designed in mm\nv 0 0 0\n", "obj") is None
    assert detect_declared_units(b"solid units mm\n", "stl") is None


def test_conflicting_header_declarations_remain_unknown():
    data = b"ply\ncomment units: mm\ncomment units: inches\nend_header\n"

    assert detect_declared_units(data, "ply") is None


def test_obj_unit_comments_after_geometry_are_not_trusted():
    data = b"v 0 0 0\n# units: mm\n"

    assert detect_declared_units(data, "obj") is None
