"""Request contracts: explicit revision, scale, part frame, and approval semantics."""
from __future__ import annotations
from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Literal, Any
import math


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class ProjectCreate(Strict):
    name: str = Field(min_length=1, max_length=120)


class Calibrate(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    scale_mm_per_source_unit: float = Field(gt=0, le=1_000_000)
    reference_id: str = Field(min_length=3, max_length=160)
    user_confirmed: bool

    @field_validator('scale_mm_per_source_unit')
    @classmethod
    def finite(cls, v: float):
        if not math.isfinite(v):
            raise ValueError('NON_FINITE_SCALE')
        return v

class Analyze(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    family: Literal['PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE','ANGLE_BRACKET_L','ORGANIC_SPLINE_PROFILE','STEPPED_ROTARY_SHAFT','GENERAL_ARBITRARY'] = 'PLATE_FOUR_HOLES'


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

    @field_validator('length','width','thickness','hole_diameter','pitch_x','pitch_y')
    @classmethod
    def finite(cls, v: float):
        if not math.isfinite(v):
            raise ValueError('NON_FINITE_PARAMETER')
        return v


PLATE_PARAMETER_NAMES = frozenset(('length','width','thickness','hole_diameter','pitch_x','pitch_y'))
SLEEVE_PARAMETER_NAMES = frozenset(('outer_radius','bore_radius','height'))
BRACKET_PARAMETER_NAMES = frozenset(('arm_length_x','arm_length_z','width','thickness','hole_diameter'))
GENERAL_PARAMETER_NAMES = frozenset(('bbox_x','bbox_y','bbox_z','point_count'))
CAD_PARAMETER_NAMES = PLATE_PARAMETER_NAMES | SLEEVE_PARAMETER_NAMES | BRACKET_PARAMETER_NAMES | GENERAL_PARAMETER_NAMES

class ApprovedSleeve(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: bool
    outer_radius: float = Field(gt=0.4,le=10_000)
    bore_radius: float = Field(gt=0.4,le=10_000)
    height: float = Field(gt=0,le=10_000)

    @field_validator('outer_radius','bore_radius','height')
    @classmethod
    def finite(cls,v:float):
        if not math.isfinite(v):raise ValueError('NON_FINITE_PARAMETER')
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

    @field_validator('arm_length_x','arm_length_z','width','thickness','hole_diameter')
    @classmethod
    def finite(cls, v: float):
        if not math.isfinite(v): raise ValueError('NON_FINITE_PARAMETER')
        return v



class ApprovedGeneralArbitrary(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    proposal_id: str
    user_confirmed: bool
    bbox_x: float = Field(gt=0, le=100_000)
    bbox_y: float = Field(gt=0, le=100_000)
    bbox_z: float = Field(gt=0, le=100_000)
    point_count: float = Field(ge=1, le=100_000_000)

    @field_validator('bbox_x','bbox_y','bbox_z','point_count')
    @classmethod
    def finite(cls, v: float):
        if not math.isfinite(v): raise ValueError('NON_FINITE_PARAMETER')
        return v


class SmartGpuReconstructRequest(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    user_confirmed: bool = True
    enable_design_intent: bool = True


class RebuildPlate(Strict):
    expected_revision: int = Field(ge=0)
    user_confirmed: bool
    changes: dict[str,float] = Field(min_length=1,max_length=6)
    unlock_parameters: list[str] = Field(default_factory=list,max_length=6)

    @field_validator('changes')
    @classmethod
    def changes_valid(cls,changes:dict[str,float]):
        if set(changes) - CAD_PARAMETER_NAMES:raise ValueError('UNKNOWN_CAD_PARAMETER')
        if any(not math.isfinite(v) or not 0<v<=10000 for v in changes.values()):
            raise ValueError('INVALID_CAD_PARAMETER')
        return changes

    @field_validator('unlock_parameters')
    @classmethod
    def unique_known_unlocks(cls,names:list[str]):
        if len(set(names))!=len(names) or set(names)-CAD_PARAMETER_NAMES:
            raise ValueError('INVALID_UNLOCK_LIST')
        return names


class DistanceReference(Strict):
    reference_id: str = Field(min_length=3,max_length=80)
    scan_distance: float = Field(gt=0,le=1_000_000)
    physical_distance_mm: float = Field(gt=0,le=1_000_000)
    sigma_mm: float = Field(gt=0,le=1000)

    @field_validator('scan_distance','physical_distance_mm','sigma_mm')
    @classmethod
    def valid_distance(cls,v:float):
        if not math.isfinite(v):raise ValueError('NON_FINITE_REFERENCE')
        return v

class MultiCalibrate(Strict):
    expected_revision: int = Field(ge=0)
    asset_id: str
    reference_id: str = Field(min_length=3,max_length=160)
    references: list[DistanceReference] = Field(min_length=3,max_length=12)
    user_confirmed: bool


class BackupExport(Strict):
    """Backup contains all projects; if unencrypted, require explicit consent."""
    acknowledge_unencrypted: bool = False
    passphrase: str | None = None


class ConfirmFrame(Strict):
    """A *user-specified*, never automatically certified rigid frame [D]."""
    expected_revision: int = Field(ge=0)
    asset_id: str
    rotation_deg: list[float] = Field(min_length=3,max_length=3)
    translation_mm: list[float] = Field(min_length=3,max_length=3)
    reference_id: str = Field(min_length=3,max_length=120)
    user_confirmed: bool

    @field_validator('rotation_deg','translation_mm')
    @classmethod
    def numeric(cls,values):
        if any(not math.isfinite(v) for v in values):
            raise ValueError('NONFINITE_REGISTRATION')
        return values


def validate_sleeve_dimensions(p:dict):
    """Pure domain validation shared by API and native CAD worker."""
    if set(p)!=SLEEVE_PARAMETER_NAMES:
        raise ValueError('SLEEVE_PARAMETERS_MISMATCH')
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=10_000 for v in p.values()):
        raise ValueError('INVALID_SLEEVE_PARAMETER')
    if p['bore_radius']<=.4 or p['outer_radius']<=p['bore_radius']+.5:
        raise ValueError('INVALID_SLEEVE_WALL')
    if p['height']<=.1:raise ValueError('INVALID_SLEEVE_HEIGHT')


def validate_bracket_dimensions(p: dict):
    """Pure domain validation for L-bracket geometry (§RE-002)."""
    if set(p) != BRACKET_PARAMETER_NAMES:
        raise ValueError('BRACKET_PARAMETERS_MISMATCH')
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 < v <= 10_000 for v in p.values()):
        raise ValueError('INVALID_BRACKET_PARAMETER')
    if p['thickness'] >= min(p['arm_length_x'], p['arm_length_z']):
        raise ValueError('INVALID_BRACKET_THICKNESS')
    if p['hole_diameter'] >= min(p['width'], p['arm_length_x'] - p['thickness']):
        raise ValueError('INVALID_BRACKET_HOLE')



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


class WorkflowCreateRequest(Strict):
    workflow_type: Literal['REVERSE_ENGINEERING', 'DESIGN_AROUND', 'BATCH_REBUILD'] = 'REVERSE_ENGINEERING'
    parameters: dict[str, Any] = Field(default_factory=dict)


class QuestionResolveRequest(Strict):
    answer: str = Field(min_length=1, max_length=1000)


class ConstraintCreateRequest(Strict):
    type: Literal['HARD', 'SOFT', 'RELATIONAL', 'TOPOLOGICAL']
    target: str = Field(min_length=1, max_length=80)
    operator: str = Field(default='==', max_length=20)
    value: Any = None
    source: str = Field(default='USER_CONFIRMED', max_length=80)
    description: str = Field(default='', max_length=200)


class ConstraintSolveRequest(Strict):
    parameters: dict[str, Any] | None = None
    cad_ir: dict[str, Any] | None = None


class CadCompileRequest(Strict):
    expected_revision: int = Field(ge=0)
    cad_ir: dict[str, Any]
    user_confirmed: bool = True



