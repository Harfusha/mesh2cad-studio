"""Cleaning, Pareto filter optimization, and semantic segmentation backends (§4.5, F-045, F-046)."""
from __future__ import annotations

import logging
import math
from typing import Any
import numpy as np
import scipy.spatial

from ..contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
    CapabilityReport,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    Region,
    ResourceEstimate,
    sha256_of_array,
)
from .registry import ReconstructionBackend
from .surface_backends import _extract_roi_points

logger = logging.getLogger(__name__)


class ParetoCleaningBackend:
    """Regional Pareto cleaning filter optimization balancing noise removal vs detail recall (F-045, A-20)."""

    def probe(self) -> CapabilityReport:
        return CapabilityReport(
            backend_id="pareto_cleaning",
            available=True,
            version="1.1.0",
            description="Multi-filter Pareto evaluation (no-op, SOR 2sigma, SOR 2.5sigma, radius) minimizing roughness & feature loss.",
            supported_representations=[CandidateRepresentation.POINT_CLOUD],
            supported_evidence_kinds=[EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return any(obs.evidence_kind in (EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED) and len(obs.samples) > 0 for obs in request.observations)

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=256.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.2,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts_64, _ = _extract_roi_points(
            request,
            allowed_kinds={EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED},
        )
        if len(pts_64) == 0:
            return BackendResult(backend_id="pareto_cleaning", status="FAILED", failure_code="NO_POINTS")
        if len(pts_64) < 10:
            return BackendResult(backend_id="pareto_cleaning", status="FAILED", failure_code="INSUFFICIENT_POINTS")

        pts = pts_64.astype(np.float32)
        kdtree = scipy.spatial.KDTree(pts)
        k = min(16, len(pts))
        dists, _ = kdtree.query(pts, k=k)
        mean_dists = np.mean(dists[:, 1:], axis=1)

        global_mean = float(np.mean(mean_dists))
        global_std = float(np.std(mean_dists))
        coeff_var = global_std / (global_mean + 1e-6)

        # Build explicit Pareto candidate filter set
        median_nn = float(np.median(mean_dists))
        filters: dict[str, np.ndarray] = {"NO_OP_PRESERVE_DETAILS": np.ones(len(pts), dtype=bool)}
        if coeff_var >= 0.25:
            filters["SOR_2_5SIGMA"] = mean_dists <= (global_mean + 2.5 * global_std)
            filters["STATISTICAL_OUTLIER_REMOVAL"] = mean_dists <= (global_mean + 2.0 * global_std)
            # Radius isolation filter (drops lone sensor dust while preserving dense clusters/thin walls)
            filters["RADIUS_ISOLATION_FILTER"] = (dists[:, min(4, k - 1)] <= max(median_nn * 3.0, 1e-3))

        evaluations: list[dict[str, Any]] = []
        best_name = "NO_OP_PRESERVE_DETAILS"
        best_mask = filters["NO_OP_PRESERVE_DETAILS"]
        best_score = float("inf")

        for name, mask in filters.items():
            sub = pts[mask]
            if len(sub) < 10:
                continue
            sub_tree = scipy.spatial.KDTree(sub)
            sub_k = min(10, len(sub))
            s_dists, _ = sub_tree.query(sub, k=sub_k)
            s_nn = np.mean(s_dists[:, 1:], axis=1)
            roughness_cv = float(np.std(s_nn) / (np.mean(s_nn) + 1e-6))
            fwd, _ = sub_tree.query(pts)
            bwd, _ = kdtree.query(sub)
            bidir_rmse = math.sqrt(0.5 * (float(np.mean(fwd ** 2)) + float(np.mean(bwd ** 2))))
            drop_fraction = 1.0 - float(len(sub) / len(pts))
            # Pareto cost: prioritize zero damage when clean, penalize residual roughness + detail drop
            pareto_cost = roughness_cv + 0.5 * (bidir_rmse / max(median_nn, 1e-3)) + 2.0 * max(0.0, drop_fraction - 0.15)
            evaluations.append({
                "filter": name,
                "retained": int(len(sub)),
                "roughness_cv": roughness_cv,
                "bidirectional_rmse_mm": bidir_rmse,
                "pareto_cost": pareto_cost,
            })
            if name == "NO_OP_PRESERVE_DETAILS" and coeff_var < 0.25:
                best_name, best_mask, best_score = name, mask, pareto_cost
                break
            if pareto_cost < best_score:
                best_score = pareto_cost
                best_name = name
                best_mask = mask

        cleaned_pts = pts[best_mask]
        kdtree_clean = scipy.spatial.KDTree(cleaned_pts)
        fwd_d, _ = kdtree_clean.query(pts)
        bwd_d, _ = kdtree.query(cleaned_pts)
        bidirectional_rmse = math.sqrt(0.5 * (float(np.mean(fwd_d ** 2)) + float(np.mean(bwd_d ** 2))))

        clean_hash = sha256_of_array(cleaned_pts)
        out_obs = Observation(
            id=f"clean_obs_{clean_hash[:12]}",
            asset_hash=clean_hash,
            source_kind="PARETO_CLEANED_PRIOR",
            samples=cleaned_pts,
            # F-045 / F-009: Derived cleaned cloud is ANALYTIC_INFERRED, never raw/registered measurement!
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            correlation_group=request.observations[0].correlation_group or request.observations[0].id,
            metadata={
                "filter": best_name,
                "original_count": len(pts),
                "cleaned_count": len(cleaned_pts),
                "bidirectional_rmse_mm": bidirectional_rmse,
                "pareto_candidates": evaluations,
            },
        )

        conf = float(np.clip(1.0 - min(0.8, bidirectional_rmse / max(median_nn * 3.0, 1.0)), 0.1, 0.96))
        cand = Candidate(
            id=f"clean_cand_{clean_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.POINT_CLOUD,
            artifact_hash=clean_hash,
            geometry_hash=clean_hash,
            geometry_ref=cleaned_pts,
            is_solid=False,
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={"point_count": float(len(cleaned_pts)), "bidirectional_rmse_mm": bidirectional_rmse},
            metadata={"selected_filter": best_name, "pareto_evaluations": evaluations},
        )

        return BackendResult(
            backend_id="pareto_cleaning",
            status="SUCCESS",
            candidates=[cand],
            evidence_produced=[out_obs],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "selected_filter": best_name,
                "removed_points": len(pts) - len(cleaned_pts),
                "bidirectional_rmse_mm": bidirectional_rmse,
                "pareto_candidates": evaluations,
            },
        )


class SemanticSegmentationBackend:
    """Pointwise feature classification reusing GeometricPointSegmenter + OOD UNKNOWN handling (F-046, B-25)."""

    def probe(self) -> CapabilityReport:
        return CapabilityReport(
            backend_id="semantic_segmentation",
            available=True,
            version="1.1.0",
            description="Deterministic pointwise geometric & RANSAC segmentation (plane, cylinder, fillet, hole, freeform, unknown; no neural weights).",
            supported_representations=[CandidateRepresentation.POINT_CLOUD],
            supported_evidence_kinds=[EvidenceKind.ANALYTIC_INFERRED],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
            baseline_proxy=True,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return any(len(obs.samples) > 0 for obs in request.observations)

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=200.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.25,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts, _ = _extract_roi_points(request)
        if len(pts) == 0:
            return BackendResult(backend_id="semantic_segmentation", status="FAILED", failure_code="NO_POINTS")
        if len(pts) < 15:
            return BackendResult(backend_id="semantic_segmentation", status="FAILED", failure_code="INSUFFICIENT_POINTS")

        # Local PCA descriptor + RANSAC geometric segmenter (when points >= 20)
        kdtree = scipy.spatial.KDTree(pts)
        k = min(20, len(pts))
        dists, idxs = kdtree.query(pts, k=k)
        median_nn = float(np.median(dists[:, 1])) if dists.shape[1] > 1 else 1.0

        labels: list[str] = []
        point_conf: list[float] = []
        for i in range(len(pts)):
            # OOD check: very isolated point has insufficient local support -> UNKNOWN
            if dists[i, min(4, k - 1)] > max(median_nn * 8.0, 50.0):
                labels.append("UNKNOWN")
                point_conf.append(0.2)
                continue

            nbrs = pts[idxs[i]]
            cov = np.cov(nbrs.T)
            eigvals = np.sort(np.linalg.eigvalsh(cov))
            l1, l2, l3 = eigvals[0], eigvals[1], eigvals[2]
            sum_e = l1 + l2 + l3 + 1e-9

            c_planarity = 2.0 * (l2 - l1) / sum_e
            c_cylindrical = (l3 - l2) / sum_e
            c_scatter = 3.0 * l1 / sum_e

            if c_planarity > 0.45:
                labels.append("PLANE")
                point_conf.append(float(min(0.95, 0.5 + c_planarity * 0.5)))
            elif c_cylindrical > 0.4:
                labels.append("CYLINDER")
                point_conf.append(float(min(0.95, 0.5 + c_cylindrical * 0.5)))
            elif c_scatter > 0.35:
                labels.append("FREEFORM")
                point_conf.append(float(min(0.90, 0.4 + c_scatter * 0.5)))
            else:
                labels.append("FILLET")
                point_conf.append(0.55)

        # Overlay RANSAC primitives (especially HOLE_WALL!) via existing GeometricPointSegmenter
        ransac_primitives: list[dict[str, Any]] = []
        if len(pts) >= 20:
            try:
                from ...geometric_segmenter import GeometricPointSegmenter
                seg = GeometricPointSegmenter(min_inliers=min(20, max(10, len(pts) // 6))).segment(pts)
                ransac_primitives = seg.get("primitives", [])
                for prim in ransac_primitives:
                    if prim.get("type") == "CYLINDER" and prim.get("is_hole"):
                        for idx in prim.get("inliers", []):
                            if 0 <= idx < len(labels):
                                labels[idx] = "HOLE"
                                point_conf[idx] = 0.85
            except Exception as exc:
                logger.debug("RANSAC primitive overlay skipped: %s", exc)

        classes, counts = np.unique(labels, return_counts=True)
        dominant_class = str(classes[np.argmax(counts)])
        class_dist = {str(k_c): int(cnt) for k_c, cnt in zip(classes, counts)}

        return BackendResult(
            backend_id="semantic_segmentation",
            status="SUCCESS",
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "algorithm": "EIGENVALUE_AND_RANSAC_GEOMETRIC_BASELINE",
                "trained_weights_used": False,
                "pointwise_labels": labels,
                "pointwise_confidences": point_conf,
                "dominant_class": dominant_class,
                "class_distribution": class_dist,
                "primitives_detected": len(ransac_primitives),
            },
        )
