import pytest

from scan2cad_recovery.model_manager import CadIrGenerator
pytestmark = pytest.mark.unit


def test_generator_rejects_unknown_family_instead_of_substituting_plate():
    with pytest.raises(ValueError, match="UNSUPPORTED_CAD_FAMILY: UNKNOWN"):
        CadIrGenerator.generate_ir("UNKNOWN", {})


@pytest.mark.parametrize("family", ["PLATE_FOUR_HOLES", "FOUR_HOLE_PLATE"])
def test_generator_keeps_stable_feature_ids_for_supported_plate_families(family):
    parameters = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 6.0,
        "hole_diameter": 5.0,
        "pitch_x": 50.0,
        "pitch_y": 24.0,
    }

    first = CadIrGenerator.generate_ir(family, parameters)
    second = CadIrGenerator.generate_ir(family, parameters)

    assert [feature["id"] for feature in first["features"]] == ["base", "holes"]
    assert first == second


def test_angle_bracket_generator_emits_compilable_l_profile_and_hole_graph():
    parameters = {
        "arm_length_x": 40.0,
        "arm_length_z": 30.0,
        "thickness": 4.0,
        "width": 12.0,
        "hole_diameter": 5.0,
    }

    ir = CadIrGenerator.generate_ir("ANGLE_BRACKET_L", parameters)
    profile, horizontal_holes, vertical_holes = ir["features"]

    assert profile == {
        "id": "l_profile",
        "operation": "EXTRUDED_PROFILE",
        "parameters": {
            "points": [[0.0, 0.0], [40.0, 0.0], [40.0, 4.0], [4.0, 4.0], [4.0, 30.0], [0.0, 30.0]],
            "height": "width",
        },
    }
    assert horizontal_holes == {
        "id": "horizontal_arm_holes",
        "operation": "HOLE_PATTERN",
        "depends_on": ["l_profile"],
        "target": "l_profile",
        "diameter": "hole_diameter",
        "points": [[20.0, 0.0]],
        "workplane": {
            "origin": [0.0, 4.0, 6.0],
            "x_direction": [1.0, 0.0, 0.0],
            "normal": [0.0, 1.0, 0.0],
        },
        "depth_mode": "THROUGH",
    }
    assert vertical_holes == {
        "id": "vertical_arm_holes",
        "operation": "HOLE_PATTERN",
        "depends_on": ["horizontal_arm_holes"],
        "target": "horizontal_arm_holes",
        "diameter": "hole_diameter",
        "points": [[15.0, 0.0]],
        "workplane": {
            "origin": [0.0, 0.0, 6.0],
            "x_direction": [0.0, 1.0, 0.0],
            "normal": [-1.0, 0.0, 0.0],
        },
        "depth_mode": "THROUGH",
    }
    assert ir["result_feature_id"] == "vertical_arm_holes"
