"""Master adaptive hybrid reconstruction pipeline conforming to §3, §4, §5, §9, §10."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import numpy as np
import scipy.spatial  # type: ignore[import-untyped]

from .backends.cad_backends import (
    InverseRenderingOptimizerBackend,
    MultiHypothesisCadBackend,
    PointCloudCompletionBackend,
)
from .backends.cleaning_backends import (
    ParetoCleaningBackend,
    SemanticSegmentationBackend,
)
from .backends.photogrammetry_backend import PhotogrammetryBackend
from .backends.registry import BackendRegistry
from .backends.surface_backends import (
    DualContouringSurfaceBackend,
    HybridCadMeshBridgeBackend,
    LocalPatchSurfaceBackend,
    NeuralKernelSurfaceBackend,
    PoissonSurfaceBackend,
    RbfDensitySurfaceBackend,
)
from .contracts import (
    Action,
    ActionKind,
    Candidate,
    CandidateRepresentation,
    ClarificationRequest,
    EvidenceKind,
    ExecutionReceipt,
    Observation,
    ReconstructionRequest,
    Region,
    TargetProfile,
    ValidationReceipt,
    sha256_of_array,
    sha256_of_bytes,
    validate_scale_receipt,
)
from .decision.decision_engine import DecisionEngine, DecisionResponse
from .decision.learning import ReconstructionTelemetryLogger
from .evidence_map import EvidenceMap
from .quest_fusion import QuestAdaptiveFusionEngine
from .validation import validate_candidate

logger = logging.getLogger(__name__)


@dataclass
class AdaptivePipelineResult:
    """Consolidated output of an adaptive pipeline execution run."""

    status: str  # "COMPLETED", "WAITING_FOR_INPUT", "REVIEW_REQUIRED", "FAILED"
    candidates: list[Candidate] = field(default_factory=list)
    active_candidate: Candidate | None = None
    clarification_request: ClarificationRequest | None = None
    evidence_map: EvidenceMap | None = None
    regions: list[Region] = field(default_factory=list)
    action_trace: list[str] = field(default_factory=list)
    execution_receipts: list[ExecutionReceipt] = field(default_factory=list)
    validation_receipts: list[ValidationReceipt] = field(default_factory=list)
    step_count: int = 0
    total_elapsed_seconds: float = 0.0
    quality_metrics: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)


def _compute_weighted_residuals(
    regions: list[Region],
    distributions: dict[str, np.ndarray] | None = None,
) -> dict[str, float | None]:
    """Aggregate exact measured-point residuals, not regional RMS summaries."""
    samples = [
        value
        for region in regions
        for value in (distributions or {}).get(region.id, ())
        if math.isfinite(float(value))
    ]
    if not samples:
        return {
            "residuals_rms_mm": None,
            "residuals_p95_mm": None,
            "residuals_max_mm": None,
        }
    values = np.asarray(samples, dtype=np.float64)
    return {
        "residuals_rms_mm": float(np.sqrt(np.mean(values**2))),
        "residuals_p95_mm": float(np.percentile(values, 95)),
        "residuals_max_mm": float(np.max(values)),
    }


def _candidate_rank_key(c: Candidate) -> tuple[int, int, float, int, float, float]:
    """Prefer current evidence validation and geometric fidelity over representation."""
    rep_tier_map = {
        CandidateRepresentation.BREP_SOLID: 3,
        CandidateRepresentation.HYBRID_CAD_MESH: 3,
        CandidateRepresentation.ORGANIC_MESH: 2,
        CandidateRepresentation.IMPLICIT_SURFACE: 2,
        CandidateRepresentation.BREP_SHEET: 1,
        CandidateRepresentation.POINT_CLOUD: 0,
    }
    rep_tier = rep_tier_map.get(c.representation, 1)
    status_rank = {
        "VALIDATED": 3,
        "REVIEW_REQUIRED": 2,
        "UNVALIDATED": 1,
        "REJECTED": 0,
    }.get(c.validation_status, 0)
    viol = float(c.metrics.get("free_space_violation_rate", math.inf))
    no_viol = 1 if viol <= 0.01 else 0
    rms = float(c.metrics.get("source_fit_rms_mm", 999.0))
    if not math.isfinite(rms):
        rms = 999.0
    solid_tie = 1 if c.is_solid and status_rank >= 2 else 0
    return (status_rank, no_viol, -rms, rep_tier, float(solid_tie), float(c.confidence))


_CLARIFICATION_SPECS: dict[str, tuple[str, str, bool]] = {
    ActionKind.REQUEST_CALIBRATION.value: (
        "MARKER",
        "Měřítko skenu není metrologicky potvrzeno (chybí ScaleReceipt).",
        False,
    ),
    ActionKind.REQUEST_MARKER.value: (
        "MARKER",
        "Vyfotografujte kalibrační marker vedle dílu pro ověření měřítka.",
        False,
    ),
    ActionKind.REQUEST_PHOTO.value: (
        "PHOTO",
        "Přidejte referenční fotografii zakryté nebo nejasné oblasti.",
        True,
    ),
    ActionKind.REQUEST_PHOTO_PAIR.value: (
        "PHOTO_PAIR",
        "Pořiďte stereo dvojici fotografií pro fotogrammetrické doplnění.",
        True,
    ),
    ActionKind.REQUEST_QUEST_VIEW.value: (
        "QUEST_VIEW",
        "Nasměrujte Meta Quest 3 na vyznačený region pro doplnění detailů.",
        True,
    ),
    ActionKind.REQUEST_FERRET_PATCH.value: (
        "FERRET_PATCH",
        "Doskenujte chybějící oblast pomocí Creality Ferret.",
        True,
    ),
    ActionKind.REQUEST_FLIP.value: (
        "PART_FLIP",
        "Otočte díl a pořiďte sken spodní/zakryté strany.",
        True,
    ),
    ActionKind.REQUEST_DIMENSION.value: (
        "DIMENSION",
        "Zadejte nebo změřte známý referenční rozměr (mm).",
        True,
    ),
    ActionKind.REQUEST_DISASSEMBLY.value: (
        "DISASSEMBLY",
        "Rozdělte sestavu pro samostatný sken dílu bez přípravku.",
        True,
    ),
}


def _icp_align_clouds(
    source: np.ndarray, target: np.ndarray, max_iters: int = 12
) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Return rigid Kabsch/ICP alignment, its transform and before/after RMS."""
    src = np.asarray(source, dtype=np.float64)
    tgt = np.asarray(target, dtype=np.float64)
    se3 = np.eye(4)
    if len(src) < 10 or len(tgt) < 10:
        return src, se3, float("inf"), float("inf")
    tree = scipy.spatial.cKDTree(tgt)
    d0, _ = tree.query(src, k=1)
    rms_before = float(np.sqrt(np.mean(d0**2)))

    # Coarse centroid translation if clouds are visibly shifted
    se3[:3, 3] = tgt.mean(axis=0) - src.mean(axis=0)
    cur = src + se3[:3, 3]
    for _ in range(max_iters):
        dists, nn = tree.query(cur, k=1)
        med = max(float(np.median(dists)) * 2.5, 1.0)
        keep = dists <= med
        if int(np.sum(keep)) < 8:
            break
        p = cur[keep]
        q = tgt[nn[keep]]
        p_c = p - p.mean(axis=0)
        q_c = q - q.mean(axis=0)
        h_mat = p_c.T @ q_c
        u, _, vt = np.linalg.svd(h_mat)
        r_mat = vt.T @ u.T
        if np.linalg.det(r_mat) < 0:
            vt[-1, :] *= -1.0
            r_mat = vt.T @ u.T
        t_vec = q.mean(axis=0) - r_mat @ p.mean(axis=0)
        se3[:3, :3] = r_mat @ se3[:3, :3]
        se3[:3, 3] = r_mat @ se3[:3, 3] + t_vec
        next_pts = (r_mat @ cur.T).T + t_vec
        if float(np.max(np.linalg.norm(next_pts - cur, axis=1))) < 1e-4:
            cur = next_pts
            break
        cur = next_pts

    d1, _ = tree.query(cur, k=1)
    rms_after = float(np.sqrt(np.mean(d1**2)))
    return cur, se3, rms_before, rms_after


