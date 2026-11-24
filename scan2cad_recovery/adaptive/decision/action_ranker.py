"""Next Best Action (NBA) ranking and scheduling engine conforming to §3 A-05."""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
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
    """An evaluated action with expected loss gain and computed composite score."""
    action: Action
    score: float
    expected_loss_reduction: float
    expected_user_seconds: float
    expected_compute_seconds: float
    failure_risk: float
    reason: str


class ActionRanker:
    """Calculates Next Best Action based on expected information gain vs cost (§3 A-05)."""

    def __init__(
        self,
        lambda_user: float = 0.05,
        lambda_compute: float = 0.005,
        lambda_risk: float = 0.3,
        lambda_cloud: float = 1.0,
        loss_predictor: TabularLossPredictor | None = None,
    ) -> None:
        self.lambda_user = lambda_user
        self.lambda_compute = lambda_compute
        self.lambda_risk = lambda_risk
        self.lambda_cloud = lambda_cloud
        self.loss_predictor = loss_predictor if loss_predictor is not None else TabularLossPredictor()
        
        # History of executed actions to prevent cycles and repeated failures
        self.executed_action_hashes: set[str] = set()
        self.consecutive_stagnant_iterations: int = 0
        self.last_loss: float = float("inf")

    def rank_actions(
        self,
        evidence_map: EvidenceMap,
        candidates: list[Candidate],
        profile: TargetProfile = TargetProfile.BALANCED,
    ) -> list[RankedAction]:
        """Generate and rank all feasible next actions given the current evidence state."""
        proposed_actions = self._generate_candidate_actions(evidence_map, candidates, profile)
        ranked: list[RankedAction] = []

        current_loss = self._compute_system_loss(evidence_map, candidates)

        for act in proposed_actions:
            # Prevent cycle: do not re-run exact same action if it was already executed
            act_sig = f"{act.backend_id}_{act.operation.value}_{sorted(act.target_regions)}"
            if act_sig in self.executed_action_hashes and act.operation != ActionKind.STOP:
                continue

            # Estimate metrics for action
            user_sec = self._estimate_user_seconds(act)
            comp_sec = self._estimate_compute_seconds(act, profile)
            risk = self._estimate_failure_risk(act)
            gain = act.expected_gain

            # Refine gain using trainable tabular loss predictor if regions are present
            if self.loss_predictor is not None:
                feat = self._extract_aggregate_features(evidence_map, act.target_regions, candidates)
                pred_gain = self.loss_predictor.predict(feat, act.operation.value)
                gain = 0.6 * act.expected_gain + 0.4 * pred_gain

            # Composite utility function score(a) = E[loss_before - loss_after] - sum(lambdas * costs)
            score = (
                gain
                - (self.lambda_user * user_sec)
                - (self.lambda_compute * comp_sec)
                - (self.lambda_risk * risk)
            )

            reason = f"Gain: {gain:.3f}, User: {user_sec}s, Compute: {comp_sec}s, Risk: {risk:.2f}"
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

        # Sort descending by score
        ranked.sort(key=lambda r: r.score, reverse=True)
        return ranked

    def record_execution(self, action: Action, loss_after: float) -> None:
        """Track action history and detect convergence / plateau."""
        act_sig = f"{action.backend_id}_{action.operation.value}_{sorted(action.target_regions)}"
        self.executed_action_hashes.add(act_sig)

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
        """Check if optimization has hit a plateau with no significant improvement."""
        return self.consecutive_stagnant_iterations >= max_stagnant

    def _generate_candidate_actions(
        self,
        evidence_map: EvidenceMap,
        candidates: list[Candidate],
        profile: TargetProfile,
    ) -> list[Action]:
        """Propose candidate actions matching unobserved or problematic regions."""
        actions: list[Action] = []
        regions = list(evidence_map.regions.values())

        # Check if competing candidates with different hypotheses exist (T07)
        if len(candidates) >= 2:
            conf_diff = abs(candidates[0].confidence - candidates[1].confidence)
            if conf_diff < 0.15:
                # Propose disambiguating sensor observations
                actions.append(
                    Action(
                        id="act_disambiguate_photo",
                        backend_id="question_engine",
                        operation=ActionKind.REQUEST_PHOTO,
                        expected_gain=3.8,
                    )
                )
                actions.append(
                    Action(
                        id="act_disambiguate_quest",
                        backend_id="quest_fusion",
                        operation=ActionKind.REQUEST_QUEST_VIEW,
                        expected_gain=3.5,
                    )
                )

        # Check if any candidate has achieved acceptable quality
        solid_candidates = [c for c in candidates if c.is_solid and c.confidence > 0.85]
        if solid_candidates and not evidence_map.dirty_regions:
            actions.append(
                Action(
                    id="act_export_review",
                    backend_id="system_validator",
                    operation=ActionKind.EXPORT_REVIEW,
                    expected_gain=10.0,
                )
            )

        # 1. Inspect unobserved or noisy regions
        for reg in regions:
            # Low observability -> needs more data or completion
            if reg.observability < 0.5:
                # Local compute completion
                actions.append(
                    Action(
                        id=f"act_completion_{reg.id}",
                        backend_id="point_cloud_completion",
                        operation=ActionKind.GENERATE_HYPOTHESES,
                        target_regions=[reg.id],
                        expected_gain=reg.criticality * (1.0 - reg.observability) * 3.0,
                    )
                )
                # Request photo from user
                actions.append(
                    Action(
                        id=f"act_req_photo_{reg.id}",
                        backend_id="question_engine",
                        operation=ActionKind.REQUEST_PHOTO,
                        target_regions=[reg.id],
                        expected_gain=reg.criticality * (1.0 - reg.observability) * 5.0,
                    )
                )
                # Request Quest observation
                actions.append(
                    Action(
                        id=f"act_req_quest_{reg.id}",
                        backend_id="quest_fusion",
                        operation=ActionKind.REQUEST_QUEST_VIEW,
                        target_regions=[reg.id],
                        expected_gain=reg.criticality * (1.0 - reg.observability) * 4.5,
                    )
                )

            # High curvature / flat -> CAD vs organic surface
            if "FLAT" in reg.flags:
                actions.append(
                    Action(
                        id=f"act_cad_{reg.id}",
                        backend_id="multi_hypothesis_cad",
                        operation=ActionKind.RUN_BACKEND,
                        target_regions=[reg.id],
                        expected_gain=2.5,
                    )
                )
            else:
                actions.append(
                    Action(
                        id=f"act_poisson_{reg.id}",
                        backend_id="poisson_surface",
                        operation=ActionKind.RUN_BACKEND,
                        target_regions=[reg.id],
                        expected_gain=2.0,
                    )
                )
                actions.append(
                    Action(
                        id=f"act_nksr_{reg.id}",
                        backend_id="neural_kernel_surface",
                        operation=ActionKind.RUN_BACKEND,
                        target_regions=[reg.id],
                        expected_gain=2.2,
                    )
                )

        # Check if hybrid CAD + organic bridge is applicable (B-16)
        all_flags = set().union(*(r.flags for r in regions)) if regions else set()
        if "FLAT" in all_flags and "HIGH_CURVATURE" in all_flags:
            actions.append(
                Action(
                    id="act_hybrid_bridge",
                    backend_id="hybrid_cad_mesh_bridge",
                    operation=ActionKind.RUN_BACKEND,
                    target_regions=[r.id for r in regions],
                    expected_gain=3.2,
                )
            )

        # If candidates exist but none is optimized or validated
        if candidates and any(c.validation_report_id is None for c in candidates):
            actions.append(
                Action(
                    id="act_validate_all",
                    backend_id="system_validator",
                    operation=ActionKind.VALIDATE,
                    expected_gain=1.5,
                )
            )

        # Stop action is always an option if exhausted or satisfied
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
        """Aggregate geometric and state features from target regions for tabular loss prediction."""
        regs = [evidence_map.regions[rid] for rid in target_region_ids if rid in evidence_map.regions]
        if not regs:
            regs = list(evidence_map.regions.values())
        if not regs:
            return {"observability": 0.5, "criticality": 0.5}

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

    def _compute_system_loss(self, evidence_map: EvidenceMap, candidates: list[Candidate]) -> float:
        """Compute system-wide reconstruction loss across regions and candidates."""
        loss = 0.0
        for reg in evidence_map.regions.values():
            # Loss proportional to criticality and uncertainty
            loss += reg.criticality * (reg.uncertainty * 2.0 + (1.0 - reg.observability) * 3.0)

        if not candidates:
            loss += 10.0
        else:
            best_conf = max(c.confidence for c in candidates)
            loss += (1.0 - best_conf) * 5.0

        return loss

    def _estimate_user_seconds(self, action: Action) -> float:
        """Estimate user effort in seconds required for an action."""
        if action.operation == ActionKind.REQUEST_PHOTO:
            return 30.0
        if action.operation == ActionKind.REQUEST_QUEST_VIEW:
            return 25.0
        if action.operation == ActionKind.REQUEST_DIMENSION:
            return 45.0
        if action.operation == ActionKind.REQUEST_FLIP:
            return 20.0
        return 0.0  # Automated local compute

    def _estimate_compute_seconds(self, action: Action, profile: TargetProfile) -> float:
        """Estimate compute duration in seconds."""
        if action.operation in (ActionKind.REQUEST_PHOTO, ActionKind.REQUEST_QUEST_VIEW, ActionKind.STOP):
            return 0.05
        if action.backend_id == "neural_kernel_surface":
            return 1.2
        if action.backend_id == "poisson_surface":
            return 0.8
        if action.backend_id == "multi_hypothesis_cad":
            return 0.5
        return 0.3

    def _estimate_failure_risk(self, action: Action) -> float:
        """Estimate probability of failure or inconclusive outcome."""
        if action.operation == ActionKind.REQUEST_PHOTO:
            return 0.2  # User might capture blurry photo
        if action.backend_id == "point_cloud_completion":
            return 0.35  # Generative completion might mismatch
        if action.backend_id == "multi_hypothesis_cad":
            return 0.15
        return 0.1
