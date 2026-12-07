"""Quality status must distinguish STEP transfer from a complete solid."""

from __future__ import annotations

import unittest
import ast
from pathlib import Path
from pydantic import ValidationError

from scan2cad_recovery.contracts import (
    ApprovedGeneralArbitrary,
    Calibrate,
    ConfirmCandidate,
    ConfirmFrame,
    ReconstructionAssessment,
)
from scan2cad_recovery.result_quality import (
    build_reconstruction_assessment,
    build_reconstruction_assessment_from_validation,
    classify_reconstruction_result,
    confirm_reconstruction_assessment,
    source_validation_summary,
)
import pytest
pytestmark = pytest.mark.unit


class ReconstructionResultQualityTests(unittest.TestCase):
    def test_domain_contracts_reject_fractional_counts_nonfinite_values_and_bad_units(self):
        general = ApprovedGeneralArbitrary(
            expected_revision=1,
            asset_id="asset-1",
            proposal_id="proposal-1",
            user_confirmed=True,
            bbox_x=12.0,
            bbox_y=8.0,
            bbox_z=4.0,
            point_count=1000,
        )
        self.assertEqual(general.point_count, 1000)
        with self.assertRaises(ValidationError):
            ApprovedGeneralArbitrary(
                expected_revision=1,
                asset_id="asset-1",
                proposal_id="proposal-1",
                user_confirmed=True,
                bbox_x=12.0,
                bbox_y=8.0,
                bbox_z=4.0,
                point_count=1000.5,
            )

        calibration = {
            "expected_revision": 1,
            "asset_id": "asset-1",
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "measured-reference",
            "user_confirmed": True,
            "source_coordinate_unit": "mm",
            "calibration_uncertainty_mm": 0.2,
        }
        self.assertEqual(Calibrate(**calibration).source_coordinate_unit, "mm")
        for changes in (
            {"scale_mm_per_source_unit": float("inf")},
            {"calibration_uncertainty_mm": float("nan")},
            {"source_coordinate_unit": "yards"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                Calibrate(**{**calibration, **changes})

        frame = {
            "expected_revision": 1,
            "asset_id": "asset-1",
            "rotation_deg": [0.0, 0.0, 0.0],
            "translation_mm": [0.0, 0.0, 0.0],
            "reference_id": "measured-frame",
            "user_confirmed": True,
        }
        self.assertEqual(ConfirmFrame(**frame).translation_mm, [0.0, 0.0, 0.0])
        with self.assertRaises(ValidationError):
            ConfirmFrame(**{**frame, "translation_mm": [0.0, float("nan"), 0.0]})

        assessment = {
            "artifact_kind": "RAW_SCAN",
            "transport_status": "NOT_CHECKED",
            "geometry_status": "INSUFFICIENT_DATA",
            "validation_status": "INSUFFICIENT_DATA",
            "solid_count": 0,
            "volume_mm3": None,
            "source_asset_id": "asset-1",
            "source_sha256": "a" * 64,
            "candidate_id": "candidate-1",
            "candidate_sha256": "b" * 64,
        }
        self.assertEqual(ReconstructionAssessment(**assessment).source_asset_id, "asset-1")
        for changes in (
            {"source_sha256": "not-a-sha"},
            {"candidate_sha256": "not-a-sha"},
            {"source_asset_id": ""},
            {"volume_mm3": float("inf")},
        ):
            with self.subTest(assessment_changes=changes), self.assertRaises(ValidationError):
                ReconstructionAssessment(**{**assessment, **changes})

    def test_artifact_kind_contract_is_versioned_and_accepts_all_declared_kinds(self):
        artifact_kinds = (
            "RAW_SCAN",
            "ALIGNED_OBSERVATIONS",
            "MESH_PREVIEW",
            "OPEN_SURFACE_STEP",
            "CLOSED_TESSELLATED_STEP",
            "BREP_SOLID",
            "PARAMETRIC_CAD",
        )
        base = {
            "schema_version": 1,
            "transport_status": "NOT_CHECKED",
            "geometry_status": "INSUFFICIENT_DATA",
            "validation_status": "INSUFFICIENT_DATA",
            "solid_count": 0,
            "volume_mm3": None,
            "source_asset_id": "asset-1",
            "source_sha256": "a" * 64,
            "candidate_id": "candidate-1",
            "candidate_sha256": "b" * 64,
            "user_confirmed": False,
        }

        for artifact_kind in artifact_kinds:
            with self.subTest(artifact_kind=artifact_kind):
                assessment = ReconstructionAssessment.model_validate(
                    {**base, "artifact_kind": artifact_kind}
                )
                self.assertEqual(assessment.schema_version, 1)
                self.assertEqual(assessment.artifact_kind, artifact_kind)

    def test_artifact_kind_contract_rejects_unknown_kinds_and_schema_versions(self):
        base = {
            "artifact_kind": "MESH_PREVIEW",
            "transport_status": "NOT_CHECKED",
            "geometry_status": "INSUFFICIENT_DATA",
            "validation_status": "INSUFFICIENT_DATA",
            "solid_count": 0,
            "source_asset_id": "asset-1",
            "source_sha256": "a" * 64,
            "candidate_id": "candidate-1",
            "candidate_sha256": "b" * 64,
        }

        with self.assertRaises(ValidationError):
            ReconstructionAssessment.model_validate({**base, "artifact_kind": "UNKNOWN"})
        with self.assertRaises(ValidationError):
            ReconstructionAssessment.model_validate({**base, "schema_version": 2})
        with self.assertRaises(ValidationError):
            ReconstructionAssessment.model_validate(
                {**base, "artifact_kind": "MESH_PREVIEW", "geometry_status": "VALID_BREP",
                 "transport_status": "STEP_ROUNDTRIP_VALID", "solid_count": 1,
                 "volume_mm3": 42.0, "validation_status": "VALID"}
            )

    def test_api_candidate_path_uses_the_shared_validation_builder(self):
        api_path = Path(__file__).resolve().parents[1] / "scan2cad_recovery" / "api.py"
        api_tree = ast.parse(api_path.read_text(encoding="utf-8"))
        called_names = {
            node.func.id
            for node in ast.walk(api_tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }

        self.assertIn("build_reconstruction_assessment_from_validation", called_names)
        self.assertNotIn("build_reconstruction_assessment", called_names)

    def test_api_and_mcp_candidate_validation_share_one_assessment_response(self):
        root = Path(__file__).resolve().parents[1]
        routes = (
            (root / "scan2cad_recovery" / "api.py", "candidate_validate"),
            (root / "scan2cad_recovery" / "mcp_server.py", "cad_validate"),
        )
        for path, function_name in routes:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            function = next(
                node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == function_name
            )
            called_names = {
                node.func.id
                for node in ast.walk(function)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(route=function_name):
                self.assertIn("candidate_validation_response", called_names)

    def test_api_and_mcp_confirmation_share_one_candidate_mutation(self):
        root = Path(__file__).resolve().parents[1]
        routes = (
            (root / "scan2cad_recovery" / "api.py", "candidate_confirm"),
            (root / "scan2cad_recovery" / "mcp_server.py", "cad_confirm"),
        )
        for path, function_name in routes:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            function = next(
                node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == function_name
            )
            called_names = {
                node.func.id
                for node in ast.walk(function)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(route=function_name):
                self.assertIn("confirm_candidate", called_names)

    def test_candidate_confirmation_ui_sends_revision_and_exact_hash(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "web" / "app.ts").read_text(encoding="utf-8")
        confirmation = (root / "web" / "app" / "candidate-confirmation.mts").read_text(encoding="utf-8")
        review = (root / "web" / "app" / "candidate-review.mts").read_text(encoding="utf-8")
        self.assertIn("createCandidateConfirmation", source)
        self.assertIn("/cad/candidates/${candidate.candidate_id}/confirm", confirmation)
        self.assertIn("candidate_sha256: hash", confirmation)
        self.assertIn("expected_revision: deps.revision()", confirmation)
        self.assertIn("$('candidate-confirm')", source)
        self.assertIn("`${path}/validate`", review)
        self.assertIn("document['result_assessment'] = record(validation['result_assessment'])", review)
        self.assertIn("candidate.result_assessment = resultAssessment", confirmation)
        self.assertIn("deps.renderCandidate(candidate);", confirmation)

    def test_confirmation_contract_requires_current_revision_and_sha256(self):
        body = ConfirmCandidate(expected_revision=7, candidate_sha256="a" * 64)
        self.assertEqual(body.expected_revision, 7)
        with self.assertRaises(ValidationError):
            ConfirmCandidate(expected_revision=7, candidate_sha256="not-a-sha")

    def test_saved_candidate_ui_prefers_live_assessment_when_present(self):
        ui_path = Path(__file__).resolve().parents[1] / "web" / "app" / "candidate-review.mts"
        source = ui_path.read_text(encoding="utf-8")

        self.assertIn("document['result_assessment'] = record(validation['result_assessment'])", source)

    def test_candidate_ui_keeps_geometry_validation_and_approval_states_distinct(self):
        ui_path = Path(__file__).resolve().parents[1] / "web" / "app" / "candidate-result.mts"
        source = ui_path.read_text(encoding="utf-8")

        geometry_start = source.index("const geometryLabel")
        validation_start = source.index("const validationLabel", geometry_start)
        approval_start = source.index("const approvalLabel", validation_start)
        for status in (
            "VALID_BREP", "OPEN_SURFACE", "INSUFFICIENT_DATA", "AMBIGUOUS",
            "FAILED", "REVIEW_REQUIRED",
        ):
            with self.subTest(geometry_status=status):
                self.assertIn(status, source[geometry_start:validation_start])
        for status in ("VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"):
            with self.subTest(validation_status=status):
                self.assertIn(status, source[validation_start:approval_start])

        self.assertIn(
            "assessment?.['geometry_status'] === 'VALID_BREP'\n    && assessment['validation_status'] === 'VALID'\n    && assessment['transport_status'] === 'STEP_ROUNDTRIP_VALID'",
            source,
        )
        self.assertIn("app.renderCandidate.cannot.be.approved.as.a.brep.solid", source)

    def test_validation_builder_rejects_legacy_or_duplicate_validation_fields(self):
        with self.assertRaisesRegex(ValueError, "NONCANONICAL_CANDIDATE_VALIDATION"):
            build_reconstruction_assessment_from_validation(
            {
                "step_roundtrip_valid": False,
                "step_roundtrip": True,
                "brep_valid": True,
                "solids": 1,
                "volume_mm3": 42.0,
            },
            source_asset_id="asset-1",
            source_sha256="a" * 64,
            candidate_id="candidate-1",
            candidate_sha256="b" * 64,
        )

        identity = {
            "source_asset_id": "asset-1", "source_sha256": "a" * 64,
            "candidate_id": "candidate-1", "candidate_sha256": "b" * 64,
        }
        for legacy in ("step_roundtrip", "solids", "solids_count"):
            with self.subTest(legacy=legacy), self.assertRaisesRegex(
                ValueError, "NONCANONICAL_CANDIDATE_VALIDATION"
            ):
                build_reconstruction_assessment_from_validation(
                    {"step_roundtrip_valid": True, "solid_count": 1, legacy: 1}, **identity
                )

    def test_candidate_assessment_is_hash_bound_and_unapproved(self):
        assessment = build_reconstruction_assessment(
            "SOLID_WATERTIGHT",
            True,
            solid_count=1,
            volume_mm3=42.0,
            source_asset_id="asset-1",
            source_sha256="a" * 64,
            candidate_id="candidate-1",
            candidate_sha256="b" * 64,
            validation_status="INSUFFICIENT_DATA",
        )

        self.assertEqual(assessment["artifact_kind"], "BREP_SOLID")
        self.assertEqual(assessment["geometry_status"], "VALID_BREP")
        self.assertEqual(assessment["validation_status"], "INSUFFICIENT_DATA")
        self.assertEqual(assessment["transport_status"], "STEP_ROUNDTRIP_VALID")
        self.assertEqual(assessment["candidate_sha256"], "b" * 64)
        self.assertFalse(assessment["user_confirmed"])

    def test_open_surface_assessment_stays_review_only(self):
        assessment = build_reconstruction_assessment(
            "OPEN_SURFACE",
            True,
            solid_count=0,
            volume_mm3=0.0,
            source_asset_id="asset-1",
            source_sha256="a" * 64,
            candidate_id="candidate-1",
            candidate_sha256="b" * 64,
            validation_status="INSUFFICIENT_DATA",
        )

        self.assertEqual(assessment["artifact_kind"], "OPEN_SURFACE_STEP")
        self.assertEqual(assessment["geometry_status"], "OPEN_SURFACE")
        self.assertEqual(assessment["validation_status"], "INSUFFICIENT_DATA")
        self.assertFalse(assessment["user_confirmed"])

    def test_conflicting_solid_count_and_volume_assessment_fails(self):
        assessment = build_reconstruction_assessment(
            "SOLID_WATERTIGHT",
            True,
            solid_count=0,
            volume_mm3=42.0,
            source_asset_id="asset-1",
            source_sha256="a" * 64,
            candidate_id="candidate-1",
            candidate_sha256="b" * 64,
        )

        self.assertEqual(assessment["geometry_status"], "FAILED")
        self.assertEqual(assessment["validation_status"], "INVALID")
        self.assertEqual(assessment["solid_count"], 0)
        self.assertEqual(assessment["volume_mm3"], 42.0)

    def test_non_valid_geometry_cannot_claim_valid_validation(self):
        base = {
            "artifact_kind": "MESH_PREVIEW",
            "transport_status": "STEP_ROUNDTRIP_VALID",
            "geometry_status": "FAILED",
            "validation_status": "VALID",
            "solid_count": 0,
            "volume_mm3": None,
            "source_asset_id": "asset-1",
            "source_sha256": "a" * 64,
            "candidate_id": "candidate-1",
            "candidate_sha256": "b" * 64,
        }
        for geometry_status in ("FAILED", "INSUFFICIENT_DATA", "AMBIGUOUS", "REVIEW_REQUIRED", "OPEN_SURFACE"):
            with self.subTest(geometry_status=geometry_status), self.assertRaises(ValidationError):
                ReconstructionAssessment.model_validate({**base, "geometry_status": geometry_status})

    def test_confirmation_requires_valid_brep_and_validation(self):
        payload = {
            "artifact_kind": "BREP_SOLID",
            "transport_status": "STEP_ROUNDTRIP_VALID",
            "geometry_status": "VALID_BREP",
            "validation_status": "INSUFFICIENT_DATA",
            "solid_count": 1,
            "volume_mm3": 42.0,
            "source_asset_id": "asset-1",
            "source_sha256": "a" * 64,
            "candidate_id": "candidate-1",
            "candidate_sha256": "b" * 64,
            "user_confirmed": True,
        }
        with self.assertRaises(ValidationError):
            ReconstructionAssessment.model_validate(payload)

    def test_valid_watertight_solid_is_success(self):
        self.assertEqual(
            classify_reconstruction_result("SOLID_WATERTIGHT", True, solid_count=1, volume_mm3=42.0),
            {"status": "SUCCESS", "validation_status": "VALID", "reason": "VALID_BREP"},
        )

    def test_valid_multi_solid_compound_can_be_success(self):
        self.assertEqual(
            classify_reconstruction_result("SOLID_WATERTIGHT", True, solid_count=2, volume_mm3=84.0),
            {"status": "SUCCESS", "validation_status": "VALID", "reason": "VALID_BREP"},
        )

    def test_open_surface_with_valid_step_remains_review_only(self):
        self.assertEqual(
            classify_reconstruction_result("OPEN_SURFACE", True, solid_count=0, volume_mm3=0.0),
            {"status": "OPEN_SURFACE", "validation_status": "INSUFFICIENT_DATA", "reason": "OPEN_SURFACE"},
        )

    def test_failed_step_roundtrip_is_invalid_even_for_open_surface(self):
        self.assertEqual(
            classify_reconstruction_result("OPEN_SURFACE", False, solid_count=0, volume_mm3=0.0),
            {"status": "INVALID_GEOMETRY", "validation_status": "INVALID", "reason": "STEP_ROUNDTRIP_FAILED"},
        )

    def test_invalid_or_unknown_topology_is_never_success(self):
        for solid_status in ("INVALID_GEOMETRY", "UNKNOWN"):
            with self.subTest(solid_status=solid_status):
                self.assertEqual(
                    classify_reconstruction_result(solid_status, True, solid_count=0, volume_mm3=0.0),
                    {"status": "INVALID_GEOMETRY", "validation_status": "INVALID", "reason": "UNKNOWN_SOLID_STATUS"},
                )

    def test_conflicting_solid_count_and_volume_never_validate(self):
        cases = (
            ("SOLID_WATERTIGHT", 0, 42.0),
            ("SOLID_WATERTIGHT", 1, 0.0),
            ("SOLID_WATERTIGHT", 1, None),
            ("OPEN_SURFACE", 1, 42.0),
            ("OPEN_SURFACE", 0, 42.0),
        )
        for solid_status, solid_count, volume_mm3 in cases:
            with self.subTest(solid_status=solid_status, solid_count=solid_count, volume_mm3=volume_mm3):
                self.assertEqual(
                    classify_reconstruction_result(
                        solid_status, True, solid_count=solid_count, volume_mm3=volume_mm3
                    ),
                    {
                        "status": "INVALID_GEOMETRY",
                        "validation_status": "INVALID",
                        "reason": "SOLID_COUNT_VOLUME_CONFLICT",
                    },
                )

    def test_invalid_solid_metrics_never_validate(self):
        for solid_count, volume_mm3 in ((-1, 2.0), (True, 2.0), (1, float("nan")), (1, float("inf"))):
            with self.subTest(solid_count=solid_count, volume_mm3=volume_mm3):
                self.assertEqual(
                    classify_reconstruction_result(
                        "SOLID_WATERTIGHT", True, solid_count=solid_count, volume_mm3=volume_mm3
                    ),
                    {"status": "INVALID_GEOMETRY", "validation_status": "INVALID", "reason": "INVALID_SOLID_METRICS"},
                )

    def test_review_fallback_keeps_original_geometry_failure_visible(self):
        self.assertEqual(
            source_validation_summary({
                "status": "INVALID_GEOMETRY",
                "validation_status": "INVALID",
                "validation_reason": "SOLID_COUNT_VOLUME_CONFLICT",
            }),
            {
                "status": "INVALID_GEOMETRY",
                "validation_status": "INVALID",
                "reason": "SOLID_COUNT_VOLUME_CONFLICT",
            },
        )
        self.assertIsNone(source_validation_summary({"status": "SUCCESS"}))

    def test_mcp_validator_schema_maps_valid_open_surface_step_truthfully(self):
        assessment = build_reconstruction_assessment_from_validation(
            {
                "status": "OPEN_SURFACE",
                "surface_representation": "OPEN_SURFACE",
                "brep_valid": False,
                "step_roundtrip_valid": True,
                "solid_count": 0,
                "volume_mm3": None,
            },
            source_asset_id="asset-1",
            source_sha256="a" * 64,
            candidate_id="candidate-1",
            candidate_sha256="b" * 64,
        )

        self.assertEqual(assessment["geometry_status"], "OPEN_SURFACE")
        self.assertEqual(assessment["artifact_kind"], "OPEN_SURFACE_STEP")
        self.assertEqual(assessment["transport_status"], "STEP_ROUNDTRIP_VALID")
        self.assertEqual(assessment["validation_status"], "INSUFFICIENT_DATA")


def test_classification_rejects_bad_state_types_and_distinguishes_unverified_roundtrip():
    with pytest.raises(ValueError, match="INVALID_RECONSTRUCTION_RESULT_STATE"):
        classify_reconstruction_result(None, None, solid_count=0, volume_mm3=None)
    with pytest.raises(ValueError, match="INVALID_RECONSTRUCTION_RESULT_STATE"):
        classify_reconstruction_result("SOLID_WATERTIGHT", 1, solid_count=1, volume_mm3=1)

    open_surface = classify_reconstruction_result(
        "OPEN_SURFACE", None, solid_count=0, volume_mm3=None,
    )
    assert open_surface["reason"] == "STEP_ROUNDTRIP_UNVERIFIED"
    solid = classify_reconstruction_result(
        "SOLID_WATERTIGHT", None, solid_count=1, volume_mm3=1.0,
    )
    assert solid["reason"] == "STEP_ROUNDTRIP_UNVERIFIED"


def test_validation_builder_requires_canonical_mapping_fields():
    identity = {
        "source_asset_id": "asset-1", "source_sha256": "a" * 64,
        "candidate_id": "candidate-1", "candidate_sha256": "b" * 64,
    }
    with pytest.raises(ValueError, match="INVALID_CANDIDATE_VALIDATION"):
        build_reconstruction_assessment_from_validation(None, **identity)

    assessment = build_reconstruction_assessment_from_validation(
        {"step_roundtrip_valid": True, "brep_valid": True, "solid_count": 1,
         "volume_mm3": 42.0, "validation_status": "VALID"}, **identity
    )
    assert assessment["geometry_status"] == "VALID_BREP"
    assert assessment["solid_count"] == 1
    for legacy in ("step_roundtrip", "solids", "solids_count"):
        with pytest.raises(ValueError, match="NONCANONICAL_CANDIDATE_VALIDATION"):
            build_reconstruction_assessment_from_validation(
                {"step_roundtrip_valid": True, "solid_count": 1, legacy: 1}, **identity
            )


@pytest.mark.parametrize(
    ("section_status", "expected_validation_status"),
    [("INVALID", "INVALID"), ("NOT_ASSESSED", "REVIEW_REQUIRED")],
)
def test_open_surface_assessment_propagates_section_validation(
    section_status, expected_validation_status,
):
    assessment = build_reconstruction_assessment_from_validation(
        {
            "status": "OPEN_SURFACE",
            "step_roundtrip_valid": True,
            "solid_count": 0,
            "section_validation": {
                "status": section_status,
                "certified": False,
                "review_only": True,
            },
        },
        source_asset_id="asset-1", source_sha256="a" * 64,
        candidate_id="candidate-1", candidate_sha256="b" * 64,
    )

    assert assessment["validation_status"] == expected_validation_status
    assert assessment["user_confirmed"] is False


def test_confirmation_rejects_non_mapping_assessment():
    with pytest.raises(ValueError, match="INVALID_RECONSTRUCTION_ASSESSMENT"):
        confirm_reconstruction_assessment(None)


def test_confirmation_marks_only_a_valid_hash_bound_assessment():
    assessment = build_reconstruction_assessment(
        "SOLID_WATERTIGHT", True, solid_count=1, volume_mm3=42.0,
        source_asset_id="asset-1", source_sha256="a" * 64,
        candidate_id="candidate-1", candidate_sha256="b" * 64,
        validation_status="VALID",
    )

    assert confirm_reconstruction_assessment(assessment)["user_confirmed"] is True


if __name__ == "__main__":
    unittest.main()
