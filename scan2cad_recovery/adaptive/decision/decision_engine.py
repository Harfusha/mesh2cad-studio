"""Unified local-first multi-layer decision architecture (F-001, F-017, F-059..061, §6 A-23)."""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any
import numpy as np

from ..contracts import (
    Action,
    ActionKind,
    Candidate,
    FailureCause,
    Region,
    TargetProfile,
)
from ..evidence_map import EvidenceMap
from .action_ranker import ActionRanker, RankedAction
from .local_model_client import query_local_reasoning, query_local_vision

logger = logging.getLogger(__name__)


def _parse_strict_confidence(raw: Any) -> tuple[bool, float]:
    """Validate AI output confidence strictly finite in [0.0, 1.0] without defaults (F-060)."""
    if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return False, 0.0
    val = float(raw)
    if not math.isfinite(val) or val < 0.0 or val > 1.0:
        return False, 0.0
    return True, val


@dataclass
class DecisionRequest:
    """Standardized decision query conforming to §6.2."""

    action_space: list[str]
    evidence_revision: int
    task_type: str  # "DIAGNOSE_DEFECT", "CANDIDATE_PREFERENCE", "SELECT_ACTION"
    region_ids: list[str] = field(default_factory=list)
    normalized_features: dict[str, float] = field(default_factory=dict)
    candidate_ids: list[str] = field(default_factory=list)
    image_ref: np.ndarray | None = None
    confidence_threshold: float = 0.70


@dataclass
class DecisionResponse:
    """Structured, verified decision response carrying full action identity (F-001, F-017)."""

    selected_option: str  # ActionKind name, Candidate ID, or FailureCause
    action_id: str = ""
    backend_id: str = ""
    target_region_ids: list[str] = field(default_factory=list)
    expected_revision: int = 0
    is_abstain: bool = False
    confidence_score: float = 0.0
    layer_used: int = 0
    model_used: bool = False
    model_id: str = ""
    model_digest: str = ""
    reason_codes: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    normalized_features: dict[str, float] | None = None
    latency_ms: float = 0.0
    error: str | None = None


