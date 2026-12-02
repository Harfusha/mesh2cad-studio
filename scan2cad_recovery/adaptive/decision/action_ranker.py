"""Next Best Action (NBA) ranking and feasible action scheduling (F-002, F-005, F-025, F-029, F-030)."""

from __future__ import annotations

import logging
import math
import json
from dataclasses import dataclass
from typing import Any

from ..contracts import (
    Action,
    ActionKind,
    Candidate,
    EvidenceKind,
    Region,
    TargetProfile,
)
from ..evidence_map import EvidenceMap
from .tabular_predictor import TabularLossPredictor

logger = logging.getLogger(__name__)


@dataclass
class RankedAction:
    """Evaluated feasible action with expected gain and utility score."""

    action: Action
    score: float
    expected_loss_reduction: float
    expected_user_seconds: float
    expected_compute_seconds: float
    failure_risk: float
    reason: str


class ActionRanker:
    """Calculates Next Best Action using capability-filtered actions and hard validation gates."""

    def __init__(
        self,
        lambda_user: float = 0.05,
        lambda_compute: float = 0.005,
        lambda_risk: float = 0.3,
        loss_predictor: TabularLossPredictor | None = None,
    ) -> None:
        self.lambda_user = lambda_user
        self.lambda_compute = lambda_compute
        self.lambda_risk = lambda_risk
        self.loss_predictor = (
            loss_predictor if loss_predictor is not None else TabularLossPredictor()
        )

        self.executed_action_hashes: set[str] = set()
        self.action_failure_counts: dict[str, int] = {}
        self.consecutive_stagnant_iterations: int = 0
        self.last_loss: float = float("inf")
        self.evidence_revision: int | None = None

    def reset_execution_history(self) -> None:
        self.executed_action_hashes.clear()
        self.action_failure_counts.clear()
        self.consecutive_stagnant_iterations = 0
        self.last_loss = float("inf")
        self.evidence_revision = None

    def prepare_evidence(self, revision: int) -> None:
        """A changed observation set permits re-evaluation and resets plateau detection."""
        if self.evidence_revision is not None and revision != self.evidence_revision:
            self.consecutive_stagnant_iterations = 0
            self.last_loss = float("inf")
        self.evidence_revision = revision

    @staticmethod
    def _action_signature(act: Action, evidence_revision: int | None = None) -> str:
        return json.dumps(
            [evidence_revision, act.backend_id, act.operation.value, sorted(act.target_regions)],
            separators=(",", ":"),
        )

    def rank_actions(
        self,
        evidence_map: EvidenceMap,
        candidates: list[Candidate],
        profile: TargetProfile = TargetProfile.BALANCED,
        available_backends: set[str] | None = None,
    ) -> list[RankedAction]:
        """Generate, capability-filter, and rank all feasible next actions."""
        self.prepare_evidence(evidence_map.revision)
        proposed_actions = self._generate_candidate_actions(
            evidence_map, candidates, profile, available_backends=available_backends
        )
        ranked: list[RankedAction] = []
        current_loss = self._compute_system_loss(evidence_map, candidates)

        # Adjust compute weighting dynamically by profile (F-029)
        profile_compute_mult = (
            2.0
            if profile == TargetProfile.QUICK
            else (0.5 if profile == TargetProfile.MAX_QUALITY else 1.0)
        )
        compute_w = self.lambda_compute * profile_compute_mult

        for act in proposed_actions:
            act_sig = self._action_signature(act, self.evidence_revision)
            if (
                act_sig in self.executed_action_hashes
                and act.operation != ActionKind.STOP
            ):
                continue

            user_sec = self._estimate_user_seconds(act)
            comp_sec = self._estimate_compute_seconds(act, profile)
            risk = self._estimate_failure_risk(act)

            # Cap expected reduction by actual current remaining loss (F-029)
            gain = min(act.expected_gain, max(0.1, current_loss))
            if self.loss_predictor is not None:
                feat = self._extract_aggregate_features(
                    evidence_map, act.target_regions, candidates
                )
                pred_gain = self.loss_predictor.predict(feat, act.operation.value)
                gain = min(max(0.1, current_loss), 0.6 * gain + 0.4 * pred_gain)

            score = (
                gain
                - (self.lambda_user * user_sec)
                - (compute_w * comp_sec)
                - (self.lambda_risk * risk)
            )
            reason = (
                f"Backend={act.backend_id}, Loss={current_loss:.2f}, Gain={gain:.3f}, "
                f"User={user_sec:.1f}s, Comp={comp_sec:.1f}s, Risk={risk:.2f}"
            )
            ranked.append(
                RankedAction(
                    action=act,
                    score=score,
                    expected_loss_reduction=gain,
                    expected_user_seconds=user_sec,
                    expected_compute_seconds=comp_sec,
                    failure_risk=risk,
                    reason=reason,
                )
            )

        ranked.sort(key=lambda r: r.score, reverse=True)
        return ranked

    def record_execution(
        self, action: Action, loss_after: float, *, success: bool = True
    ) -> None:
        """Record action attempt, failure count, and signed loss progress (F-026)."""
        act_sig = self._action_signature(action, self.evidence_revision)
        self.executed_action_hashes.add(act_sig)
        if not success:
            self.action_failure_counts[act_sig] = (
                self.action_failure_counts.get(act_sig, 0) + 1
            )
            self.consecutive_stagnant_iterations += 1
            return

        if math.isinf(self.last_loss):
            self.last_loss = loss_after
            return

        delta = self.last_loss - loss_after
        if delta < 0.01:
            self.consecutive_stagnant_iterations += 1
        else:
            self.consecutive_stagnant_iterations = 0
        self.last_loss = loss_after

    def is_plateau_reached(self, max_stagnant: int = 2) -> bool:
        return self.consecutive_stagnant_iterations >= max_stagnant

    def _generate_candidate_actions(
        self,
        evidence_map: EvidenceMap,
        candidates: list[Candidate],
        profile: TargetProfile,
        available_backends: set[str] | None = None,
    ) -> list[Action]:
        """Propose feasible actions across ALL registered available backends (F-002, F-005, F-025, F-030)."""

        def _is_avail(backend_id: str) -> bool:
            return available_backends is None or backend_id in available_backends

        actions: list[Action] = []
        regions = list(evidence_map.regions.values())
        all_region_ids = [r.id for r in regions]
        observations = list(evidence_map.observations.values())
        has_photos = (
            sum(
                1
                for o in observations
                if o.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
                and (
                    o.metadata.get("image_bgr") is not None
                    or o.metadata.get("image_bytes") is not None
                )
            )
            >= 2
        )
        has_calibrated_photos = any(
            o.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
            and (o.metadata.get("camera_pose") or o.metadata.get("r_mat")) is not None
            and o.metadata.get("k_matrix") is not None
            for o in observations
        )

        # F-030: Check if genuinely DIFFERENT geometric hypotheses compete (dedup by geometry_hash!)
        unique_geom: dict[str, Candidate] = {}
        for c in candidates:
            key = c.geometry_hash or c.artifact_hash or c.id
            if key not in unique_geom:
                unique_geom[key] = c
        distinct_cands = list(unique_geom.values())
        if len(distinct_cands) >= 2:
            c0, c1 = distinct_cands[0], distinct_cands[1]
            # Disambiguate when two geometrically distinct hypotheses have similar quality or conflicting fit
            fit0 = c0.metrics.get("source_fit_rms_mm")
            fit1 = c1.metrics.get("source_fit_rms_mm")
            disagreed = (c0.geometry_hash != c1.geometry_hash) or (
                fit0 is not None
                and fit1 is not None
                and abs(float(fit0) - float(fit1)) < 0.5
            )
            if disagreed and abs(c0.confidence - c1.confidence) < 0.15:
                actions.append(
                    Action(
                        id="act_disambiguate_photo",
                        backend_id="question_engine",
                        operation=ActionKind.REQUEST_PHOTO,
                        target_regions=c0.region_ids or all_region_ids,
                        expected_gain=3.8,
                    )
                )
                actions.append(
                    Action(
                        id="act_disambiguate_quest",
                        backend_id="quest_fusion",
                        operation=ActionKind.REQUEST_QUEST_VIEW,
                        target_regions=c0.region_ids or all_region_ids,
                        expected_gain=3.5,
                    )
                )

        # F-005: Hard gate on EXPORT_REVIEW — require VALIDATED report, zero dirty regions, zero unresolved conflicts!
        validated_solids = [
            c
            for c in candidates
            if c.validation_report_id is not None
            and c.validation_status == "VALIDATED"
            and c.export_approved
        ]
        if (
            validated_solids
            and not evidence_map.dirty_regions
            and not evidence_map.conflicts
        ):
            actions.append(
                Action(
                    id="act_export_review",
                    backend_id="system_validator",
                    operation=ActionKind.EXPORT_REVIEW,
                    target_regions=all_region_ids,
                    expected_gain=12.0,
                )
            )

        # Propose multi-view photogrammetry when calibrated real photo pairs exist (F-002)
        if has_photos and has_calibrated_photos and _is_avail("photogrammetry_mvs"):
            actions.append(
                Action(
                    id="act_photogrammetry_mvs",
                    backend_id="photogrammetry_mvs",
                    operation=ActionKind.RUN_BACKEND,
                    target_regions=all_region_ids,
                    expected_gain=3.6,
                )
            )

        # Initial noise cleaning & feature segmentation when no candidates yet
        if not candidates and _is_avail("pareto_cleaning"):
            actions.append(
                Action(
                    id="act_pareto_cleaning",
                    backend_id="pareto_cleaning",
                    operation=ActionKind.RUN_BACKEND,
                    target_regions=all_region_ids,
                    expected_gain=2.1,
                )
            )

        # Per-region geometry & acquisition actions (F-002, F-032)
        for reg in regions:
            if reg.observability < 0.5:
                if _is_avail("point_cloud_completion"):
                    actions.append(
                        Action(
                            id=f"act_completion_{reg.id}",
                            backend_id="point_cloud_completion",
                            operation=ActionKind.GENERATE_HYPOTHESES,
                            target_regions=[reg.id],
                            expected_gain=reg.criticality
                            * (1.0 - reg.observability)
                            * 3.0,
                        )
                    )
                actions.append(
                    Action(
                        id=f"act_req_photo_{reg.id}",
                        backend_id="question_engine",
                        operation=ActionKind.REQUEST_PHOTO,
                        target_regions=[reg.id],
                        expected_gain=reg.criticality * (1.0 - reg.observability) * 5.0,
                    )
                )
                actions.append(
                    Action(
                        id=f"act_req_quest_{reg.id}",
                        backend_id="quest_fusion",
                        operation=ActionKind.REQUEST_QUEST_VIEW,
                        target_regions=[reg.id],
                        expected_gain=reg.criticality * (1.0 - reg.observability) * 4.5,
                    )
                )

            if "FLAT" in reg.flags:
                if _is_avail("multi_hypothesis_cad"):
                    actions.append(
                        Action(
                            id=f"act_cad_{reg.id}",
                            backend_id="multi_hypothesis_cad",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.6,
                        )
                    )
                if _is_avail("local_patch_mls"):
                    actions.append(
                        Action(
                            id=f"act_patch_{reg.id}",
                            backend_id="local_patch_mls",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.1,
                        )
                    )
                if _is_avail("dual_contouring"):
                    actions.append(
                        Action(
                            id=f"act_dc_{reg.id}",
                            backend_id="dual_contouring",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.4,
                        )
                    )
            else:
                if _is_avail("poisson_surface"):
                    actions.append(
                        Action(
                            id=f"act_poisson_{reg.id}",
                            backend_id="poisson_surface",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.4,
                        )
                    )
                if _is_avail("neural_kernel_surface"):
                    actions.append(
                        Action(
                            id=f"act_nksr_{reg.id}",
                            backend_id="neural_kernel_surface",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.7,
                        )
                    )
                elif _is_avail("rbf_density_baseline"):
                    actions.append(
                        Action(
                            id=f"act_rbf_{reg.id}",
                            backend_id="rbf_density_baseline",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.0,
                        )
                    )
                if _is_avail("dual_contouring"):
                    actions.append(
                        Action(
                            id=f"act_dc_{reg.id}",
                            backend_id="dual_contouring",
                            operation=ActionKind.RUN_BACKEND,
                            target_regions=[reg.id],
                            expected_gain=2.3,
                        )
                    )

        # Hybrid CAD + organic bridge across mixed regions
        all_flags = set().union(*(r.flags for r in regions)) if regions else set()
        if (
            "FLAT" in all_flags
            and "HIGH_CURVATURE" in all_flags
            and _is_avail("hybrid_cad_mesh_bridge")
        ):
            actions.append(
                Action(
                    id="act_hybrid_bridge",
                    backend_id="hybrid_cad_mesh_bridge",
                    operation=ActionKind.RUN_BACKEND,
                    target_regions=all_region_ids,
                    expected_gain=3.4,
                )
            )

        # Inverse rendering refinement ONLY when calibrated photo + CAD candidate exist
        if (
            candidates
            and has_calibrated_photos
            and _is_avail("inverse_rendering_optimizer")
        ):
            actions.append(
                Action(
                    id="act_inverse_render",
                    backend_id="inverse_rendering_optimizer",
                    operation=ActionKind.RUN_BACKEND,
                    target_regions=all_region_ids,
                    expected_gain=2.9,
                )
            )

        # Real geometric VALIDATE action whenever unvalidated candidates exist (F-003!)
        if candidates and any(
            c.validation_report_id is None or c.validation_status == "UNVALIDATED"
            for c in candidates
        ):
            actions.append(
                Action(
                    id="act_validate_all",
                    backend_id="system_validator",
                    operation=ActionKind.VALIDATE,
                    target_regions=all_region_ids,
                    expected_gain=4.0,
                )
            )

        # Explicit segmentation action distinct from VALIDATE (F-003)
        if not candidates and _is_avail("semantic_segmentation"):
            actions.append(
                Action(
                    id="act_segment_features",
                    backend_id="semantic_segmentation",
                    operation=ActionKind.SEGMENT_FEATURES,
                    target_regions=all_region_ids,
                    expected_gain=1.2,
                )
            )

        # Registration retry across multiple raw observations (F-031)
        measured_obs = [
            o
            for o in observations
            if o.evidence_kind
            in (EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED)
            and len(o.samples) >= 10
        ]
        if len(measured_obs) >= 2:
            actions.append(
                Action(
                    id="act_retry_register",
                    backend_id="icp_registrar",
                    operation=ActionKind.RETRY_REGISTER,
                    target_regions=all_region_ids,
                    expected_gain=2.8,
                )
            )

        # Parameter-tuned local refinement with rollback guard (F-031, F-070)
        high_res_rids = [
            r.id
            for r in regions
            if math.isfinite(r.residuals_rms_mm) and r.residuals_rms_mm > 0.25
        ]
        if candidates and high_res_rids and _is_avail("dual_contouring"):
            actions.append(
                Action(
                    id="act_refine_local",
                    backend_id="dual_contouring",
                    operation=ActionKind.REFINE_LOCAL,
                    target_regions=high_res_rids,
                    expected_gain=2.2,
                )
            )

        # Complete clarification action space for severe blind / physical ambiguity (F-031)
        weak_rids = [r.id for r in regions if r.observability < 0.45]
        if weak_rids:
            for op_kind, suffix, gain_mult in [
                (ActionKind.REQUEST_PHOTO_PAIR, "photo_pair", 1.8),
                (ActionKind.REQUEST_FERRET_PATCH, "ferret_patch", 1.7),
                (ActionKind.REQUEST_FLIP, "flip", 1.6),
                (ActionKind.REQUEST_DIMENSION, "dimension", 1.4),
                (ActionKind.REQUEST_DISASSEMBLY, "disassembly", 0.9),
            ]:
                actions.append(
                    Action(
                        id=f"act_{suffix}",
                        backend_id="question_engine",
                        operation=op_kind,
                        target_regions=weak_rids,
                        expected_gain=gain_mult,
                    )
                )

        actions.append(
            Action(
                id="act_stop",
                backend_id="system",
                operation=ActionKind.STOP,
                expected_gain=0.1,
            )
        )
        return actions

    def _extract_aggregate_features(
        self,
        evidence_map: EvidenceMap,
        target_region_ids: list[str],
        candidates: list[Candidate],
    ) -> dict[str, Any]:
        regs = [
            evidence_map.regions[rid]
            for rid in target_region_ids
            if rid in evidence_map.regions
        ]
        if not regs:
            regs = list(evidence_map.regions.values())
        if not regs:
            return {
                "observability": 0.5,
                "criticality": 0.5,
                "candidate_count": len(candidates),
                "is_solid_present": any(c.is_solid for c in candidates),
            }

        obs_mean = float(sum(r.observability for r in regs) / len(regs))
        crit_mean = float(sum(r.criticality for r in regs) / len(regs))
        rms_mean = float(sum(r.residuals_rms_mm for r in regs) / len(regs))
        dens_mean = float(sum(r.point_density for r in regs) / len(regs))
        all_flags = set().union(*(r.flags for r in regs))

        return {
            "observability": obs_mean,
            "criticality": crit_mean,
            "residuals_rms_mm": rms_mean,
            "point_density": dens_mean,
            "curvature": 0.25 if "HIGH_CURVATURE" in all_flags else 0.05,
            "has_flat": 1.0 if "FLAT" in all_flags else 0.0,
            "has_high_curvature": 1.0 if "HIGH_CURVATURE" in all_flags else 0.0,
            "flags": list(all_flags),
            "candidate_count": len(candidates),
            "is_solid_present": any(c.is_solid for c in candidates),
        }

    def _compute_system_loss(
        self, evidence_map: EvidenceMap, candidates: list[Candidate]
    ) -> float:
        loss = 0.0
        for reg in evidence_map.regions.values():
            loss += reg.criticality * (
                reg.uncertainty * 2.0 + (1.0 - reg.observability) * 3.0
            )
        if not candidates:
            loss += 10.0
        else:
            best_conf = max(c.confidence for c in candidates)
            loss += (1.0 - best_conf) * 5.0
            if not any(c.validation_status == "VALIDATED" for c in candidates):
                loss += 2.0
        return loss

    def _estimate_user_seconds(self, action: Action) -> float:
        user_costs = {
            ActionKind.REQUEST_PHOTO: 30.0,
            ActionKind.REQUEST_PHOTO_PAIR: 45.0,
            ActionKind.REQUEST_QUEST_VIEW: 25.0,
            ActionKind.REQUEST_FERRET_PATCH: 40.0,
            ActionKind.REQUEST_DIMENSION: 45.0,
            ActionKind.REQUEST_FLIP: 35.0,
            ActionKind.REQUEST_INTENT: 20.0,
            ActionKind.REQUEST_DISASSEMBLY: 60.0,
            ActionKind.REQUEST_CALIBRATION: 40.0,
            ActionKind.REQUEST_MARKER: 40.0,
        }
        return user_costs.get(action.operation, 0.0)

    def _estimate_compute_seconds(
        self, action: Action, profile: TargetProfile
    ) -> float:
        if action.operation in (
            ActionKind.REQUEST_PHOTO,
            ActionKind.REQUEST_PHOTO_PAIR,
            ActionKind.REQUEST_QUEST_VIEW,
            ActionKind.REQUEST_FERRET_PATCH,
            ActionKind.REQUEST_DIMENSION,
            ActionKind.REQUEST_FLIP,
            ActionKind.REQUEST_INTENT,
            ActionKind.REQUEST_DISASSEMBLY,
            ActionKind.REQUEST_CALIBRATION,
            ActionKind.REQUEST_MARKER,
            ActionKind.STOP,
        ):
            return 0.05
        if action.operation in (ActionKind.RETRY_REGISTER, ActionKind.REFINE_LOCAL):
            return 0.6
        if action.backend_id in ("neural_kernel_surface", "photogrammetry_mvs"):
            return 1.2
        if action.backend_id in ("poisson_surface", "hybrid_cad_mesh_bridge"):
            return 0.8
        if action.backend_id in ("multi_hypothesis_cad", "dual_contouring"):
            return 0.5
        return 0.3

    def _estimate_failure_risk(self, action: Action) -> float:
        if action.operation == ActionKind.REQUEST_PHOTO:
            return 0.2
        if action.backend_id == "point_cloud_completion":
            return 0.35
        if action.backend_id == "multi_hypothesis_cad":
            return 0.15
        return 0.1
