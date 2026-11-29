"""Request contracts: explicit revision, scale, part frame, and approval semantics."""

from __future__ import annotations
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from typing import Any, Literal, Self, TypedDict
import math


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1] = 1


def require_explicit_cad_ir(payload: Any) -> dict[str, Any]:
    """Require a nonempty feature graph before arbitrary CAD compilation."""
    if not isinstance(payload, dict):
        raise ValueError("GENERAL_ARBITRARY_REQUIRES_EXPLICIT_CAD_IR")
    cad_ir = payload.get("cad_ir")
    if (
        not isinstance(cad_ir, dict)
        or not cad_ir
        or not isinstance(cad_ir.get("features"), list)
        or not cad_ir["features"]
    ):
        raise ValueError("GENERAL_ARBITRARY_REQUIRES_EXPLICIT_CAD_IR")
    return cad_ir


class ReconstructionAssessment(Strict):
    """Versioned geometry truth shared by API and candidate consumers."""

    schema_version: Literal[1] = 1
    artifact_kind: Literal[
        "RAW_SCAN",
        "ALIGNED_OBSERVATIONS",
        "MESH_PREVIEW",
        "OPEN_SURFACE_STEP",
        "CLOSED_TESSELLATED_STEP",
        "BREP_SOLID",
        "PARAMETRIC_CAD",
    ]
    transport_status: Literal[
        "STEP_ROUNDTRIP_VALID", "STEP_ROUNDTRIP_FAILED", "NOT_CHECKED"
    ]
    geometry_status: Literal[
        "VALID_BREP",
        "OPEN_SURFACE",
        "INSUFFICIENT_DATA",
        "AMBIGUOUS",
        "FAILED",
        "REVIEW_REQUIRED",
    ]
    validation_status: Literal[
        "VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"
    ]
    solid_count: int = Field(ge=0)
    volume_mm3: float | None = Field(default=None, ge=0)
    source_asset_id: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    candidate_id: str = Field(min_length=1)
    candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    user_confirmed: bool = False

    @field_validator("volume_mm3")
    @classmethod
    def finite_volume(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("NON_FINITE_VOLUME")
        return value

    @model_validator(mode="after")
    def consistent_geometry(self) -> Self:
        if self.validation_status == "VALID" and self.geometry_status != "VALID_BREP":
            raise ValueError("VALIDATION_VALID_REQUIRES_VALID_BREP")
        if self.geometry_status == "VALID_BREP":
            if (
                self.artifact_kind != "BREP_SOLID"
                or self.transport_status != "STEP_ROUNDTRIP_VALID"
            ):
                raise ValueError("VALID_BREP_REQUIRES_SOLID_STEP_ROUNDTRIP")
            if self.solid_count < 1 or self.volume_mm3 is None or self.volume_mm3 <= 0:
                raise ValueError("VALID_BREP_REQUIRES_POSITIVE_SOLID_METRICS")
        if self.geometry_status == "OPEN_SURFACE":
            if self.artifact_kind != "OPEN_SURFACE_STEP" or self.solid_count != 0:
                raise ValueError("OPEN_SURFACE_CANNOT_BE_SOLID")
            if self.volume_mm3 not in (None, 0):
                raise ValueError("OPEN_SURFACE_VOLUME_MUST_BE_ZERO_OR_UNKNOWN")
        if self.user_confirmed and (
            self.geometry_status != "VALID_BREP" or self.validation_status != "VALID"
        ):
            raise ValueError("ONLY_VALID_BREP_CANDIDATE_CAN_BE_CONFIRMED")
        return self


class ReconstructionAssessmentPayload(TypedDict):
    schema_version: Literal[1]
    artifact_kind: Literal[
        "RAW_SCAN",
        "ALIGNED_OBSERVATIONS",
        "MESH_PREVIEW",
        "OPEN_SURFACE_STEP",
        "CLOSED_TESSELLATED_STEP",
        "BREP_SOLID",
        "PARAMETRIC_CAD",
    ]
    transport_status: Literal[
        "STEP_ROUNDTRIP_VALID", "STEP_ROUNDTRIP_FAILED", "NOT_CHECKED"
    ]
    geometry_status: Literal[
        "VALID_BREP",
        "OPEN_SURFACE",
        "INSUFFICIENT_DATA",
        "AMBIGUOUS",
        "FAILED",
        "REVIEW_REQUIRED",
    ]
    validation_status: Literal[
        "VALID", "INVALID", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"
    ]
    solid_count: int
    volume_mm3: float | None
    source_asset_id: str
    source_sha256: str
    candidate_id: str
    candidate_sha256: str
    user_confirmed: bool


class ConfirmCandidate(Strict):
    """Explicitly confirm one freshly validated, hash-bound candidate."""

    expected_revision: int = Field(ge=0)
    candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ProjectCreate(Strict):
    name: str = Field(min_length=1, max_length=120)


class Calibrate(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    scale_mm_per_source_unit: float = Field(gt=0, le=1_000_000)
    reference_id: str = Field(min_length=3, max_length=160)
    user_confirmed: bool
    source_coordinate_unit: Literal["mm", "cm", "m", "inch", "foot", "unknown"] = (
        "unknown"
    )
    calibration_uncertainty_mm: float | None = Field(default=None, ge=0)

    @field_validator("scale_mm_per_source_unit")
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_SCALE")
        return v

    @field_validator("calibration_uncertainty_mm")
    @classmethod
    def finite_uncertainty(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("NON_FINITE_CALIBRATION_UNCERTAINTY")
        return value


class SharedScaleCalibration(Strict):
    expected_revision: int = Field(ge=0)
    source_asset_id: str
    target_asset_ids: list[str] = Field(min_length=1, max_length=8)
    user_confirmed: bool
    confirmation_method: Literal["USER_CONFIRMED_SAME_SCALE_AS"]

    @field_validator("target_asset_ids")
    @classmethod
    def unique_targets(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("DUPLICATE_SHARED_SCALE_TARGET")
        return values


class Analyze(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    family: Literal[
        "PLATE_FOUR_HOLES",
        "COAXIAL_THROUGH_BORE_SLEEVE",
        "ANGLE_BRACKET_L",
        "ORGANIC_SPLINE_PROFILE",
        "STEPPED_ROTARY_SHAFT",
        "CIRCULAR_FLANGE_BOLT_CIRCLE",
        "SWEPT_PIPE_ELBOW",
        "GENERAL_ARBITRARY",
    ] = "GENERAL_ARBITRARY"


class ApprovedPlate(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: bool
    length: float = Field(gt=0, le=10_000)
    width: float = Field(gt=0, le=10_000)
    thickness: float = Field(gt=0, le=10_000)
    hole_diameter: float = Field(gt=0, le=1000)
    pitch_x: float = Field(gt=0, le=10_000)
    pitch_y: float = Field(gt=0, le=10_000)

    @field_validator(
        "length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y"
    )
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_PARAMETER")
        return v


class ApprovedParametricFamily(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: Literal[True]
    family: Literal[
        "STEPPED_ROTARY_SHAFT",
        "CIRCULAR_FLANGE_BOLT_CIRCLE",
        "SWEPT_PIPE_ELBOW",
    ]


PLATE_PARAMETER_NAMES = frozenset(
    ("length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y")
)
SLEEVE_PARAMETER_NAMES = frozenset(("outer_radius", "bore_radius", "height"))
BRACKET_PARAMETER_NAMES = frozenset(
    ("arm_length_x", "arm_length_z", "width", "thickness", "hole_diameter")
)
GENERAL_PARAMETER_NAMES = frozenset(("bbox_x", "bbox_y", "bbox_z", "point_count"))
SHAFT_PARAMETER_NAMES = frozenset(("steps",))
FLANGE_PARAMETER_NAMES = frozenset(
    ("outer_diameter", "flange_thickness", "bore_diameter", "pcd", "hole_count", "hole_diameter")
)
ELBOW_PARAMETER_NAMES = frozenset(
    ("bend_radius", "outer_diameter", "inner_diameter", "wall_thickness", "angle_deg")
)
FAMILY_PARAMETER_NAMES = {
    "PLATE_FOUR_HOLES": PLATE_PARAMETER_NAMES,
    "COAXIAL_THROUGH_BORE_SLEEVE": SLEEVE_PARAMETER_NAMES,
    "ANGLE_BRACKET_L": BRACKET_PARAMETER_NAMES,
    "GENERAL_ARBITRARY": GENERAL_PARAMETER_NAMES,
    "STEPPED_ROTARY_SHAFT": SHAFT_PARAMETER_NAMES,
    "CIRCULAR_FLANGE_BOLT_CIRCLE": FLANGE_PARAMETER_NAMES,
    "SWEPT_PIPE_ELBOW": ELBOW_PARAMETER_NAMES,
}


def family_parameters_match(family: str, parameters: object, *, cad_ir: bool = False) -> bool:
    if not isinstance(parameters, dict):
        return False
    if family == "STEPPED_ROTARY_SHAFT":
        steps = parameters.get("steps")
        return (
            isinstance(steps, list)
            and bool(steps)
            and all(isinstance(step, dict) and {"radius", "length"} <= step.keys() for step in steps)
            and (set(parameters) == {"steps"} if cad_ir else
                 {"step_count", "total_length", "max_diameter", "steps", "profile_points"} <= parameters.keys()
                 and parameters["step_count"] == len(steps))
        )
    required = FAMILY_PARAMETER_NAMES.get(family)
    if required is None:
        return False
    actual = set(parameters)
    if family == "CIRCULAR_FLANGE_BOLT_CIRCLE":
        optional = {"hub_diameter", "hub_height"}
        return required <= actual and actual - required <= optional and (actual - required in (set(), optional))
    return actual == required


CAD_PARAMETER_NAMES = (
    PLATE_PARAMETER_NAMES
    | SLEEVE_PARAMETER_NAMES
    | BRACKET_PARAMETER_NAMES
    | GENERAL_PARAMETER_NAMES
    | SHAFT_PARAMETER_NAMES
    | FLANGE_PARAMETER_NAMES
    | ELBOW_PARAMETER_NAMES
)


class ApprovedSleeve(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: bool
    outer_radius: float = Field(gt=0.4, le=10_000)
    bore_radius: float = Field(gt=0.4, le=10_000)
    height: float = Field(gt=0, le=10_000)

    @field_validator("outer_radius", "bore_radius", "height")
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_PARAMETER")
        return v


class ApprovedBracket(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: bool
    arm_length_x: float = Field(gt=1.0, le=10_000)
    arm_length_z: float = Field(gt=1.0, le=10_000)
    width: float = Field(gt=1.0, le=10_000)
    thickness: float = Field(gt=0.1, le=1000)
    hole_diameter: float = Field(gt=0.1, le=500)

    @field_validator(
        "arm_length_x", "arm_length_z", "width", "thickness", "hole_diameter"
    )
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_PARAMETER")
        return v


class ApprovedGeneralArbitrary(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: bool
    bbox_x: float = Field(gt=0, le=100_000)
    bbox_y: float = Field(gt=0, le=100_000)
    bbox_z: float = Field(gt=0, le=100_000)
    point_count: int = Field(ge=1, le=100_000_000)

    @field_validator("bbox_x", "bbox_y", "bbox_z")
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_PARAMETER")
        return v


class SmartGpuReconstructRequest(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    user_confirmed: bool = True
    enable_design_intent: bool = True


class RebuildPlate(Strict):
    expected_revision: int = Field(ge=0)
    user_confirmed: bool
    changes: dict[str, float] = Field(min_length=1, max_length=6)
    unlock_parameters: list[str] = Field(default_factory=list, max_length=6)

    @field_validator("changes")
    @classmethod
    def changes_valid(cls, changes: dict[str, float]) -> dict[str, float]:
        if set(changes) - CAD_PARAMETER_NAMES:
            raise ValueError("UNKNOWN_CAD_PARAMETER")
        if any(not math.isfinite(v) or not 0 < v <= 10000 for v in changes.values()):
            raise ValueError("INVALID_CAD_PARAMETER")
        return changes

    @field_validator("unlock_parameters")
    @classmethod
    def unique_known_unlocks(cls, names: list[str]) -> list[str]:
        if len(set(names)) != len(names) or set(names) - CAD_PARAMETER_NAMES:
            raise ValueError("INVALID_UNLOCK_LIST")
        return names


class DistanceReference(Strict):
    reference_id: str = Field(min_length=3, max_length=80)
    scan_distance: float = Field(gt=0, le=1_000_000)
    physical_distance_mm: float = Field(gt=0, le=1_000_000)
    sigma_mm: float = Field(gt=0, le=1000)

    @field_validator("scan_distance", "physical_distance_mm", "sigma_mm")
    @classmethod
    def valid_distance(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("NON_FINITE_REFERENCE")
        return v


class MultiCalibrate(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    reference_id: str = Field(min_length=3, max_length=160)
    references: list[DistanceReference] = Field(min_length=3, max_length=12)
    user_confirmed: bool
    source_coordinate_unit: Literal["mm", "cm", "m", "inch", "foot", "unknown"] = (
        "unknown"
    )


class BackupExport(Strict):
    """Backup contains all projects; if unencrypted, require explicit consent."""

    acknowledge_unencrypted: bool = False
    passphrase: str | None = None


class ConfirmFrame(Strict):
    """A *user-specified*, never automatically certified rigid frame [D]."""

    expected_revision: int = Field(ge=0)
    asset_id: str
    rotation_deg: list[float] = Field(min_length=3, max_length=3)
    translation_mm: list[float] = Field(min_length=3, max_length=3)
    reference_id: str = Field(min_length=3, max_length=120)
    user_confirmed: bool

    @field_validator("rotation_deg", "translation_mm")
    @classmethod
    def numeric(cls, values: list[float]) -> list[float]:
        if any(not math.isfinite(v) for v in values):
            raise ValueError("NONFINITE_REGISTRATION")
        return values


def validate_sleeve_dimensions(p: dict[str, float]) -> None:
    """Pure domain validation shared by API and native CAD worker."""
    if set(p) != SLEEVE_PARAMETER_NAMES:
        raise ValueError("SLEEVE_PARAMETERS_MISMATCH")
    if any(
        type(v) not in (int, float) or not math.isfinite(v) or not 0 < v <= 10_000
        for v in p.values()
    ):
        raise ValueError("INVALID_SLEEVE_PARAMETER")
    if p["bore_radius"] <= 0.4 or p["outer_radius"] <= p["bore_radius"] + 0.5:
        raise ValueError("INVALID_SLEEVE_WALL")
    if p["height"] <= 0.1:
        raise ValueError("INVALID_SLEEVE_HEIGHT")


def validate_bracket_dimensions(p: dict[str, float]) -> None:
    """Pure domain validation for L-bracket geometry (§RE-002)."""
    if set(p) != BRACKET_PARAMETER_NAMES:
        raise ValueError("BRACKET_PARAMETERS_MISMATCH")
    if any(
        type(v) not in (int, float) or not math.isfinite(v) or not 0 < v <= 10_000
        for v in p.values()
    ):
        raise ValueError("INVALID_BRACKET_PARAMETER")
    if p["thickness"] >= min(p["arm_length_x"], p["arm_length_z"]):
        raise ValueError("INVALID_BRACKET_THICKNESS")
    if p["hole_diameter"] >= min(p["width"], p["arm_length_x"] - p["thickness"]):
        raise ValueError("INVALID_BRACKET_HOLE")


class AiInterpretRequest(Strict):
    text: str = Field(min_length=1, max_length=2000)


class AiCopilotRequest(Strict):
    message: str = Field(min_length=1, max_length=4000)
    candidate_id: str | None = None
    asset_id: str | None = None
    expected_revision: int | None = None


class AiHypothesesRequest(Strict):
    asset_id: str | None = None


class AiRepairRequest(Strict):
    family: str = Field(min_length=1, max_length=80)
    parameters: dict[str, float] = Field(min_length=1, max_length=20)

    @field_validator("parameters")
    @classmethod
    def finite_parameters(cls, values: dict[str, float]) -> dict[str, float]:
        if any(not math.isfinite(value) for value in values.values()):
            raise ValueError("NON_FINITE_PARAMETER")
        return values


class WorkflowCreateRequest(Strict):
    workflow_type: Literal[
        "REVERSE_ENGINEERING",
        "DESIGN_AROUND",
        "BATCH_REBUILD",
        "ADAPTIVE_RECONSTRUCTION",
    ] = "REVERSE_ENGINEERING"
    parameters: dict[str, Any] = Field(default_factory=dict)


class QuestionResolveRequest(Strict):
    answer: str = Field(min_length=1, max_length=1000)
    expected_revision: int | None = Field(default=None, ge=0)


class ConstraintCreateRequest(Strict):
    expected_revision: int = Field(ge=0)
    type: Literal["HARD", "SOFT", "RELATIONAL", "TOPOLOGICAL"]
    target: str = Field(min_length=1, max_length=80)
    operator: str = Field(default="==", max_length=20)
    value: Any = None
    source: str = Field(default="USER_CONFIRMED", max_length=80)
    description: str = Field(default="", max_length=200)


class ConstraintSolveRequest(Strict):
    parameters: dict[str, Any] | None = None
    cad_ir: dict[str, Any] | None = None


class CadCompileRequest(Strict):
    expected_revision: int = Field(ge=0)
    cad_ir: dict[str, Any]
    user_confirmed: bool = True


class CadScriptCompileRequest(Strict):
    expected_revision: int = Field(ge=0)
    script_code: str = Field(min_length=1, max_length=500_000)
    user_confirmed: bool = False
