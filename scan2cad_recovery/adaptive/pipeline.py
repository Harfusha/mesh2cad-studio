"""Master adaptive hybrid reconstruction pipeline conforming to §3, §4, §5, §10."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import numpy as np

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
)
from .contracts import (
    Action,
    ActionKind,
    Candidate,
    CandidateRepresentation,
    ClarificationRequest,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    Region,
    TargetProfile,
)
from .decision.decision_engine import DecisionEngine, DecisionResponse
from .decision.learning import ReconstructionTelemetryLogger
from .evidence_map import EvidenceMap
from .quest_fusion import QuestAdaptiveFusionEngine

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
    step_count: int = 0
    total_elapsed_seconds: float = 0.0
    quality_metrics: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)


class AdaptiveReconstructionPipeline:
    """Self-adapting, multi-algorithmic reconstruction orchestrator."""

    def __init__(
        self,
        registry: BackendRegistry | None = None,
        telemetry_dir: Path | str | None = None,
    ) -> None:
        if registry is None:
            self.registry = BackendRegistry()
            # Register all 10 standard backends
            self.registry.register(PhotogrammetryBackend())
            self.registry.register(PoissonSurfaceBackend())
            self.registry.register(LocalPatchSurfaceBackend())
            self.registry.register(NeuralKernelSurfaceBackend())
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

    def run(
        self,
        scan_points: np.ndarray,
        reference_photos: list[dict[str, Any]] | None = None,
        scale_verified: bool = True,
        profile: TargetProfile = TargetProfile.BALANCED,
        max_steps: int = 6,
        project_id: str = "proj_adaptive",
    ) -> AdaptivePipelineResult:
        """Execute the closed-loop adaptive reconstruction pipeline."""
        start_time = time.perf_counter()
        action_trace: list[str] = []

        pts = np.asarray(scan_points, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 10:
            return AdaptivePipelineResult(
                status="FAILED",
                diagnostics={"error": "INSUFFICIENT_SCAN_POINTS"},
            )

        # 1. Initialize Evidence Map and ingest initial raw scan (A-01, A-02)
        evidence_map = EvidenceMap(voxel_size_mm=2.0)
        raw_obs = Observation(
            id="raw_scan_0",
            asset_hash=f"scan_hash_{len(pts)}",
            source_kind="FERRET_SCAN",
            samples=pts,
            evidence_kind=EvidenceKind.RAW_MEASURED,
            metadata={"point_count": len(pts)},
        )
        evidence_map.add_observation(raw_obs)
        evidence_map.partition_regions()
        action_trace.append("INIT_EVIDENCE_MAP")

        # Ingest reference photos if provided
        if reference_photos:
            for idx, photo_data in enumerate(reference_photos):
                photo_obs = Observation(
                    id=f"photo_{idx}",
                    asset_hash=photo_data.get("hash", f"photo_hash_{idx}"),
                    source_kind="REFERENCE_PHOTO",
                    metadata=photo_data,
                    evidence_kind=EvidenceKind.IMAGE_CONSTRAINED,
                )
                evidence_map.add_observation(photo_obs)
            action_trace.append(f"INGEST_{len(reference_photos)}_PHOTOS")

        candidates: list[Candidate] = []
        step = 0
        clarification_request: ClarificationRequest | None = None

        # 2. Closed-loop decision & execution cycle (A-05, A-23)
        while step < max_steps:
            step += 1
            decision: DecisionResponse = self.decision_engine.decide_next_step(
                evidence_map=evidence_map,
                candidates=candidates,
                scale_verified=scale_verified,
                profile=profile,
            )
            selected_action = decision.selected_option
            action_trace.append(f"STEP_{step}:{selected_action}")
            logger.info("Adaptive Step %d Decision: %s (layer %d)", step, selected_action, decision.layer_used)

            # Check termination actions
            if selected_action in ("STOP", "EXPORT_REVIEW"):
                break

            if selected_action == "REQUEST_CALIBRATION":
                clarification_request = ClarificationRequest(
                    request_id=f"req_calib_{step}",
                    region_ids=[r.id for r in evidence_map.regions.values()],
                    hypothesis_ids=[],
                    expected_revision=step,
                    accepted_input_kind="MARKER",
                    why="Měřítko skenu není metrologicky potvrzeno.",
                    expected_gain=10.0,
                    can_skip=False,
                )
                break

            if selected_action in (ActionKind.REQUEST_PHOTO.value, ActionKind.REQUEST_QUEST_VIEW.value):
                # Formulate targeted clarification request (A-06)
                nbv = self.quest_engine.compute_next_best_view(evidence_map)
                input_kind = "QUEST_VIEW" if selected_action == ActionKind.REQUEST_QUEST_VIEW.value else "PHOTO"
                clarification_request = ClarificationRequest(
                    request_id=f"req_input_{step}",
                    region_ids=nbv.target_region_ids,
                    hypothesis_ids=[c.id for c in candidates],
                    expected_revision=step,
                    accepted_input_kind=input_kind,
                    why=nbv.hud_guidance_text,
                    expected_gain=nbv.expected_gain,
                    capture_pose_hint={
                        "azimuth_deg": nbv.azimuth_deg,
                        "elevation_deg": nbv.elevation_deg,
                        "position": nbv.recommended_position.tolist(),
                        "look_at": nbv.look_at.tolist(),
                    },
                    can_skip=True,
                )
                break

            # Execute matching backend based on action
            target_regions = list(evidence_map.regions.values())
            target_backend = self._map_action_to_backend(selected_action, target_regions)

            req = ReconstructionRequest(
                request_id=f"req_{step}",
                observations=list(evidence_map.observations.values()),
                target_regions=target_regions,
                profile=profile,
            )

            backend_res = self.registry.execute_backend(target_backend, req)
            if backend_res.status == "SUCCESS":
                for cand in backend_res.candidates:
                    candidates.append(cand)
                    evidence_map.register_candidate(cand)
                for new_obs in backend_res.evidence_produced:
                    evidence_map.add_observation(new_obs)
                evidence_map.clear_dirty()
            else:
                logger.warning("Backend %s failed: %s", target_backend, backend_res.warnings)

        elapsed = time.perf_counter() - start_time

        # Select best active candidate by confidence and validity
        active_cand = None
        if candidates:
            # Sort by solid first, then confidence
            sorted_candidates = sorted(candidates, key=lambda c: (1 if c.is_solid else 0, c.confidence), reverse=True)
            active_cand = sorted_candidates[0]

        final_status = "COMPLETED"
        if clarification_request is not None:
            final_status = "WAITING_FOR_INPUT"
        elif not active_cand or not active_cand.is_solid:
            final_status = "REVIEW_REQUIRED"

        return AdaptivePipelineResult(
            status=final_status,
            candidates=candidates,
            active_candidate=active_cand,
            clarification_request=clarification_request,
            evidence_map=evidence_map,
            regions=list(evidence_map.regions.values()),
            action_trace=action_trace,
            step_count=step,
            total_elapsed_seconds=elapsed,
            quality_metrics={
                "candidate_count": len(candidates),
                "is_solid": active_cand.is_solid if active_cand else False,
                "confidence": active_cand.confidence if active_cand else 0.0,
                "residuals_rms_mm": min((r.residuals_rms_mm for r in evidence_map.regions.values()), default=0.0),
            },
            diagnostics={
                "backends_probed": len(self.registry.list_capabilities()),
                "profile": profile.value,
            },
        )

    def _map_action_to_backend(self, action_name: str, regions: list[Region]) -> str:
        """Determine the most appropriate backend for the chosen action."""
        if action_name == ActionKind.GENERATE_HYPOTHESES.value:
            return "point_cloud_completion"
        if action_name == ActionKind.VALIDATE.value:
            return "semantic_segmentation"
        if action_name == "hybrid_cad_mesh_bridge":
            return "hybrid_cad_mesh_bridge"

        # Check dominant feature in regions
        all_flags = set().union(*(r.flags for r in regions)) if regions else set()
        if "FLAT" in all_flags and "HIGH_CURVATURE" in all_flags:
            return "hybrid_cad_mesh_bridge"
        if "FLAT" in all_flags:
            return "multi_hypothesis_cad"
        return "poisson_surface"
