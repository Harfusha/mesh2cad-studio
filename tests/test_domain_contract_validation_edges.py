import math

import pytest
from pydantic import ValidationError

from scan2cad_recovery.contracts import (
    ApprovedBracket,
    ApprovedGeneralArbitrary,
    ApprovedParametricFamily,
    ApprovedPlate,
    ApprovedSleeve,
    Calibrate,
    DistanceReference,
    family_parameters_match,
    ReconstructionAssessment,
    RebuildPlate,
    SharedScaleCalibration,
    require_explicit_cad_ir,
    validate_bracket_dimensions,
    validate_sleeve_dimensions,
)

pytestmark = pytest.mark.unit


def test_geometry_family_parameter_contracts_reject_mismatched_shapes():
    shaft_steps = [{"radius": 4.0, "length": 20.0}]
    assert family_parameters_match("STEPPED_ROTARY_SHAFT", {"steps": shaft_steps}, cad_ir=True)
    assert family_parameters_match(
        "STEPPED_ROTARY_SHAFT",
        {"step_count": 1, "total_length": 20, "max_diameter": 8,
         "steps": shaft_steps, "profile_points": [[0, 0], [4, 20], [0, 20]]},
    )
    assert family_parameters_match(
        "CIRCULAR_FLANGE_BOLT_CIRCLE",
        {"outer_diameter": 80, "flange_thickness": 8, "bore_diameter": 20,
         "pcd": 60, "hole_count": 4, "hole_diameter": 6},
    )
    assert family_parameters_match(
        "SWEPT_PIPE_ELBOW",
        {"bend_radius": 50, "outer_diameter": 30, "inner_diameter": 24,
         "wall_thickness": 3, "angle_deg": 45},
    )
    assert not family_parameters_match("SWEPT_PIPE_ELBOW", {"length": 50})


def test_parametric_family_build_requires_explicit_family_confirmation():
    values = {
        "expected_revision": 2,
        "asset_id": "scan-1",
        "proposal_id": "proposal-1",
        "user_confirmed": True,
        "family": "SWEPT_PIPE_ELBOW",
    }
    assert ApprovedParametricFamily(**values).family == "SWEPT_PIPE_ELBOW"
    with pytest.raises(ValidationError):
        ApprovedParametricFamily(**{**values, "user_confirmed": False})
    with pytest.raises(ValidationError):
        ApprovedParametricFamily(**{**values, "family": "GENERAL_ARBITRARY"})


@pytest.mark.parametrize("payload", [
    None,
    [],
    {},
    {"cad_ir": []},
    {"cad_ir": {}},
    {"cad_ir": {"features": None}},
    {"cad_ir": {"features": []}},
])
def test_general_arbitrary_requires_a_nonempty_feature_graph(payload):
    with pytest.raises(ValueError, match="GENERAL_ARBITRARY_REQUIRES_EXPLICIT_CAD_IR"):
        require_explicit_cad_ir(payload)


def test_general_arbitrary_returns_the_explicit_feature_graph():
    cad_ir = {"features": [{"type": "box", "id": "feature-1"}]}
    assert require_explicit_cad_ir({"cad_ir": cad_ir}) is cad_ir


def _assessment(**changes):
    values = {
        "artifact_kind": "BREP_SOLID",
        "transport_status": "STEP_ROUNDTRIP_VALID",
        "geometry_status": "VALID_BREP",
        "validation_status": "VALID",
        "solid_count": 1,
        "volume_mm3": 1.0,
        "source_asset_id": "scan-1",
        "source_sha256": "a" * 64,
        "candidate_id": "candidate-1",
        "candidate_sha256": "b" * 64,
    }
    return {**values, **changes}


@pytest.mark.parametrize(("changes", "error"), [
    ({"solid_count": 0}, "VALID_BREP_REQUIRES_POSITIVE_SOLID_METRICS"),
    ({"geometry_status": "OPEN_SURFACE", "artifact_kind": "BREP_SOLID",
      "validation_status": "REVIEW_REQUIRED", "solid_count": 0, "volume_mm3": 0},
     "OPEN_SURFACE_CANNOT_BE_SOLID"),
    ({"geometry_status": "OPEN_SURFACE", "artifact_kind": "OPEN_SURFACE_STEP",
      "validation_status": "REVIEW_REQUIRED", "solid_count": 0, "volume_mm3": 0.5},
     "OPEN_SURFACE_VOLUME_MUST_BE_ZERO_OR_UNKNOWN"),
    ({"geometry_status": "FAILED", "validation_status": "INVALID", "user_confirmed": True},
     "ONLY_VALID_BREP_CANDIDATE_CAN_BE_CONFIRMED"),
])
def test_reconstruction_assessment_rejects_conflicting_geometry_states(changes, error):
    with pytest.raises(ValidationError, match=error):
        ReconstructionAssessment(**_assessment(**changes))