class AdaptiveReconstructionPipeline:
    """Self-adapting, multi-algorithmic closed-loop reconstruction orchestrator."""

    def __init__(
        self,
        registry: BackendRegistry | None = None,
        telemetry_dir: Path | str | None = None,
        checkpoint_dir: Path | str | None = None,
    ) -> None:
        if registry is None:
            self.registry = BackendRegistry()
            self.registry.register(PhotogrammetryBackend())
            self.registry.register(PoissonSurfaceBackend())
            self.registry.register(LocalPatchSurfaceBackend())
            self.registry.register(NeuralKernelSurfaceBackend())
            self.registry.register(RbfDensitySurfaceBackend())
            self.registry.register(DualContouringSurfaceBackend())
            self.registry.register(HybridCadMeshBridgeBackend())
            self.registry.register(MultiHypothesisCadBackend())
            self.registry.register(PointCloudCompletionBackend())
            self.registry.register(InverseRenderingOptimizerBackend())
            self.registry.register(ParetoCleaningBackend())
            self.registry.register(SemanticSegmentationBackend())
        else:
            self.registry = registry

        self.decision_engine = DecisionEngine()
        self.quest_engine = QuestAdaptiveFusionEngine()
        self.telemetry = ReconstructionTelemetryLogger(telemetry_dir)
        self.checkpoint_dir = (
            Path(checkpoint_dir) if checkpoint_dir is not None else None
        )

    def run(
        self,
        scan_points: np.ndarray,
        reference_photos: list[dict[str, Any]] | None = None,
        scale_receipt: dict[str, Any] | None = None,
        scale_verified: bool | None = None,
        profile: TargetProfile = TargetProfile.BALANCED,
        max_steps: int = 6,
        project_id: str = "proj_adaptive",
        workflow_id: str | None = None,
        project_revision: int = 1,
        sensor_calibration_id: str | None = None,
        primary_transform_to_part: np.ndarray | None = None,
        primary_source_sha256: str | None = None,
        registration_workflow_id: str | None = None,
        extra_scan_clouds: list[np.ndarray] | None = None,
        extra_scan_calibration_ids: list[str] | None = None,
        extra_scan_source_hashes: list[str] | None = None,
        extra_scan_scale_mm: list[float] | None = None,
        extra_scan_transforms: list[np.ndarray] | None = None,
        quest_observations: list[np.ndarray] | None = None,
        existing_candidates: list[Candidate] | None = None,
        resolved_inputs: dict[str, Any] | None = None,
        dimension_constraints: list[dict[str, Any]] | None = None,
        on_step_checkpoint: Callable[[int, str, list[Candidate], EvidenceMap], None]
        | None = None,
        checkpoint_store: Any | None = None,
        resume_from_checkpoint: bool = False,
    ) -> AdaptivePipelineResult:
        """Execute closed-loop adaptive reconstruction with strict calibration, action identity, and validation gates."""
        start_time = time.perf_counter()
        self.decision_engine.ranker.reset_execution_history()
        wf_id = workflow_id or f"wf_{uuid.uuid4().hex[:12]}"
        action_trace: list[str] = []
        execution_receipts: list[ExecutionReceipt] = []
        validation_receipts: list[ValidationReceipt] = []
        diagnostics: dict[str, Any] = {
            "backends_probed": len(self.registry.list_capabilities()),
            "profile": profile.value,
            "workflow_id": wf_id,
            "checkpoint_resumed": False,
        }
        resolved_inputs = resolved_inputs or {}
        dimension_input = resolved_inputs.get("DIMENSION", {})
        dimension_constraints = dimension_constraints or (
            [dimension_input]
            if isinstance(dimension_input, dict) and "mm" in dimension_input
            else []
        )
        resolved_kinds = set(resolved_inputs)
        excluded_action_kinds = {
            action
            for action, (kind, _why, _can_skip) in _CLARIFICATION_SPECS.items()
            if kind in resolved_kinds
        }

        pts = np.asarray(scan_points)
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 10:
            return AdaptivePipelineResult(
                status="FAILED",
                diagnostics={**diagnostics, "error": "INSUFFICIENT_SCAN_POINTS"},
            )
        if not np.isfinite(pts).all():
            return AdaptivePipelineResult(
                status="FAILED",
                diagnostics={**diagnostics, "error": "INPUT_CONTAINS_NAN_OR_INF"},
            )
        primary_transform = None
        if primary_transform_to_part is not None:
            from .quest_fusion import validate_rigid_se3

            try:
                primary_transform = validate_rigid_se3(primary_transform_to_part)
            except ValueError as exc:
                return AdaptivePipelineResult(
                    status="FAILED",
                    diagnostics={**diagnostics, "error": str(exc)},
                )
        validated_extra_transforms = None
        if extra_scan_transforms is not None:
            from .quest_fusion import validate_rigid_se3

            if len(extra_scan_transforms) != len(extra_scan_clouds or []):
                return AdaptivePipelineResult(
                    status="FAILED",
                    diagnostics={
                        **diagnostics,
                        "error": "SUPPLEMENTAL_TRANSFORM_COUNT_MISMATCH",
                    },
                )
            try:
                validated_extra_transforms = [
                    validate_rigid_se3(matrix) for matrix in extra_scan_transforms
                ]
            except ValueError as exc:
                return AdaptivePipelineResult(
                    status="FAILED",
                    diagnostics={**diagnostics, "error": str(exc)},
                )
        scan_hash = sha256_of_array(pts)
        diagnostics["scan_hash"] = scan_hash

        # F-022: Enforce explicit calibration receipt; reject raw self-asserted scale_verified=True!
        if scale_verified is True and scale_receipt is None:
            diagnostics["scale_warning"] = (
                "SELF_ASSERTED_BOOLEAN_REJECTED_REQUIRE_SCALE_RECEIPT"
            )
            is_scale_confirmed = False
            scale_factor_mm = 1.0
        elif scale_verified is False:
            is_scale_confirmed = False
            scale_factor_mm = 1.0
        else:
            is_scale_confirmed, scale_factor_mm, scale_reason = validate_scale_receipt(
                scale_receipt, expected_asset_hash=scan_hash
            )
            diagnostics["scale_validation"] = scale_reason

        if is_scale_confirmed and scale_factor_mm != 1.0:
            pts = pts.astype(np.float64, copy=False) * scale_factor_mm
        if primary_transform is not None:
            pts = pts @ primary_transform[:3, :3].T + primary_transform[:3, 3]
        if not np.isfinite(pts).all() or float(np.max(np.abs(pts))) > 50_000:
            return AdaptivePipelineResult(
                status="FAILED",
                diagnostics={
                    **diagnostics,
                    "error": "TRANSFORMED_SCAN_OUT_OF_RANGE_MM",
                },
            )
        if np.any(pts.max(axis=0) - pts.min(axis=0) > 50_000):
            return AdaptivePipelineResult(
                status="FAILED",
                diagnostics={**diagnostics, "error": "TRANSFORMED_SCAN_OUT_OF_RANGE_MM"},
            )

        if checkpoint_store is None and self.checkpoint_dir is not None:
            from ..reconstruction_checkpoints import ReconstructionCheckpointStore

            photo_hashes = []
            for photo in reference_photos or []:
                if isinstance(photo.get("image_bytes"), (bytes, bytearray)):
                    photo_hashes.append(sha256_of_bytes(bytes(photo["image_bytes"])))
                elif isinstance(photo.get("image_bgr"), np.ndarray):
                    photo_hashes.append(sha256_of_array(photo["image_bgr"]))
                else:
                    photo_hashes.append(
                        sha256_of_bytes(str(sorted(photo.items())).encode("utf-8"))
                    )
            checkpoint_inputs = {
                "project_id": project_id,
                "workflow_id": wf_id,
                "scan_hash": scan_hash,
                "profile": profile.value,
                "max_steps": max_steps,
                "project_revision": project_revision,
                "scale_receipt": scale_receipt,
                "primary_source_sha256": primary_source_sha256,
                "primary_transform": primary_transform.tolist()
                if primary_transform is not None
                else None,
                "registration_workflow_id": registration_workflow_id,
                "extra_scan_hashes": [
                    sha256_of_array(np.asarray(cloud))
                    for cloud in extra_scan_clouds or []
                ],
                "extra_scan_calibration_ids": extra_scan_calibration_ids,
                "extra_scan_source_hashes": extra_scan_source_hashes,
                "extra_scan_scale_mm": extra_scan_scale_mm,
                "extra_scan_transforms": [
                    matrix.tolist() for matrix in validated_extra_transforms or []
                ],
                "quest_hashes": [
                    sha256_of_array(np.asarray(cloud))
                    for cloud in quest_observations or []
                ],
                "candidate_hashes": [
                    candidate.geometry_hash for candidate in existing_candidates or []
                ],
                "photo_hashes": photo_hashes,
                "dimension_constraints": dimension_constraints,
                "resolved_inputs": resolved_inputs,
            }
            checkpoint_fingerprint = sha256_of_bytes(
                json.dumps(
                    checkpoint_inputs,
                    sort_keys=True,
                    separators=(",", ":"),
                    default=str,
                ).encode("utf-8")
            )
            checkpoint_store = ReconstructionCheckpointStore(
                self.checkpoint_dir / wf_id,
                source_sha256=scan_hash,
                parameters={"input_fingerprint": checkpoint_fingerprint},
            )
        elif resume_from_checkpoint and checkpoint_store is None:
            diagnostics["checkpoint_resume_fallback"] = "CHECKPOINT_UNAVAILABLE"

        # 1. Initialize Evidence Map & ingest content-addressed raw scan (F-024, F-064)
        evidence_map = EvidenceMap(voxel_size_mm=2.0)
        raw_obs = Observation(
            id=f"raw_scan_{scan_hash[:12]}",
            asset_hash=sha256_of_array(pts),
            source_kind="FERRET_SCAN",
            sensor_calibration_id=sensor_calibration_id,
            frame_id="object_local_mm",
            transform_revision=project_revision,
            samples=pts,
            evidence_kind=EvidenceKind.RAW_MEASURED,
            metadata={
                "point_count": len(pts),
                "project_id": project_id,
                "workflow_id": wf_id,
                "source_asset_sha256": primary_source_sha256 or scan_hash,
                "registration_workflow_id": registration_workflow_id,
                "registration_transform": primary_transform.tolist()
                if primary_transform is not None
                else None,
            },
        )
        evidence_map.add_observation(raw_obs)
        evidence_map.partition_regions()
        action_trace.append("INIT_EVIDENCE_MAP")

        if reference_photos:
            for idx, photo_data in enumerate(reference_photos):
                if isinstance(photo_data.get("image_bytes"), (bytes, bytearray)):
                    p_hash = sha256_of_bytes(bytes(photo_data["image_bytes"]))
                elif isinstance(photo_data.get("image_bgr"), np.ndarray):
                    p_hash = sha256_of_array(photo_data["image_bgr"])
                else:
                    p_hash = sha256_of_bytes(
                        str(sorted(photo_data.items())).encode("utf-8")
                    )
                photo_obs = Observation(
                    id=f"photo_{p_hash[:12]}_{idx}",
                    asset_hash=p_hash,
                    source_kind="REFERENCE_PHOTO",
                    sensor_calibration_id=photo_data.get("calibration_id"),
                    frame_id="object_local_mm",
                    transform_revision=project_revision,
                    metadata=dict(photo_data),
                    evidence_kind=EvidenceKind.IMAGE_CONSTRAINED,
                )
                evidence_map.add_observation(photo_obs)
            action_trace.append(f"INGEST_{len(reference_photos)}_PHOTOS")

        candidates: list[Candidate] = []
        best_validated: Candidate | None = None
        if extra_scan_clouds:
            for e_idx, e_cloud in enumerate(extra_scan_clouds):
                e_pts = np.asarray(e_cloud)
                if (
                    e_pts.ndim == 2
                    and e_pts.shape[1] == 3
                    and len(e_pts) >= 10
                    and np.isfinite(e_pts).all()
                ):
                    if is_scale_confirmed and scale_factor_mm != 1.0:
                        e_pts = e_pts.astype(np.float64, copy=False) * scale_factor_mm
                    if validated_extra_transforms is not None:
                        matrix = validated_extra_transforms[e_idx]
                        e_pts = e_pts @ matrix[:3, :3].T + matrix[:3, 3]
                    if (
                        not np.isfinite(e_pts).all()
                        or float(np.max(np.abs(e_pts))) > 50_000
                    ):
                        return AdaptivePipelineResult(
                            status="FAILED",
                            diagnostics={
                                **diagnostics,
                                "error": "TRANSFORMED_SUPPLEMENTAL_SCAN_OUT_OF_RANGE_MM",
                            },
                        )
                    eh = (
                        extra_scan_source_hashes[e_idx]
                        if extra_scan_source_hashes
                        and e_idx < len(extra_scan_source_hashes)
                        else sha256_of_array(e_pts)
                    )
                    evidence_map.add_observation(
                        Observation(
                            id=f"extra_scan_{eh[:12]}_{e_idx}",
                            asset_hash=eh,
                            source_kind="FERRET_SCAN",
                            sensor_calibration_id=(
                                extra_scan_calibration_ids[e_idx]
                                if extra_scan_calibration_ids
                                and e_idx < len(extra_scan_calibration_ids)
                                else sensor_calibration_id
                            ),
                            frame_id="object_local_mm",
                            transform_revision=project_revision,
                            samples=e_pts,
                            evidence_kind=EvidenceKind.RAW_MEASURED,
                            metadata={
                                "source_asset_sha256": eh,
                                "registration_transform": matrix.tolist()
                                if validated_extra_transforms is not None
                                else None,
                                "registration_workflow_id": registration_workflow_id,
                                "scale_mm_per_source_unit": (
                                    extra_scan_scale_mm[e_idx]
                                    if extra_scan_scale_mm
                                    and e_idx < len(extra_scan_scale_mm)
                                    else scale_factor_mm
                                ),
                            },
                        )
                    )
            evidence_map.refresh_region_metrics()
            action_trace.append(f"INGEST_{len(extra_scan_clouds)}_EXTRA_SCANS")

        if quest_observations:
            for q_idx, q_cloud in enumerate(quest_observations):
                q_pts = np.asarray(q_cloud)
                if (
                    q_pts.ndim == 2
                    and q_pts.shape[1] == 3
                    and len(q_pts) >= 5
                    and np.isfinite(q_pts).all()
                ):
                    qh = sha256_of_array(q_pts)
                    # F-055: Quest review-only artifacts remain strictly IMAGE_CONSTRAINED unless calibrated
                    evidence_map.add_observation(
                        Observation(
                            id=f"quest_review_{qh[:12]}_{q_idx}",
                            asset_hash=qh,
                            source_kind="QUEST_STEREO",
                            sensor_calibration_id=None,
                            frame_id="object_local_mm",
                            transform_revision=project_revision,
                            samples=q_pts,
                            evidence_kind=EvidenceKind.IMAGE_CONSTRAINED,
                            metadata={"review_only": True},
                        ),
                        carve_free_space=False,
                    )
            action_trace.append(f"INGEST_{len(quest_observations)}_QUEST_REVIEW_CLOUDS")

        if existing_candidates:
            for seed in existing_candidates:
                if not seed.region_ids:
                    seed.region_ids = list(evidence_map.regions.keys())
                vr = validate_candidate(
                    seed, evidence_map, dimension_constraints=dimension_constraints
                )
                validation_receipts.append(vr)
                if vr.validation_status != "REJECTED":
                    candidates.append(seed)
                    evidence_map.register_candidate(seed)
                    if vr.validation_status == "VALIDATED":
                        if best_validated is None or _candidate_rank_key(
                            seed
                        ) > _candidate_rank_key(best_validated):
                            best_validated = seed
            action_trace.append(f"INGEST_{len(existing_candidates)}_PRIOR_CANDIDATES")

        step = 0
        clarification_request: ClarificationRequest | None = None
        available_backends = self.registry.available_backend_ids()

        if resume_from_checkpoint and checkpoint_store is not None:
            latest = checkpoint_store.load_latest()
            if latest is not None and latest[0].startswith("adaptive_step_"):
                from .checkpoint import restore_pipeline_state

                _, saved_arrays, saved_state = latest
                evidence_map, candidates, saved_state = restore_pipeline_state(
                    saved_arrays, saved_state
                )
                ranker_state = saved_state["ranker"]
                ranker = self.decision_engine.ranker
                ranker.executed_action_hashes = set(
                    ranker_state["executed_action_hashes"]
                )
                ranker.action_failure_counts = dict(
                    ranker_state["action_failure_counts"]
                )
                ranker.consecutive_stagnant_iterations = ranker_state[
                    "consecutive_stagnant_iterations"
                ]
                ranker.last_loss = ranker_state["last_loss"]
                ranker.evidence_revision = ranker_state.get("evidence_revision", evidence_map.revision)
                predictor = ranker.loss_predictor
                predictor.weights = ranker_state["loss_predictor"]["weights"]
                predictor.model_version = ranker_state["loss_predictor"][
                    "model_version"
                ]
                predictor.is_trained = ranker_state["loss_predictor"]["is_trained"]
                predictor.train_record_count = ranker_state["loss_predictor"][
                    "train_record_count"
                ]
                action_trace = list(saved_state["action_trace"])
                execution_receipts = [
                    ExecutionReceipt(**item)
                    for item in saved_state["execution_receipts"]
                ]
                validation_receipts = [
                    ValidationReceipt(**item)
                    for item in saved_state["validation_receipts"]
                ]
                step = int(saved_state["step"])
                diagnostics["checkpoint_resumed"] = True
                best_validated = next(
                    (
                        candidate
                        for candidate in candidates
                        if candidate.validation_status == "VALIDATED"
                    ),
                    None,
                )

        def checkpoint_step(step_num: int, action_name: str) -> None:
            if checkpoint_store is not None:
                from .checkpoint import serialize_pipeline_state

                try:
                    arrays, state = serialize_pipeline_state(
                        evidence_map,
                        candidates,
                        step=step_num,
                        action_trace=action_trace,
                        ranker=self.decision_engine.ranker,
                        execution_receipts=execution_receipts,
                        validation_receipts=validation_receipts,
                    )
                    checkpoint_store.save(
                        f"adaptive_step_{step_num:06d}", arrays, state
                    )
                except Exception as exc:
                    diagnostics["checkpoint_error"] = type(exc).__name__
                    logger.warning("Adaptive step checkpoint skipped: %s", exc)
            if on_step_checkpoint is not None:
                on_step_checkpoint(step_num, action_name, candidates, evidence_map)

        # 2. Closed-loop decision & execution cycle (F-001, F-002, F-026, F-027)
        while step < max_steps:
            self.decision_engine.ranker.prepare_evidence(evidence_map.revision)
            step += 1
            snapshot = {
                "observations": [
                    {
                        "id": obs.id,
                        "asset_hash": obs.asset_hash,
                        "samples_sha256": sha256_of_array(obs.samples),
                        "normals_sha256": sha256_of_array(obs.normals)
                        if obs.normals is not None
                        else None,
                        "transform_revision": obs.transform_revision,
                        "sensor_calibration_id": obs.sensor_calibration_id,
                        "frame_id": obs.frame_id,
                        "pose_uncertainty": obs.pose_uncertainty,
                        "metadata": obs.metadata,
                    }
                    for obs in sorted(
                        evidence_map.observations.values(), key=lambda item: item.id
                    )
                ],
                "dimension_constraints": dimension_constraints,
            }
            snap_hash = sha256_of_bytes(
                json.dumps(
                    snapshot, sort_keys=True, separators=(",", ":"), default=str
                ).encode("utf-8")
            )
            loss_before = self.decision_engine.ranker._compute_system_loss(
                evidence_map, candidates
            )

            decision: DecisionResponse = self.decision_engine.decide_next_step(
                evidence_map=evidence_map,
                candidates=candidates,
                scale_verified=is_scale_confirmed,
                profile=profile,
                available_backends=available_backends,
                excluded_action_kinds=excluded_action_kinds,
            )
            selected_action = decision.selected_option
            chosen_backend = decision.backend_id
            chosen_action_id = decision.action_id or f"act_{step}"
            target_reg_ids = (
                list(decision.target_region_ids)
                if decision.target_region_ids
                else list(evidence_map.regions.keys())
            )
            action_trace.append(
                f"STEP_{step}:{selected_action}:{chosen_backend or 'none'}"
            )
            if selected_action == ActionKind.REQUEST_INTENT.value:
                diagnostics["unsupported_action"] = (
                    "OBJECT_INTENT_UNSUPPORTED_NO_GEOMETRY_CONSUMER"
                )
                break
            logger.info(
                "Adaptive Step %d Decision: %s backend=%s (layer %d)",
                step,
                selected_action,
                chosen_backend,
                decision.layer_used,
            )

            if selected_action in (
                ActionKind.STOP.value,
                ActionKind.EXPORT_REVIEW.value,
            ):
                # F-005: Hard gate — validate unvalidated candidates before leaving loop!
                for c in candidates:
                    if c.validation_report_id is None or evidence_map.dirty_regions:
                        vr = validate_candidate(
                            c, evidence_map, dimension_constraints=dimension_constraints
                        )
                        validation_receipts.append(vr)
                if selected_action == ActionKind.EXPORT_REVIEW.value:
                    has_export = any(
                        c.validation_status == "VALIDATED" and c.export_approved
                        for c in candidates
                    )
                    if not has_export:
                        diagnostics["export_blocked_reason"] = (
                            "NO_VALIDATED_EXPORT_ELIGIBLE_CANDIDATE"
                        )
                break

            if selected_action in _CLARIFICATION_SPECS:
                input_kind, default_why, can_skip_default = _CLARIFICATION_SPECS[
                    selected_action
                ]
                pose_hint = None
                clar_regions = target_reg_ids
                expected_gain = 10.0 if not can_skip_default else 2.5
                why_text = default_why
                if input_kind in (
                    "PHOTO",
                    "PHOTO_PAIR",
                    "QUEST_VIEW",
                    "FERRET_PATCH",
                    "PART_FLIP",
                ):
                    roi_regions = [
                        evidence_map.regions[rid]
                        for rid in target_reg_ids
                        if rid in evidence_map.regions
                    ]
                    nbv = self.quest_engine.compute_next_best_view(
                        evidence_map, target_regions=roi_regions or None
                    )
                    clar_regions = nbv.target_region_ids or target_reg_ids
                    expected_gain = nbv.expected_gain
                    why_text = nbv.hud_guidance_text or default_why
                    pose_hint = {
                        "azimuth_deg": nbv.azimuth_deg,
                        "elevation_deg": nbv.elevation_deg,
                        "position": nbv.recommended_position.tolist(),
                        "look_at": nbv.look_at.tolist(),
                        "recommends_flip": nbv.recommends_flip,
                    }
                clarification_request = ClarificationRequest(
                    request_id=f"req_{input_kind.lower()}_{uuid.uuid4().hex[:10]}",
                    region_ids=clar_regions,
                    hypothesis_ids=[c.id for c in candidates],
                    expected_revision=project_revision,
                    accepted_input_kind=input_kind,
                    why=why_text,
                    expected_gain=expected_gain,
                    capture_pose_hint=pose_hint,
                    can_skip=can_skip_default,
                    project_id=project_id,
                    workflow_id=wf_id,
                    evidence_snapshot_hash=snap_hash,
                    asset_hashes=[
                        o.asset_hash for o in evidence_map.observations.values()
                    ],
                )
                break

            # Build scoped target regions & executed action descriptor (F-001, F-032)
            target_regions = [
                evidence_map.regions[rid]
                for rid in target_reg_ids
                if rid in evidence_map.regions
            ]
            if not target_regions:
                target_regions = list(evidence_map.regions.values())
            exec_action = Action(
                id=chosen_action_id,
                backend_id=chosen_backend or "unknown",
                operation=ActionKind(selected_action)
                if selected_action in {e.value for e in ActionKind}
                else ActionKind.RUN_BACKEND,
                target_regions=[r.id for r in target_regions],
            )

            # F-003: VALIDATE runs real geometric validator, NEVER semantic_segmentation!
            if selected_action == ActionKind.VALIDATE.value:
                validated_any = False
                for cand in candidates:
                    vr = validate_candidate(
                        cand, evidence_map, dimension_constraints=dimension_constraints
                    )
                    validation_receipts.append(vr)
                    validated_any = True
                    if cand.validation_status == "VALIDATED":
                        best_validated = cand
                if validated_any and not evidence_map.conflicts:
                    # Clear dirty flags ONLY for regions actually covered by a VALIDATED candidate!
                    clean_rids = {
                        rid
                        for cand in candidates
                        if cand.validation_status == "VALIDATED"
                        for rid in cand.region_ids
                    }
                    if clean_rids:
                        evidence_map.clear_dirty(clean_rids)
                loss_after = self.decision_engine.ranker._compute_system_loss(
                    evidence_map, candidates
                )
                self.decision_engine.ranker.record_execution(
                    exec_action, loss_after, success=validated_any
                )
                self.telemetry.record_step(
                    project_id=project_id,
                    state_features=self.decision_engine.ranker._extract_aggregate_features(
                        evidence_map, target_reg_ids, candidates
                    ),
                    available_actions=[],
                    chosen_action=exec_action,
                    status="SUCCESS" if validated_any else "FAILED",
                    runtime_s=0.01,
                    loss_before=loss_before,
                    loss_after=loss_after,
                    candidates=candidates,
                    input_hashes=[
                        o.asset_hash for o in evidence_map.observations.values()
                    ],
                    validation_report_id=validation_receipts[-1].receipt_id
                    if validation_receipts
                    else None,
                )
                checkpoint_step(step, selected_action)
                continue

            # F-031 & B-06: Global FPFH + Point-to-Plane GICP rigid registration across measured scans
            if selected_action == ActionKind.RETRY_REGISTER.value:
                from .backends.cleaning_backends import global_fpfh_plus_gicp_align

                measured_observations = [
                    o
                    for o in evidence_map.observations.values()
                    if o.evidence_kind
                    in (EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED)
                    and len(o.samples) >= 10
                ]
                reg_ok = False
                rms_b = float("inf")
                rms_a = float("inf")
                if len(measured_observations) >= 2:
                    aligned, _se3, rms_b, rms_a, _reg_diag = (
                        global_fpfh_plus_gicp_align(
                            measured_observations[1].samples,
                            measured_observations[0].samples,
                        )
                    )
                    if not (math.isfinite(rms_a) and rms_a <= rms_b):
                        aligned_fallback, fallback_se3, fb_b, fb_a = _icp_align_clouds(
                            measured_observations[1].samples,
                            measured_observations[0].samples,
                        )
                        if math.isfinite(fb_a) and fb_a < rms_a:
                            aligned, rms_b, rms_a = aligned_fallback, fb_b, fb_a
                            _se3 = fallback_se3
                    if math.isfinite(rms_a) and rms_a <= rms_b + 0.05:
                        registered = measured_observations[1]
                        registered.metadata.update(
                            {
                                "registration_target_observation_id": measured_observations[
                                    0
                                ].id,
                                "registration_transform": np.asarray(_se3).tolist(),
                                "registration_rms_before_mm": rms_b,
                                "registration_rms_after_mm": rms_a,
                            }
                        )
                        evidence_map.update_observation_pose_or_calibration(
                            registered.id,
                            new_transform_revision=max(
                                project_revision, registered.transform_revision + 1
                            ),
                            new_samples=aligned,
                        )
                        registered.evidence_kind = EvidenceKind.REGISTERED_MEASURED
                        evidence_map.refresh_region_metrics()
                        reg_ok = True
                loss_after = self.decision_engine.ranker._compute_system_loss(
                    evidence_map, candidates
                )
                exec_receipt = ExecutionReceipt(
                    action_id=chosen_action_id,
                    backend_id=chosen_backend or "icp_registrar",
                    actual_backend="icp_registrar",
                    actual_device="cpu",
                    dependency_hashes=[
                        o.asset_hash for o in evidence_map.observations.values()
                    ],
                    status="SUCCESS" if reg_ok else "FAILED",
                    elapsed_seconds=0.02,
                    loss_before=loss_before,
                    loss_after=loss_after,
                    warnings=[]
                    if reg_ok
                    else ["RETRY_REGISTER_INSUFFICIENT_OR_DIVERGED"],
                )
                execution_receipts.append(exec_receipt)
                self.decision_engine.ranker.record_execution(
                    exec_action, loss_after, success=reg_ok
                )
                checkpoint_step(step, selected_action)
                continue

            # Dispatch EXACT backend chosen by DecisionEngine / ActionRanker (F-001, F-002!)
            if not chosen_backend:
                logger.warning(
                    "Decision missing backend_id for action %s", selected_action
                )
                self.decision_engine.ranker.record_execution(
                    exec_action, loss_before, success=False
                )
                continue

            req_params: dict[str, Any] = (
                {"resolution": 36, "local_refinement": True}
                if selected_action == ActionKind.REFINE_LOCAL.value
                else {}
            )
            req_params["resolved_inputs"] = resolved_inputs
            req = ReconstructionRequest(
                request_id=f"req_{uuid.uuid4().hex[:12]}",
                observations=list(evidence_map.observations.values()),
                target_regions=target_regions,
                profile=profile,
                parameters=req_params,
            )
            backend_res = self.registry.execute_backend(chosen_backend, req)
            exec_receipt = ExecutionReceipt(
                action_id=chosen_action_id,
                backend_id=chosen_backend,
                actual_backend=backend_res.backend_id,
                actual_device=str(
                    backend_res.diagnostic_details.get("device")
                    or backend_res.diagnostic_details.get("actual_device")
                    or ("cpu" if backend_res.diagnostic_details.get("scheduler_assigned_device") == "cpu" else "unknown")
                ),
                dependency_hashes=[o.asset_hash for o in req.observations],
                output_artifact_hashes=[
                    c.artifact_hash for c in backend_res.candidates
                ],
                status=backend_res.status,
                elapsed_seconds=backend_res.elapsed_seconds,
                measured_peak_ram_mb=backend_res.peak_ram_mb,
                measured_peak_vram_mb=backend_res.peak_vram_mb,
                loss_before=loss_before,
                warnings=list(backend_res.warnings),
            )

            if backend_res.status in ("SUCCESS", "PARTIAL"):
                for cand in backend_res.candidates:
                    cand.producing_actions.append(chosen_action_id)
                    cand.evidence_ids = [o.id for o in req.observations]
                    # Run immediate validation so region residuals and violations are measured (F-003, F-070)
                    vr = validate_candidate(
                        cand, evidence_map, dimension_constraints=dimension_constraints
                    )
                    validation_receipts.append(vr)
                    # F-070 Rollback gate: reject REFINE_LOCAL regressions relative to best prior valid/reviewable candidate
                    best_prior = best_validated or (
                        sorted(
                            [
                                c
                                for c in candidates
                                if c.validation_status != "REJECTED"
                            ],
                            key=_candidate_rank_key,
                            reverse=True,
                        )[0]
                        if any(c.validation_status != "REJECTED" for c in candidates)
                        else None
                    )
                    is_regression = (
                        selected_action == ActionKind.REFINE_LOCAL.value
                        and best_prior is not None
                        and (
                            vr.validation_status == "REJECTED"
                            or (
                                best_validated is not None
                                and vr.validation_status != "VALIDATED"
                            )
                            or (
                                math.isfinite(vr.source_fit_rms_mm)
                                and vr.source_fit_rms_mm
                                > float(
                                    best_prior.metrics.get("source_fit_rms_mm", 999.0)
                                )
                                + 0.05
                            )
                        )
                    )
                    if is_regression:
                        assert best_prior is not None
                        cand.validation_status = "REJECTED"
                        cand.export_approved = False
                        diagnostics["rollbacks"] = (
                            int(diagnostics.get("rollbacks", 0)) + 1
                        )
                        action_trace.append(
                            f"ROLLBACK_STEP_{step}:PRESERVED_{best_prior.id}"
                        )
                        continue
                    if vr.validation_status != "REJECTED":
                        candidates.append(cand)
                        evidence_map.register_candidate(cand)
                        if vr.validation_status == "VALIDATED":
                            if best_validated is None or _candidate_rank_key(
                                cand
                            ) > _candidate_rank_key(best_validated):
                                best_validated = cand
                    else:
                        logger.info(
                            "Candidate %s rejected by geometric validator: %s",
                            cand.id,
                            vr.reasons,
                        )

                for new_obs in backend_res.evidence_produced:
                    evidence_map.add_observation(new_obs)

                # F-034: Never clear dirty regions on segmentation/partial/no-candidate; only clear validated regions!
                if chosen_backend != "semantic_segmentation" and backend_res.candidates:
                    validated_rids = {
                        rid
                        for c in backend_res.candidates
                        if c.validation_status == "VALIDATED"
                        for rid in c.region_ids
                    }
                    if validated_rids:
                        evidence_map.clear_dirty(validated_rids)
            else:
                logger.warning(
                    "Backend %s status=%s: %s",
                    chosen_backend,
                    backend_res.status,
                    backend_res.warnings,
                )

            loss_after = self.decision_engine.ranker._compute_system_loss(
                evidence_map, candidates
            )
            exec_receipt.loss_after = loss_after
            execution_receipts.append(exec_receipt)
            self.decision_engine.ranker.record_execution(
                exec_action,
                loss_after,
                success=(backend_res.status == "SUCCESS"),
            )
            self.telemetry.record_step(
                project_id=project_id,
                state_features=self.decision_engine.ranker._extract_aggregate_features(
                    evidence_map, target_reg_ids, candidates
                ),
                available_actions=list(available_backends),
                chosen_action=exec_action,
                status=backend_res.status,
                runtime_s=backend_res.elapsed_seconds,
                loss_before=loss_before,
                loss_after=loss_after,
                candidates=candidates,
                input_hashes=[o.asset_hash for o in req.observations],
                validation_report_id=validation_receipts[-1].receipt_id
                if validation_receipts
                else None,
            )
            checkpoint_step(step, selected_action)

        elapsed = time.perf_counter() - start_time

        # Revalidate every surviving hypothesis against the same final evidence.
        # Keep the selected candidate's residual distributions, rather than
        # presenting the region metrics of whichever candidate ran last.
        active_cand = None
        selected_distributions: dict[str, np.ndarray] = {}
        selected_region_metrics: dict[str, tuple[int, float, float]] = {}
        for cand in candidates:
            receipt = validate_candidate(
                cand, evidence_map, dimension_constraints=dimension_constraints
            )
            validation_receipts.append(receipt)
            if cand.validation_status == "REJECTED":
                continue
            if active_cand is None or _candidate_rank_key(cand) > _candidate_rank_key(active_cand):
                active_cand = cand
                selected_distributions = dict(evidence_map.residual_distributions)
                selected_region_metrics = {
                    region.id: (
                        region.residuals_count, region.residuals_sum_squares,
                        region.residuals_rms_mm,
                    )
                    for region in evidence_map.regions.values()
                }
        evidence_map.residual_distributions = selected_distributions
        for region in evidence_map.regions.values():
            count, squares, rms = selected_region_metrics.get(
                region.id, (0, 0.0, math.nan)
            )
            region.residuals_count = count
            region.residuals_sum_squares = squares
            region.residuals_rms_mm = rms

        if clarification_request is not None:
            final_status = "WAITING_FOR_INPUT"
        elif diagnostics.get("unsupported_action"):
            final_status = "REVIEW_REQUIRED"
        elif (
            active_cand is not None
            and active_cand.validation_status == "VALIDATED"
            and active_cand.export_approved
            and not evidence_map.dirty_regions
            and not evidence_map.conflicts
        ):
            final_status = "COMPLETED"
        elif (
            active_cand is None
            and any(r.status == "FAILED" for r in execution_receipts)
            and not candidates
        ):
            final_status = "REVIEW_REQUIRED"
        else:
            final_status = "REVIEW_REQUIRED"

        res_agg = _compute_weighted_residuals(
            list(evidence_map.regions.values()), evidence_map.residual_distributions
        )
        evidence_map.residual_distributions.clear()
        quality_metrics = {
            "candidate_count": len(candidates),
            "valid_candidate_count": sum(c.validation_status == "VALIDATED" for c in candidates),
            "review_candidate_count": sum(c.validation_status == "REVIEW_REQUIRED" for c in candidates),
            "unvalidated_candidate_count": sum(c.validation_status == "UNVALIDATED" for c in candidates),
            "rejected_candidate_count": sum(c.validation_status == "REJECTED" for c in candidates),
            "is_solid": active_cand.is_solid if active_cand else False,
            "validation_status": active_cand.validation_status
            if active_cand
            else "NONE",
            "export_approved": active_cand.export_approved if active_cand else False,
            "confidence": active_cand.confidence if active_cand else 0.0,
            **res_agg,
            "free_space_conflicts": len(evidence_map.conflicts),
        }

        return AdaptivePipelineResult(
            status=final_status,
            candidates=candidates,
            active_candidate=active_cand,
            clarification_request=clarification_request,
            evidence_map=evidence_map,
            regions=list(evidence_map.regions.values()),
            action_trace=action_trace,
            execution_receipts=execution_receipts,
            validation_receipts=validation_receipts,
            step_count=step,
            total_elapsed_seconds=elapsed,
            quality_metrics=quality_metrics,
            diagnostics=diagnostics,
        )
