"""Data contracts, entities, and enums for adaptive reconstruction."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import numpy as np


class EvidenceKind(str, Enum):
    """Categorized source evidence types conforming to spec §3 A-02."""
    RAW_MEASURED = "RAW_MEASURED"
    REGISTERED_MEASURED = "REGISTERED_MEASURED"
    MULTIVIEW_TRIANGULATED = "MULTIVIEW_TRIANGULATED"
    IMAGE_CONSTRAINED = "IMAGE_CONSTRAINED"
    AI_DEPTH_PRIOR = "AI_DEPTH_PRIOR"
    ANALYTIC_INFERRED = "ANALYTIC_INFERRED"
    GENERATIVE_HYPOTHESIS = "GENERATIVE_HYPOTHESIS"
    UNKNOWN = "UNKNOWN"


class FailureCause(str, Enum):
    """Diagnosed failure or defect root causes for decision making (§6.1)."""
    OCCLUSION = "OCCLUSION"
    SCAN_GAP = "SCAN_GAP"
    REAL_HOLE = "REAL_HOLE"
    REGISTRATION_ERROR = "REGISTRATION_ERROR"
    REFLECTION = "REFLECTION"
    THIN_WALL = "THIN_WALL"
    UNKNOWN = "UNKNOWN"


class ActionKind(str, Enum):
    """Executable action types for the Next Best Action engine (§3 A-05)."""
    RETRY_REGISTER = "RETRY_REGISTER"
    REFINE_LOCAL = "REFINE_LOCAL"
    RUN_BACKEND = "RUN_BACKEND"
    GENERATE_HYPOTHESES = "GENERATE_HYPOTHESES"
    REQUEST_PHOTO = "REQUEST_PHOTO"
    REQUEST_PHOTO_PAIR = "REQUEST_PHOTO_PAIR"
    REQUEST_QUEST_VIEW = "REQUEST_QUEST_VIEW"
    REQUEST_FERRET_PATCH = "REQUEST_FERRET_PATCH"
    REQUEST_FLIP = "REQUEST_FLIP"
    REQUEST_MARKER = "REQUEST_MARKER"
    REQUEST_DIMENSION = "REQUEST_DIMENSION"
    REQUEST_INTENT = "REQUEST_INTENT"
    REQUEST_DISASSEMBLY = "REQUEST_DISASSEMBLY"
    VALIDATE = "VALIDATE"
    EXPORT_REVIEW = "EXPORT_REVIEW"
    STOP = "STOP"


class TargetProfile(str, Enum):
    """Optimization and budget profiles conforming to §8."""
    QUICK = "QUICK"
    BALANCED = "BALANCED"
    MAX_QUALITY = "MAX_QUALITY"
    AUTO = "AUTO"


class CandidateRepresentation(str, Enum):
    """Geometric representation format of reconstruction candidates."""
    BREP_SOLID = "BREP_SOLID"
    BREP_SHEET = "BREP_SHEET"
    ORGANIC_MESH = "ORGANIC_MESH"
    HYBRID_CAD_MESH = "HYBRID_CAD_MESH"
    IMPLICIT_SURFACE = "IMPLICIT_SURFACE"
    POINT_CLOUD = "POINT_CLOUD"


@dataclass
class Observation:
    """Individual captured or derived sensory observation."""
    id: str
    asset_hash: str
    source_kind: str  # "FERRET_SCAN", "REFERENCE_PHOTO", "QUEST_STEREO", "MANUAL_MEASURE"
    sensor_calibration_id: str | None = None
    frame_id: str = "world"
    transform_revision: int = 1
    samples: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=np.float32))
    normals: np.ndarray | None = None
    colors: np.ndarray | None = None
    covariance: np.ndarray | None = None  # (N, 3, 3) or scalar variance
    masks: dict[str, Any] = field(default_factory=dict)
    pose_uncertainty: float = 0.0
    evidence_kind: EvidenceKind = EvidenceKind.RAW_MEASURED
    correlation_group: str | None = None  # Identifies shared underlying inputs
    producer_version: str = "1.0.0"
    config_hash: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Region:
    """Spatially and functionally bounded zone of an object."""
    id: str
    bounds: tuple[tuple[float, float, float], tuple[float, float, float]]  # (min_pt, max_pt)
    feature_ids: list[str] = field(default_factory=list)
    observability: float = 1.0  # 0.0 (unseen) to 1.0 (well-observed)
    evidence_ids: list[str] = field(default_factory=list)
    criticality: float = 0.5  # 0.0 (cosmetic) to 1.0 (functional mounting)
    noise_level: float = 0.0
    point_density: float = 0.0
    residuals_rms_mm: float = 0.0
    topology_hypotheses: list[str] = field(default_factory=list)
    uncertainty: float = 0.0
    flags: set[str] = field(default_factory=set)  # "OPEN_SHELL", "THIN_WALL", "HOLE", "HIGH_CURVATURE", "FLAT"
    target_family: str | None = None  # "plate", "cylinder", "freeform", etc.


@dataclass
class Candidate:
    """A reconstruction hypothesis or resulting geometry."""
    id: str
    parent_ids: list[str] = field(default_factory=list)
    region_ids: list[str] = field(default_factory=list)
    representation: CandidateRepresentation = CandidateRepresentation.BREP_SOLID
    artifact_hash: str = ""
    producing_actions: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    validation_report_id: str | None = None
    revision: int = 1
    metrics: dict[str, float] = field(default_factory=dict)
    geometry_ref: Any = None  # Mesh, Solid, Trimesh, or dict representation
    is_solid: bool = True
    open_boundary_count: int = 0
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Action:
    """An executable or proposed operation in the adaptive graph."""
    id: str
    backend_id: str
    operation: ActionKind
    target_regions: list[str] = field(default_factory=list)
    input_hashes: list[str] = field(default_factory=list)
    preconditions: dict[str, Any] = field(default_factory=dict)
    expected_gain: float = 0.0  # Expected loss reduction
    expected_cost: float = 0.0  # Normalized compute/time cost
    status: str = "PROPOSED"  # "PROPOSED", "RUNNING", "COMPLETED", "FAILED", "SKIPPED"
    attempt: int = 0
    output_refs: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None


@dataclass
class ClarificationRequest:
    """Actionable, human-understandable request for additional data conforming to §3 A-06."""
    request_id: str
    region_ids: list[str]
    hypothesis_ids: list[str]
    expected_revision: int
    accepted_input_kind: str  # "PHOTO", "PHOTO_PAIR", "QUEST_VIEW", "FERRET_PATCH", "DIMENSION", "INTENT"
    why: str  # Specific natural language explanation of necessity
    expected_gain: float
    capture_pose_hint: dict[str, Any] | None = None  # e.g. {"recommended_angle_deg": 45.0, "position": [x,y,z], "look_at": [x,y,z]}
    roi_overlay: dict[str, Any] | None = None  # Bounding box or mesh zone in object coordinates
    quality_thresholds: dict[str, float] = field(default_factory=dict)
    alternatives: list[str] = field(default_factory=list)
    can_skip: bool = True
    cost_estimate: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResourceEstimate:
    """Resource estimation for executing a backend."""
    estimated_ram_mb: float = 256.0
    estimated_vram_mb: float = 0.0
    estimated_duration_s: float = 1.0
    gpu_required: bool = False
    cpu_fallback_available: bool = True


@dataclass
class CapabilityReport:
    """Runtime availability and capabilities of a reconstruction backend."""
    backend_id: str
    available: bool
    version: str
    description: str
    supported_representations: list[CandidateRepresentation]
    supported_evidence_kinds: list[EvidenceKind]
    requires_gpu: bool = False
    cuda_available: bool = False
    license_type: str = "Permissive"
    reason_unavailable: str | None = None


@dataclass
class ReconstructionRequest:
    """Parameters passed to an individual reconstruction backend."""
    request_id: str
    observations: list[Observation]
    target_regions: list[Region]
    profile: TargetProfile = TargetProfile.BALANCED
    parameters: dict[str, Any] = field(default_factory=dict)
    vram_budget_mb: float = 12000.0
    cancellation_token: Any = None


@dataclass
class BackendResult:
    """Execution output from a reconstruction backend conforming to §3 A-03."""
    backend_id: str
    status: str  # "SUCCESS", "FAILED", "PARTIAL", "UNAVAILABLE"
    candidates: list[Candidate] = field(default_factory=list)
    evidence_produced: list[Observation] = field(default_factory=list)
    evidence_kind: EvidenceKind = EvidenceKind.ANALYTIC_INFERRED
    model_digest: str = ""
    transform_se3: np.ndarray | None = None  # (4, 4)
    validity_mask: np.ndarray | None = None
    local_uncertainty: np.ndarray | None = None
    elapsed_seconds: float = 0.0
    peak_ram_mb: float = 0.0
    peak_vram_mb: float = 0.0
    warnings: list[str] = field(default_factory=list)
    failure_code: str | None = None
    diagnostic_details: dict[str, Any] = field(default_factory=dict)
