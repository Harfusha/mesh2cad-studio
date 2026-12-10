import numpy as np

from scan2cad_recovery.vision_assistant import VisionDesignAssistant


def test_plane_nominal_offset_is_proposal_and_preserves_observed_value() -> None:
    source = {"type": "PLANE", "normal": [0.0, 0.0, 1.0], "offset_d": 1.23456}

    result = VisionDesignAssistant().infer_design_intent([source])[0]

    assert result["offset_d"] == source["offset_d"]
    assert result["observed_offset_d"] == source["offset_d"]
    assert result["nominal_offset_proposal_d"] == 1.235
    assert result["offset_proposal_source"] == "NUMERIC_ROUNDING_INFERENCE"
    assert result["requires_confirmation"] is True


def test_cylinder_axis_and_height_changes_require_confirmation() -> None:
    source = {
        "type": "CYLINDER", "axis": [0.70710678, 0.70710678, 0.0],
        "radius": 5.0, "height": 10.1,
    }

    result = VisionDesignAssistant().infer_design_intent([source])[0]

    assert result["axis"] == source["axis"]
    assert result["radius"] == source["radius"]
    assert result["height"] == source["height"]
    assert result["observed_height_mm"] == source["height"]
    assert result["nominal_height_proposal_mm"] == 10.0
    assert result["height_proposal_source"] == "NOMINAL_TABLE_INFERENCE"
    assert result["requires_confirmation"] is True


def test_degenerate_plane_normal_stays_explicitly_unresolved() -> None:
    result = VisionDesignAssistant().infer_design_intent([
        {"type": "PLANE", "normal": [0.0, 0.0, 0.0], "offset_d": 0.0},
        {"type": "PLANE", "normal": [np.nan, 0.0, 1.0], "offset_d": 0.0},
    ])

    assert [item["normal_status"] for item in result] == [
        "DEGENERATE_NORMAL", "DEGENERATE_NORMAL",
    ]
    assert all(item["nominal_axis_proposal"] is None for item in result)
    assert all(item["requires_confirmation"] is True for item in result)
