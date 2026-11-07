"""Request contracts: explicit revision, scale, part frame, and approval semantics."""
from __future__ import annotations
from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Literal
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
    family: Literal['PLATE_FOUR_HOLES','COAXIAL_THROUGH_BORE_SLEEVE'] = 'PLATE_FOUR_HOLES'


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
CAD_PARAMETER_NAMES = PLATE_PARAMETER_NAMES | SLEEVE_PARAMETER_NAMES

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
    """Backup contains all projects and is unencrypted; require explicit consent."""
    acknowledge_unencrypted: bool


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
