"""Consistent status mapping for reconstructed geometry and STEP transfer."""

from __future__ import annotations

import math
from typing import Any, Literal, Mapping, TypedDict, cast

from .contracts import ReconstructionAssessment, ReconstructionAssessmentPayload


class ReconstructionQuality(TypedDict):
    status: Literal["SUCCESS", "OPEN_SURFACE", "INVALID_GEOMETRY"]
    validation_status: Literal[
        "VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"
    ]
    reason: str


class SourceValidationSummary(TypedDict):
    status: Literal["OPEN_SURFACE", "INVALID_GEOMETRY"]
    validation_status: str | None
    reason: str


def classify_reconstruction_result(
    solid_status: str,
    step_roundtrip: bool | None,
    *,
    solid_count: int,
    volume_mm3: float | None,
) -> ReconstructionQuality:
    """Separate a transferable STEP file from geometry fit for solid use."""
    if not isinstance(solid_status, str) or (
        step_roundtrip is not None and not isinstance(step_roundtrip, bool)
    ):
        raise ValueError("INVALID_RECONSTRUCTION_RESULT_STATE")

    def invalid(reason: str) -> ReconstructionQuality:
        return {
            "status": "INVALID_GEOMETRY",
            "validation_status": "INVALID",
            "reason": reason,
        }

    if step_roundtrip is False:
        return invalid("STEP_ROUNDTRIP_FAILED")
    if solid_status not in {"SOLID_WATERTIGHT", "OPEN_SURFACE"}:
        return invalid("UNKNOWN_SOLID_STATUS")
    if type(solid_count) is not int or solid_count < 0:
        return invalid("INVALID_SOLID_METRICS")
    if volume_mm3 is not None and (
        type(volume_mm3) not in (int, float) or not math.isfinite(volume_mm3)
    ):
        return invalid("INVALID_SOLID_METRICS")

    if solid_status == "OPEN_SURFACE":
        if solid_count != 0 or (volume_mm3 is not None and volume_mm3 != 0):
            return invalid("SOLID_COUNT_VOLUME_CONFLICT")
        if step_roundtrip is None:
            return {
                "status": "OPEN_SURFACE",
                "validation_status": "REVIEW_REQUIRED",
                "reason": "STEP_ROUNDTRIP_UNVERIFIED",
            }
        return {
            "status": "OPEN_SURFACE",
            "validation_status": "INSUFFICIENT_DATA",
            "reason": "OPEN_SURFACE",
        }

    if solid_count == 0 or volume_mm3 is None or volume_mm3 <= 0:
        return invalid("SOLID_COUNT_VOLUME_CONFLICT")
    if step_roundtrip is None:
        return invalid("STEP_ROUNDTRIP_UNVERIFIED")
    return {"status": "SUCCESS", "validation_status": "VALID", "reason": "VALID_BREP"}


def source_validation_summary(
    result: Mapping[str, Any],
) -> SourceValidationSummary | None:
    """Keep an invalid source result visible when the API offers a review-only surface fallback."""
    status = result.get("status")
    if status not in ("OPEN_SURFACE", "INVALID_GEOMETRY"):
        return None
    return {
        "status": cast(Literal["OPEN_SURFACE", "INVALID_GEOMETRY"], status),
        "validation_status": result.get("validation_status"),
        "reason": result.get("validation_reason")
        or result.get("reason_code")
        or status,
    }