def test_shared_scale_contract_rejects_duplicate_scan_targets():
    values = {
        "expected_revision": 2,
        "source_asset_id": "scan-1",
        "target_asset_ids": ["scan-2", "scan-3"],
        "user_confirmed": True,
        "confirmation_method": "USER_CONFIRMED_SAME_SCALE_AS",
    }
    assert SharedScaleCalibration(**values).target_asset_ids == ["scan-2", "scan-3"]

    with pytest.raises(ValidationError, match="DUPLICATE_SHARED_SCALE_TARGET"):
        SharedScaleCalibration(**{**values, "target_asset_ids": ["scan-2", "scan-2"]})


def test_plate_rebuild_rejects_unknown_parameters_and_unlock_names():
    values = {
        "expected_revision": 1, "user_confirmed": True,
        "changes": {"length": 12}, "unlock_parameters": ["length"],
    }
    assert RebuildPlate(**values).changes == {"length": 12.0}

    with pytest.raises(ValidationError, match="UNKNOWN_CAD_PARAMETER"):
        RebuildPlate(**{**values, "changes": {"unknown": 12}})
    with pytest.raises(ValidationError, match="INVALID_UNLOCK_LIST"):
        RebuildPlate(**{**values, "unlock_parameters": ["length", "length"]})
    with pytest.raises(ValidationError, match="INVALID_UNLOCK_LIST"):
        RebuildPlate(**{**values, "unlock_parameters": ["unknown"]})
    with pytest.raises(ValidationError, match="INVALID_CAD_PARAMETER"):
        RebuildPlate(**{**values, "changes": {"length": 0}})


def test_sleeve_dimension_validator_covers_each_rejection_reason():
    valid = {"outer_radius": 3.0, "bore_radius": 2.0, "height": 10.0}
    validate_sleeve_dimensions(valid)

    cases = [
        ({"outer_radius": 3.0}, "SLEEVE_PARAMETERS_MISMATCH"),
        ({**valid, "height": True}, "INVALID_SLEEVE_PARAMETER"),
        ({**valid, "outer_radius": 2.4}, "INVALID_SLEEVE_WALL"),
        ({**valid, "height": 0.1}, "INVALID_SLEEVE_HEIGHT"),
    ]
    for values, error in cases:
        with pytest.raises(ValueError, match=error):
            validate_sleeve_dimensions(values)


def test_bracket_dimension_validator_covers_each_rejection_reason():
    valid = {
        "arm_length_x": 30.0, "arm_length_z": 40.0, "width": 20.0,
        "thickness": 4.0, "hole_diameter": 8.0,
    }
    validate_bracket_dimensions(valid)

    cases = [
        ({"arm_length_x": 30.0}, "BRACKET_PARAMETERS_MISMATCH"),
        ({**valid, "width": True}, "INVALID_BRACKET_PARAMETER"),
        ({**valid, "thickness": 30.0}, "INVALID_BRACKET_THICKNESS"),
        ({**valid, "hole_diameter": 20.0}, "INVALID_BRACKET_HOLE"),
    ]
    for values, error in cases:
        with pytest.raises(ValueError, match=error):
            validate_bracket_dimensions(values)


def test_numeric_field_validators_reject_non_finite_values_and_allow_optional_none():
    validators = (
        Calibrate.finite,
        ApprovedPlate.finite,
        ApprovedSleeve.finite,
        ApprovedBracket.finite,
        ApprovedGeneralArbitrary.finite,
        DistanceReference.valid_distance,
    )
    for validator in validators:
        with pytest.raises(ValueError):
            validator(math.inf)
        assert validator(1.0) == 1.0

    assert Calibrate.finite_uncertainty(None) is None
    with pytest.raises(ValueError):
        Calibrate.finite_uncertainty(math.nan)
