"""Data contracts, entities, and enums for adaptive reconstruction."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import numpy as np


def sha256_of_array(arr: np.ndarray) -> str:
    """Content hash of numpy array (including shape + dtype) for identity and cache keys."""
    contiguous = np.ascontiguousarray(arr)
    h = hashlib.sha256()
    h.update(str(contiguous.shape).encode("ascii"))
    h.update(str(contiguous.dtype).encode("ascii"))
    h.update(contiguous.tobytes())
    return h.hexdigest()


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_geometry_hash(geom: Any) -> str:
    """Deterministic SHA-256 hash of a reconstructed geometry artifact."""
    if geom is None:
        return ""
    if isinstance(geom, np.ndarray):
        return sha256_of_array(geom)
    if hasattr(geom, "tessellate"):
        try:
            verts, tris = geom.tessellate(0.5)
            v_arr = np.array([(v.x, v.y, v.z) for v in verts], dtype=np.float64)
            f_arr = np.asarray(tris, dtype=np.int64)
            h = hashlib.sha256()
            h.update(sha256_of_array(v_arr).encode("ascii"))
            h.update(sha256_of_array(f_arr).encode("ascii"))
            if hasattr(geom, "Volume"):
                h.update(f"{float(geom.Volume()):.6f}".encode("ascii"))
            return h.hexdigest()
        except Exception:
            pass
    v_attr = getattr(geom, "vertices", None)
    f_attr = getattr(geom, "faces", None)
    if (
        v_attr is not None
        and f_attr is not None
        and not callable(v_attr)
        and not callable(f_attr)
    ):
        h = hashlib.sha256()
        h.update(sha256_of_array(np.asarray(v_attr, dtype=np.float64)).encode("ascii"))
        h.update(sha256_of_array(np.asarray(f_attr, dtype=np.int64)).encode("ascii"))
        return h.hexdigest()
    if isinstance(geom, (dict, list, tuple)):
        return sha256_of_bytes(
            json.dumps(geom, sort_keys=True, default=str).encode("utf-8")
        )
    return sha256_of_bytes(repr(geom).encode("utf-8"))


MEASURED_EVIDENCE_KINDS = frozenset(
    {"RAW_MEASURED", "REGISTERED_MEASURED", "MULTIVIEW_TRIANGULATED"}
)
PRIOR_EVIDENCE_KINDS = frozenset(
    {
        "AI_DEPTH_PRIOR",
        "ANALYTIC_INFERRED",
        "GENERATIVE_HYPOTHESIS",
        "IMAGE_CONSTRAINED",
    }
)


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
    REQUEST_CALIBRATION = "REQUEST_CALIBRATION"
    SEGMENT_FEATURES = "SEGMENT_FEATURES"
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
    source_kind: (
        str  # "FERRET_SCAN", "REFERENCE_PHOTO", "QUEST_STEREO", "MANUAL_MEASURE"
    )
    sensor_calibration_id: str | None = None
    frame_id: str = "world"
    transform_revision: int = 1
    samples: np.ndarray = field(
        default_factory=lambda: np.zeros((0, 3), dtype=np.float32)
    )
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
    bounds: tuple[
        tuple[float, float, float], tuple[float, float, float]
    ]  # (min_pt, max_pt)
    feature_ids: list[str] = field(default_factory=list)
    observability: float = 1.0  # 0.0 (unseen) to 1.0 (well-observed)
    evidence_ids: list[str] = field(default_factory=list)
    criticality: float = 0.5  # 0.0 (cosmetic) to 1.0 (functional mounting)
    noise_level: float = 0.0
    point_density: float = 0.0
    residuals_rms_mm: float = 0.0
    residuals_count: int = 0
    residuals_sum_squares: float = 0.0
    topology_hypotheses: list[str] = field(default_factory=list)
    uncertainty: float = 0.0
    flags: set[str] = field(
        default_factory=set
    )  # "OPEN_SHELL", "THIN_WALL", "HOLE", "HIGH_CURVATURE", "FLAT"
    target_family: str | None = None  # "plate", "cylinder", "freeform", etc.


@dataclass
class Candidate:
    """A reconstruction hypothesis or resulting geometry."""

    id: str
    parent_ids: list[str] = field(default_factory=list)
    region_ids: list[str] = field(default_factory=list)
    representation: CandidateRepresentation = CandidateRepresentation.POINT_CLOUD
    artifact_hash: str = ""
    producing_actions: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    validation_report_id: str | None = None
    revision: int = 1
    metrics: dict[str, float] = field(default_factory=dict)
    geometry_ref: Any = None  # Mesh, Solid, Trimesh, or dict representation
    is_solid: bool = False
    open_boundary_count: int = 0
    confidence: float = 0.0
    validation_status: str = (
        "UNVALIDATED"  # UNVALIDATED, REVIEW_REQUIRED, VALIDATED, REJECTED
    )
    export_approved: bool = False
    geometry_hash: str = ""
    sensor_calibration_ids: list[str] = field(default_factory=list)
    source_lineage: dict[str, int] = field(default_factory=dict)
    correlation_groups: set[str] = field(default_factory=set)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_exportable(self) -> bool:
        ok, _ = self.validate_geometry_contract()
        return (
            ok
            and self.validation_status == "VALIDATED"
            and self.export_approved
            and bool(self.artifact_hash)
            and bool(self.validation_report_id)
        )

    def validate_geometry_contract(self) -> tuple[bool, str]:
        """Verify candidate geometry matches its declared representation and bounds."""
        if not isinstance(self.confidence, (int, float)) or isinstance(
            self.confidence, bool
        ):
            return False, "INVALID_CONFIDENCE_TYPE"
        if not math.isfinite(self.confidence) or not (
            0.0 <= float(self.confidence) <= 1.0
        ):
            return False, "NONFINITE_OR_OUT_OF_RANGE_CONFIDENCE"
        if self.geometry_ref is None:
            return False, "MISSING_GEOMETRY_REF"
        rep = self.representation
        g = self.geometry_ref
        if rep == CandidateRepresentation.POINT_CLOUD:
            if self.is_solid:
                return False, "POINT_CLOUD_CANNOT_BE_SOLID"
            if (
                not isinstance(g, np.ndarray)
                or g.ndim != 2
                or g.shape[1] != 3
                or len(g) == 0
            ):
                return False, "INVALID_POINT_CLOUD_ARRAY"
            if not np.isfinite(g).all():
                return False, "NONFINITE_POINT_CLOUD"
        elif rep in (
            CandidateRepresentation.ORGANIC_MESH,
            CandidateRepresentation.IMPLICIT_SURFACE,
        ):
            v_attr = getattr(g, "vertices", None)
            f_attr = getattr(g, "faces", None)
            has_mesh = (
                v_attr is not None
                and f_attr is not None
                and not callable(v_attr)
                and not callable(f_attr)
            )
            if not has_mesh:
                return False, "REPRESENTATION_REQUIRES_MESH"
            if len(v_attr) == 0 or len(f_attr) == 0:
                return False, "EMPTY_MESH_GEOMETRY"
        elif rep == CandidateRepresentation.BREP_SOLID:
            has_solid = hasattr(g, "Volume") and hasattr(g, "tessellate")
            has_mesh_solid = hasattr(g, "is_watertight") and bool(
                getattr(g, "is_watertight", False)
            )
            if not (has_solid or has_mesh_solid):
                return False, "REPRESENTATION_REQUIRES_BREP_OR_WATERTIGHT_SOLID"
        elif rep == CandidateRepresentation.BREP_SHEET:
            if self.is_solid:
                return False, "BREP_SHEET_CANNOT_BE_SOLID"
            v_attr = getattr(g, "vertices", None)
            f_attr = getattr(g, "faces", None)
            has_mesh = (
                v_attr is not None
                and f_attr is not None
                and not callable(v_attr)
                and not callable(f_attr)
            )
            has_shape = hasattr(g, "tessellate") or has_mesh
            if not has_shape:
                return False, "REPRESENTATION_REQUIRES_SURFACE"
        elif rep == CandidateRepresentation.HYBRID_CAD_MESH:
            v_attr = getattr(g, "vertices", None)
            f_attr = getattr(g, "faces", None)
            has_mesh = (
                v_attr is not None
                and f_attr is not None
                and not callable(v_attr)
                and not callable(f_attr)
            )
            has_shape = (
                (hasattr(g, "tessellate") and hasattr(g, "Volume"))
                or (isinstance(g, dict) and ("cad_part" in g or "organic_part" in g))
                or has_mesh
            )
            if not has_shape:
                return False, "REPRESENTATION_REQUIRES_HYBRID_ASSEMBLY"
        return True, "OK"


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
    capture_pose_hint: dict[str, Any] | None = (
        None  # e.g. {"recommended_angle_deg": 45.0, "position": [x,y,z], "look_at": [x,y,z]}
    )
    roi_overlay: dict[str, Any] | None = (
        None  # Bounding box or mesh zone in object coordinates
    )
    quality_thresholds: dict[str, float] = field(default_factory=dict)
    alternatives: list[str] = field(default_factory=list)
    can_skip: bool = True
    cost_estimate: dict[str, Any] = field(default_factory=dict)
    project_id: str = ""
    workflow_id: str = ""
    evidence_snapshot_hash: str = ""
    asset_hashes: list[str] = field(default_factory=list)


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
    available_devices: list[str] = field(default_factory=lambda: ["cpu"])
    model_digest: str = ""
    baseline_proxy: bool = False
    notes: str = ""


_VALID_LENGTH_UNITS = frozenset({"mm", "cm", "m"})
_CONFIRMED_SCALE_STATUSES = frozenset(
    {"USER_CONFIRMED", "CALIBRATED_MARKER", "CMM_CERTIFIED"}
)
_UNIT_TO_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0}


def validate_scale_receipt(
    receipt: Any,
    expected_asset_hash: str | None = None,
) -> tuple[bool, float, str]:
    """Fail-closed validation of a calibration / scale receipt (F-022).

    Returns `(is_valid, scale_to_mm, reason_code)`. Raw booleans without a
    backing receipt are never accepted as verified calibration.
    """
    if receipt is None or isinstance(receipt, bool) or not isinstance(receipt, dict):
        return False, 1.0, "MISSING_SCALE_RECEIPT"
    status = str(receipt.get("status", "")).upper()
    if status not in _CONFIRMED_SCALE_STATUSES and receipt.get("verified") is not True:
        return False, 1.0, "SCALE_RECEIPT_NOT_CONFIRMED"
    # Even if verified=True in dict, require explicit units and valid positive scale
    units = str(receipt.get("units", "")).lower().strip()
    if units not in _VALID_LENGTH_UNITS:
        return False, 1.0, "MISSING_OR_INVALID_UNITS"
    raw_scale = receipt.get(
        "scale_mm_per_unit", receipt.get("scale", 1.0 if units == "mm" else None)
    )
    if isinstance(raw_scale, bool) or not isinstance(raw_scale, (int, float)):
        return False, 1.0, "INVALID_SCALE_FACTOR"
    scale_val = float(raw_scale)
    if not math.isfinite(scale_val) or scale_val <= 0.0:
        return False, 1.0, "NONPOSITIVE_OR_NONFINITE_SCALE"
    reference_id = str(receipt.get("reference_id", "")).strip()
    if not reference_id:
        return False, 1.0, "MISSING_SCALE_REFERENCE_ID"
    receipt_hash = receipt.get("asset_hash")
    if expected_asset_hash and not receipt_hash:
        return False, 1.0, "SCALE_RECEIPT_ASSET_HASH_REQUIRED"
    if expected_asset_hash and str(receipt_hash) != str(expected_asset_hash):
        return False, 1.0, "SCALE_RECEIPT_ASSET_HASH_MISMATCH"
    effective_scale = (
        scale_val * _UNIT_TO_MM[units]
        if "scale_mm_per_unit" not in receipt
        else scale_val
    )
    return True, float(effective_scale), "OK"


@dataclass
class ExecutionReceipt:
    """Measured execution provenance for a dispatched backend action (§9.2)."""

    action_id: str
    backend_id: str
    actual_backend: str
    actual_device: str
    dependency_hashes: list[str] = field(default_factory=list)
    config_hash: str = ""
    model_digest: str = ""
    output_artifact_hashes: list[str] = field(default_factory=list)
    status: str = "FAILED"
    fallback_identity: str | None = None
    elapsed_seconds: float = 0.0
    measured_peak_ram_mb: float = 0.0
    measured_peak_vram_mb: float = 0.0
    loss_before: float = 0.0
    loss_after: float = 0.0
    warnings: list[str] = field(default_factory=list)


@dataclass
class ValidationReceipt:
    """Independent geometric, topological, and evidence-consistency report (§9.2)."""

    receipt_id: str
    candidate_id: str
    candidate_hash: str
    evidence_snapshot_hash: str
    topology_status: str  # "SOLID_WATERTIGHT", "OPEN_SURFACE", "INVALID_GEOMETRY"
    source_fit_rms_mm: float
    source_fit_p95_mm: float
    source_fit_max_mm: float
    model_to_source_rms_mm: float
    free_space_violation_rate: float
    unknown_critical_regions: int
    step_roundtrip: bool | None
    validation_status: str  # "VALIDATED", "REVIEW_REQUIRED", "REJECTED"
    export_eligible: bool
    reasons: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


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


def is_independent_holdout(obs_a: Observation, obs_b: Observation) -> bool:
    """Determine whether two observations can serve as mutually independent holdouts (F-077)."""
    if obs_a.id == obs_b.id:
        return False
    if obs_a.asset_hash and obs_b.asset_hash and obs_a.asset_hash == obs_b.asset_hash:
        return False
    grp_a = obs_a.correlation_group or obs_a.asset_hash or obs_a.id
    grp_b = obs_b.correlation_group or obs_b.asset_hash or obs_b.id
    if grp_a == grp_b:
        return False
    return True