def build_reconstruction_assessment(
    solid_status: str,
    step_roundtrip: bool | None,
    *,
    solid_count: int,
    volume_mm3: float | None,
    source_asset_id: str,
    source_sha256: str,
    candidate_id: str,
    candidate_sha256: str,
    validation_status: str | None = None,
) -> ReconstructionAssessmentPayload:
    """Build the shared, hash-bound geometry and approval record for a candidate."""
    quality = classify_reconstruction_result(
        solid_status,
        step_roundtrip,
        solid_count=solid_count,
        volume_mm3=volume_mm3,
    )
    normalized_validation: Literal[
        "VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"
    ]
    if quality["status"] == "SUCCESS":
        geometry_status: Literal[
            "VALID_BREP",
            "OPEN_SURFACE",
            "INSUFFICIENT_DATA",
            "AMBIGUOUS",
            "FAILED",
            "REVIEW_REQUIRED",
        ] = "VALID_BREP"
        artifact_kind: Literal[
            "RAW_SCAN",
            "ALIGNED_OBSERVATIONS",
            "MESH_PREVIEW",
            "OPEN_SURFACE_STEP",
            "CLOSED_TESSELLATED_STEP",
            "BREP_SOLID",
            "PARAMETRIC_CAD",
        ] = "BREP_SOLID"
        normalized_validation = (
            cast(
                Literal["VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"],
                validation_status,
            )
            if validation_status
            in {"VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"}
            else quality["validation_status"]
        )
    elif quality["status"] == "OPEN_SURFACE":
        geometry_status = "OPEN_SURFACE"
        artifact_kind = "OPEN_SURFACE_STEP"
        normalized_validation = (
            cast(
                Literal["INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"],
                validation_status,
            )
            if validation_status in {"INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"}
            else "REVIEW_REQUIRED"
        )
    else:
        geometry_status = "FAILED"
        artifact_kind = "MESH_PREVIEW"
        normalized_validation = "INVALID"

    assessment = ReconstructionAssessment(
        artifact_kind=artifact_kind,
        transport_status=(
            "STEP_ROUNDTRIP_VALID"
            if step_roundtrip is True
            else "STEP_ROUNDTRIP_FAILED"
            if step_roundtrip is False
            else "NOT_CHECKED"
        ),
        geometry_status=geometry_status,
        validation_status=normalized_validation,
        solid_count=solid_count if type(solid_count) is int and solid_count >= 0 else 0,
        volume_mm3=(
            volume_mm3
            if isinstance(volume_mm3, (int, float))
            and not isinstance(volume_mm3, bool)
            and math.isfinite(volume_mm3)
            and volume_mm3 >= 0
            else None
        ),
        source_asset_id=source_asset_id,
        source_sha256=source_sha256,
        candidate_id=candidate_id,
        candidate_sha256=candidate_sha256,
        user_confirmed=False,
    )
    return cast(ReconstructionAssessmentPayload, assessment.model_dump())


def build_reconstruction_assessment_from_validation(
    validation: Mapping[str, Any],
    *,
    source_asset_id: str,
    source_sha256: str,
    candidate_id: str,
    candidate_sha256: str,
    reported_surface: bool = False,
) -> ReconstructionAssessmentPayload:
    """Normalize validator output before making the shared candidate assessment."""
    if not isinstance(validation, dict):
        raise ValueError("INVALID_CANDIDATE_VALIDATION")

    if "step_roundtrip" in validation or "solids" in validation or "solids_count" in validation:
        raise ValueError("NONCANONICAL_CANDIDATE_VALIDATION")
    if "step_roundtrip_valid" not in validation or "solid_count" not in validation:
        raise ValueError("INCOMPLETE_CANDIDATE_VALIDATION")
    step_roundtrip = validation["step_roundtrip_valid"]
    if step_roundtrip is not None and type(step_roundtrip) is not bool:
        raise ValueError("INVALID_CANDIDATE_VALIDATION")

    surface_status = (
        reported_surface is True
        or validation.get("surface_representation") == "OPEN_SURFACE"
        or validation.get("status") in {"OPEN_SURFACE", "OPEN_SURFACE_DRAFT"}
    )
    solid_status = (
        "OPEN_SURFACE"
        if surface_status
        else "SOLID_WATERTIGHT"
        if validation.get("brep_valid") is True
        else "INVALID_GEOMETRY"
    )

    raw_solid_count = validation["solid_count"]
    solid_count = raw_solid_count if type(raw_solid_count) is int else -1
    raw_volume = validation.get("volume_mm3")
    volume_mm3 = raw_volume if type(raw_volume) in (int, float) else None
    validation_status = validation.get("validation_status")
    section_validation = validation.get("section_validation")
    if isinstance(section_validation, dict):
        section_status = section_validation.get("status")
        if section_status == "INVALID":
            validation_status = "INVALID"
        elif section_status == "NOT_ASSESSED":
            validation_status = "REVIEW_REQUIRED"
    if solid_status == "OPEN_SURFACE" and validation_status not in {
        "INVALID",
        "INSUFFICIENT_DATA",
        "REVIEW_REQUIRED",
    }:
        validation_status = (
            "REVIEW_REQUIRED" if step_roundtrip is None else "INSUFFICIENT_DATA"
        )

    return build_reconstruction_assessment(
        solid_status,
        step_roundtrip,
        solid_count=solid_count,
        volume_mm3=volume_mm3,
        source_asset_id=source_asset_id,
        source_sha256=source_sha256,
        candidate_id=candidate_id,
        candidate_sha256=candidate_sha256,
        validation_status=validation_status,
    )


def confirm_reconstruction_assessment(
    assessment: Mapping[str, Any],
) -> ReconstructionAssessmentPayload:
    """Apply user confirmation only when the strict geometry contract allows it."""
    if not isinstance(assessment, dict):
        raise ValueError("INVALID_RECONSTRUCTION_ASSESSMENT")
    confirmed = ReconstructionAssessment.model_validate(
        {
            **assessment,
            "user_confirmed": True,
        }
    )
    return cast(ReconstructionAssessmentPayload, confirmed.model_dump())