class DecisionEngine:
    """Unified multi-layer local decision stack combining hard rules, tabular ranking, and verified local models."""

    def __init__(self) -> None:
        self.ranker = ActionRanker()

    def decide_next_step(
        self,
        evidence_map: EvidenceMap,
        candidates: list[Candidate],
        scale_verified: bool = True,
        profile: TargetProfile = TargetProfile.BALANCED,
        available_backends: set[str] | None = None,
        excluded_action_kinds: set[str] | None = None,
    ) -> DecisionResponse:
        """Evaluate local decision stack preserving exact selected action_id, backend_id, and target regions (F-001)."""
        # Layer 0: Hard Invariant Rules (Scale, Regions, Plateau)
        if not scale_verified:
            return DecisionResponse(
                selected_option=ActionKind.REQUEST_CALIBRATION.value,
                action_id="act_request_calibration",
                backend_id="calibration_gate",
                target_region_ids=list(evidence_map.regions.keys()),
                expected_revision=evidence_map.revision,
                is_abstain=False,
                confidence_score=1.0,
                layer_used=0,
                model_used=False,
                reason_codes=["SCALE_UNVERIFIED_HARD_GATE"],
            )

        if not evidence_map.regions:
            return DecisionResponse(
                selected_option=ActionKind.STOP.value,
                action_id="act_stop_no_regions",
                backend_id="system",
                expected_revision=evidence_map.revision,
                is_abstain=True,
                confidence_score=0.0,
                layer_used=0,
                model_used=False,
                reason_codes=["NO_MEASURED_REGIONS_PARTITIONED"],
            )

        self.ranker.prepare_evidence(evidence_map.revision)
        if self.ranker.is_plateau_reached(max_stagnant=2):
            return DecisionResponse(
                selected_option=ActionKind.STOP.value,
                action_id="act_stop_plateau",
                backend_id="system",
                expected_revision=evidence_map.revision,
                is_abstain=False,
                confidence_score=0.95,
                layer_used=0,
                model_used=False,
                reason_codes=["OPTIMIZATION_PLATEAU_REACHED"],
            )

        # Layer 1/2: Feasible action ranking
        ranked_actions = self.ranker.rank_actions(
            evidence_map, candidates, profile, available_backends=available_backends
        )
        if excluded_action_kinds:
            ranked_actions = [
                ranked
                for ranked in ranked_actions
                if ranked.action.operation.value not in excluded_action_kinds
            ]
        if not ranked_actions:
            return DecisionResponse(
                selected_option=ActionKind.STOP.value,
                action_id="act_stop_no_feasible",
                backend_id="system",
                expected_revision=evidence_map.revision,
                is_abstain=True,
                confidence_score=0.0,
                layer_used=1,
                model_used=False,
                reason_codes=["NO_FEASIBLE_ACTIONS"],
            )

        action_by_id: dict[str, RankedAction] = {r.action.id: r for r in ranked_actions}
        top_ranked = ranked_actions[0]

        # When top two feasible actions are nearly tied, consult local reasoning model with FULL evidence context (F-059)
        if (
            len(ranked_actions) > 1
            and abs(top_ranked.score - ranked_actions[1].score) < 0.2
        ):
            top_slice = ranked_actions[:3]
            local_resp = self._consult_local_decision_model(
                task_type="SELECT_ACTION",
                options=[r.action.id for r in top_slice],
                evidence_map=evidence_map,
                top_ranked=top_ranked.action.id,
                action_metadata=[
                    {
                        "action_id": r.action.id,
                        "operation": r.action.operation.value,
                        "backend_id": r.action.backend_id,
                        "target_regions": r.action.target_regions,
                        "score": round(r.score, 4),
                        "expected_gain": round(r.expected_loss_reduction, 4),
                    }
                    for r in top_slice
                ],
                candidates=candidates,
            )
            if not local_resp.is_abstain and local_resp.action_id in action_by_id:
                chosen = action_by_id[local_resp.action_id].action
                return DecisionResponse(
                    selected_option=chosen.operation.value,
                    action_id=chosen.id,
                    backend_id=chosen.backend_id,
                    target_region_ids=list(chosen.target_regions),
                    expected_revision=evidence_map.revision,
                    is_abstain=False,
                    confidence_score=local_resp.confidence_score,
                    layer_used=local_resp.layer_used,
                    model_used=local_resp.model_used,
                    model_id=local_resp.model_id,
                    model_digest=local_resp.model_digest,
                    reason_codes=local_resp.reason_codes,
                    evidence_refs=local_resp.evidence_refs,
                    latency_ms=local_resp.latency_ms,
                )

        act = top_ranked.action
        return DecisionResponse(
            selected_option=act.operation.value,
            action_id=act.id,
            backend_id=act.backend_id,
            target_region_ids=list(act.target_regions),
            expected_revision=evidence_map.revision,
            is_abstain=False,
            confidence_score=float(
                np.clip(0.5 + top_ranked.expected_loss_reduction * 0.08, 0.1, 0.95)
            ),
            layer_used=1,
            model_used=False,
            reason_codes=[top_ranked.reason],
            evidence_refs=sorted(list(evidence_map.observations.keys())),
        )

    def diagnose_defect_cause(
        self,
        region: Region,
        image_roi: np.ndarray | None = None,
        depth_roi: np.ndarray | None = None,
    ) -> DecisionResponse:
        """Diagnose root cause of surface discrepancy; defaults to UNKNOWN/abstain when ambiguous (F-061)."""
        if (
            "FLAT" in region.flags
            and region.observability > 0.8
            and region.residuals_rms_mm < 0.1
        ):
            return DecisionResponse(
                selected_option=FailureCause.SCAN_GAP.value,
                is_abstain=False,
                confidence_score=0.85,
                layer_used=0,
                model_used=False,
                reason_codes=["DETERMINISTIC_FLAT_OBSERVED_GAP"],
            )

        return self._classify_defect_local_or_rule(region, image_roi, depth_roi)

    def _consult_local_decision_model(
        self,
        task_type: str,
        options: list[str],
        evidence_map: EvidenceMap,
        top_ranked: str,
        action_metadata: list[dict[str, Any]] | None = None,
        candidates: list[Candidate] | None = None,
    ) -> DecisionResponse:
        """Query local Ollama model with full ROI evidence; fail-closed to honest rule fallback (F-017, F-059, F-060)."""
        if (
            not options
            or task_type
            not in ("SELECT_ACTION", "CANDIDATE_PREFERENCE", "DIAGNOSE_DEFECT")
            or top_ranked not in options
        ):
            fallback_opt = options[0] if options else ActionKind.STOP.value
            return DecisionResponse(
                selected_option=fallback_opt,
                action_id=fallback_opt if action_metadata else "",
                is_abstain=True,
                confidence_score=0.0,
                layer_used=1,
                model_used=False,
                reason_codes=["INVALID_DECISION_REQUEST_ABSTAIN"],
            )

        region_summary = [
            {
                "id": r.id,
                "observability": round(r.observability, 3),
                "noise_level": round(r.noise_level, 3),
                "uncertainty": round(r.uncertainty, 3),
                "flags": sorted(list(r.flags)),
            }
            for r in list(evidence_map.regions.values())[:8]
        ]
        cand_summary = [
            {
                "id": c.id,
                "rep": c.representation.value,
                "status": c.validation_status,
                "rms": c.metrics.get("source_fit_rms_mm"),
            }
            for c in (candidates or [])[:6]
        ]
        evidence_context = {
            "evidence_revision": evidence_map.revision,
            "regions": region_summary,
            "candidates": cand_summary,
            "action_options": action_metadata or [{"option": o} for o in options],
            "conflicts": len(evidence_map.conflicts),
        }
        prompt = (
            f"3D scan reconstruction decision task={task_type}. "
            f"Evidence={json.dumps(evidence_context)}. "
            f'Select ONE allowed id from {options}. Return strict JSON: {{"selected": "<id>", "confidence": 0.85}}'
        )

        t0 = time.perf_counter()
        llm_res = query_local_reasoning(prompt, timeout_s=1.5)
        lat_ms = (time.perf_counter() - t0) * 1000.0

        if llm_res and isinstance(llm_res, dict):
            chosen = str(llm_res.get("selected", "")).strip()
            conf_ok, conf_val = _parse_strict_confidence(llm_res.get("confidence"))
            receipt = (
                llm_res.get("_model_receipt")
                if isinstance(llm_res.get("_model_receipt"), dict)
                else {}
            )
            if chosen in options and conf_ok and conf_val >= 0.5:
                return DecisionResponse(
                    selected_option=chosen,
                    action_id=chosen,
                    is_abstain=False,
                    confidence_score=conf_val,
                    layer_used=5,
                    model_used=True,
                    model_id=str(receipt.get("model_id", "")),
                    model_digest=str(receipt.get("model_digest", "")),
                    reason_codes=["LOCAL_OLLAMA_REASONING_SELECTED"],
                    evidence_refs=sorted(list(evidence_map.observations.keys())),
                    latency_ms=lat_ms,
                )
            # Invalid model output (F-060: NaN, bad confidence, out-of-whitelist ID -> strict abstain)
            return DecisionResponse(
                selected_option=top_ranked,
                action_id=top_ranked,
                is_abstain=True,
                confidence_score=0.0,
                layer_used=1,
                model_used=False,
                reason_codes=["LOCAL_MODEL_INVALID_OUTPUT_ABSTAIN"],
                latency_ms=lat_ms,
            )

        # F-017: Honest offline fallback — layer 1 rule fallback, model_used=False!
        return DecisionResponse(
            selected_option=top_ranked,
            action_id=top_ranked,
            is_abstain=True,
            confidence_score=0.0,
            layer_used=1,
            model_used=False,
            reason_codes=["RULE_FALLBACK_NO_MODEL"],
            latency_ms=lat_ms,
        )

    def _classify_defect_local_or_rule(
        self,
        region: Region,
        image_roi: np.ndarray | None,
        depth_roi: np.ndarray | None,
    ) -> DecisionResponse:
        """Defect classification via verified local vision model or transparent rule fallback (F-017, F-061)."""
        features: dict[str, float] = {
            "observability": float(region.observability),
            "point_density": float(region.point_density),
            "noise_level": float(region.noise_level),
            "criticality": float(region.criticality),
        }

        if image_roi is not None and image_roi.size > 100:
            v_prompt = (
                "Inspect this 3D scan surface discrepancy ROI. Classify as ONE of: "
                "OCCLUSION, SCAN_GAP, REAL_HOLE, REGISTRATION_ERROR, THIN_WALL, REFLECTION, UNKNOWN. "
                'Return strict JSON: {"cause": "<ENUM>", "confidence": 0.0_to_1.0}'
            )
            t0 = time.perf_counter()
            v_res = query_local_vision(image_roi, v_prompt, timeout_s=2.0)
            lat_ms = (time.perf_counter() - t0) * 1000.0
            if v_res and isinstance(v_res, dict):
                cand_cause = str(v_res.get("cause", "")).strip().upper()
                conf_ok, conf_val = _parse_strict_confidence(v_res.get("confidence"))
                receipt = (
                    v_res.get("_model_receipt")
                    if isinstance(v_res.get("_model_receipt"), dict)
                    else {}
                )
                if (
                    cand_cause in {e.value for e in FailureCause}
                    and conf_ok
                    and conf_val >= 0.5
                ):
                    return DecisionResponse(
                        selected_option=cand_cause,
                        is_abstain=(cand_cause == FailureCause.UNKNOWN.value),
                        confidence_score=conf_val,
                        layer_used=5,
                        model_used=True,
                        model_id=str(receipt.get("model_id", "")),
                        model_digest=str(receipt.get("model_digest", "")),
                        reason_codes=[f"LOCAL_OLLAMA_VISION_CLASSIFIED_{cand_cause}"],
                        normalized_features=features,
                        latency_ms=lat_ms,
                    )

        # Deterministic heuristic rule classifier (honest layer 1, default UNKNOWN when ambiguous! F-061)
        is_abstain = False
        if region.observability < 0.2:
            cause = FailureCause.OCCLUSION
            conf = 0.70
        elif "THIN_WALL" in region.flags:
            cause = FailureCause.THIN_WALL
            conf = 0.65
        elif "HIGH_CURVATURE" in region.flags and region.noise_level > 0.2:
            cause = FailureCause.REGISTRATION_ERROR
            conf = 0.60
        elif region.point_density < 0.05:
            cause = FailureCause.SCAN_GAP
            conf = 0.65
        elif "HOLE" in region.flags and region.observability >= 0.75:
            cause = FailureCause.REAL_HOLE
            conf = 0.72
        else:
            # F-061: Without distinguishing free-space/silhouette/hole evidence, abstain as UNKNOWN!
            cause = FailureCause.UNKNOWN
            conf = 0.0
            is_abstain = True

        return DecisionResponse(
            selected_option=cause.value,
            is_abstain=is_abstain,
            confidence_score=conf,
            layer_used=1,
            model_used=False,
            reason_codes=[f"RULE_HEURISTIC_{cause.value}"],
            normalized_features=features,
        )
