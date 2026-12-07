"""Cleaning, Pareto filter optimization, and semantic segmentation backends (§4.5, F-045, F-046)."""

from __future__ import annotations

import logging
import math
from typing import Any
import numpy as np
import scipy.spatial  # type: ignore[import-untyped]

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
from .surface_backends import _extract_roi_points, estimate_consistent_normals

logger = logging.getLogger(__name__)


def _compute_fpfh_descriptors(
    pts: np.ndarray,
    normals: np.ndarray,
    radius_mm: float = 6.0,
    bins: int = 11,
) -> np.ndarray:
    """Compute genuine 33D Fast Point Feature Histograms (SPFH + neighbor weighting, B-06)."""
    n_pts = len(pts)
    tree = scipy.spatial.cKDTree(pts)
    spfh = np.zeros((n_pts, 3 * bins), dtype=np.float64)
    neighbors_list: list[list[int]] = tree.query_ball_point(pts, r=radius_mm)

    for i, nbrs in enumerate(neighbors_list):
        if len(nbrs) < 2:
            continue
        p1 = pts[i]
        n1 = normals[i]
        u = n1
        nbr_arr = np.asarray([j for j in nbrs if j != i], dtype=np.int64)
        if len(nbr_arr) == 0:
            continue
        diffs = pts[nbr_arr] - p1
        dists = np.linalg.norm(diffs, axis=1)
        valid = dists > 1e-6
        if not np.any(valid):
            continue
        nbr_arr = nbr_arr[valid]
        diffs = diffs[valid]
        dists = dists[valid]
        dir_vec = diffs / dists[:, None]

        v = np.cross(u, dir_vec)
        v_norm = np.linalg.norm(v, axis=1, keepdims=True)
        good_v = v_norm[:, 0] > 1e-6
        v[good_v] /= v_norm[good_v]
        w = np.cross(u, v)

        n2 = normals[nbr_arr]
        alpha = np.clip(np.sum(v * n2, axis=1), -1.0, 1.0)
        phi = np.clip(np.sum(u * dir_vec, axis=1), -1.0, 1.0)
        theta = np.arctan2(np.sum(w * n2, axis=1), np.sum(u * n2, axis=1))

        b_a = np.clip(((alpha + 1.0) * 0.5 * bins).astype(int), 0, bins - 1)
        b_p = np.clip(((phi + 1.0) * 0.5 * bins).astype(int), 0, bins - 1)
        b_t = np.clip(
            ((theta + math.pi) / (2.0 * math.pi) * bins).astype(int), 0, bins - 1
        )
        np.add.at(spfh[i], b_a, 1.0)
        np.add.at(spfh[i], bins + b_p, 1.0)
        np.add.at(spfh[i], 2 * bins + b_t, 1.0)
        spfh[i] /= float(len(nbr_arr))

    fpfh = spfh.copy()
    for i, nbrs in enumerate(neighbors_list):
        neighbor_indices = [j for j in nbrs if j != i]
        if not neighbor_indices:
            continue
        d_inv = 1.0 / np.maximum(np.linalg.norm(pts[neighbor_indices] - pts[i], axis=1), 1e-3)
        fpfh[i] += np.sum(spfh[neighbor_indices] * d_inv[:, None], axis=0) / float(np.sum(d_inv))
    norms = np.linalg.norm(fpfh, axis=1, keepdims=True)
    return np.asarray(fpfh / np.maximum(norms, 1e-9), dtype=np.float64)


def global_fpfh_plus_gicp_align(
    source_pts: np.ndarray,
    target_pts: np.ndarray,
    *,
    voxel_size_mm: float = 2.5,
    max_icp_iters: int = 18,
) -> tuple[np.ndarray, np.ndarray, float, float, dict[str, Any]]:
    """Global FPFH RANSAC coarse alignment followed by weighted Point-to-Plane GICP refinement (B-06)."""
    src_full = np.asarray(source_pts, dtype=np.float64)
    tgt_full = np.asarray(target_pts, dtype=np.float64)
    if len(src_full) < 10 or len(tgt_full) < 10:
        return (
            src_full,
            np.eye(4),
            float("inf"),
            float("inf"),
            {"status": "INSUFFICIENT_POINTS"},
        )

    tgt_tree_full = scipy.spatial.cKDTree(tgt_full)
    d0, _ = tgt_tree_full.query(src_full, k=1)
    rms_before = float(np.sqrt(np.mean(d0**2)))

    # 1. Voxel downsample for global FPFH feature matching
    def _voxel_ds(p: np.ndarray) -> np.ndarray:
        step = max(float(voxel_size_mm), 0.5)
        q = np.floor(p / step).astype(np.int64)
        _, idx = np.unique(q, axis=0, return_index=True)
        out = p[idx]
        if len(out) > 220:
            stride = max(1, len(out) // 220)
            out = out[::stride][:220]
        return out

    s_ds = _voxel_ds(src_full)
    t_ds = _voxel_ds(tgt_full)
    s_n = estimate_consistent_normals(s_ds, k=min(10, max(3, len(s_ds) - 1)))
    t_n = estimate_consistent_normals(t_ds, k=min(10, max(3, len(t_ds) - 1)))

    rad = max(
        voxel_size_mm * 3.0,
        float(np.linalg.norm(t_ds.max(axis=0) - t_ds.min(axis=0))) * 0.2,
    )
    f_src = _compute_fpfh_descriptors(s_ds, s_n, radius_mm=rad)
    f_tgt = _compute_fpfh_descriptors(t_ds, t_n, radius_mm=rad)

    f_tree = scipy.spatial.cKDTree(f_tgt)
    _, corr_idx = f_tree.query(f_src, k=1)
    t_ds_tree = scipy.spatial.cKDTree(t_ds)

    # Coarse RANSAC triplet Kabsch alignment using top FPFH correspondences
    best_r = np.eye(3, dtype=np.float64)
    best_t = t_ds.mean(axis=0) - s_ds.mean(axis=0)
    d_coarse0, _ = t_ds_tree.query(s_ds + best_t, k=1)
    best_err = float(np.median(d_coarse0))

    rng = np.random.default_rng(42)
    if len(s_ds) >= 6:
        for _ in range(180):
            pick = rng.choice(len(s_ds), size=3, replace=False)
            p = s_ds[pick]
            q = t_ds[corr_idx[pick]]
            pc = p - p.mean(axis=0)
            qc = q - q.mean(axis=0)
            u, _, vt = np.linalg.svd(pc.T @ qc)
            r_cand = vt.T @ u.T
            if np.linalg.det(r_cand) < 0:
                vt[-1, :] *= -1.0
                r_cand = vt.T @ u.T
            t_cand = q.mean(axis=0) - r_cand @ p.mean(axis=0)
            cand_s = (r_cand @ s_ds.T).T + t_cand
            dc, _ = t_ds_tree.query(cand_s, k=1)
            med_e = float(np.mean(np.minimum(dc, voxel_size_mm * 3.0)))
            if med_e < best_err:
                best_err = med_e
                best_r = r_cand
                best_t = t_cand

    se3 = np.eye(4, dtype=np.float64)
    se3[:3, :3] = best_r
    se3[:3, 3] = best_t

    # 2. Point-to-Plane Gauss-Newton GICP fine refinement
    t_n_full = estimate_consistent_normals(
        tgt_full, k=min(12, max(3, len(tgt_full) - 1))
    )
    cur_full = (best_r @ src_full.T).T + best_t
    step_s = max(1, len(cur_full) // 500)
    for _ in range(max_icp_iters):
        p_sub = cur_full[::step_s]
        dists, nn = tgt_tree_full.query(p_sub, k=1)
        thresh = max(float(np.median(dists)) * 2.5, 1.5)
        keep = dists <= thresh
        if int(np.sum(keep)) < 8:
            break
        p_k = p_sub[keep]
        q_k = tgt_full[nn[keep]]
        n_k = t_n_full[nn[keep]]
        res = np.sum((p_k - q_k) * n_k, axis=1)
        # Linearized SE(3) Jacobian: [(p x n)^T, n^T] * [omega; v] = -res
        cross_pn = np.cross(p_k, n_k)
        J = np.hstack([cross_pn, n_k])
        delta, *_ = np.linalg.lstsq(
            J.T @ J + 1e-4 * np.eye(6), -(J.T @ res), rcond=None
        )
        omega, d_trans = delta[:3], delta[3:]
        ang = float(np.linalg.norm(omega))
        if ang > 1e-12:
            axis = omega / ang
            K = np.array(
                [
                    [0.0, -axis[2], axis[1]],
                    [axis[2], 0.0, -axis[0]],
                    [-axis[1], axis[0], 0.0],
                ]
            )
            d_r = np.eye(3) + math.sin(ang) * K + (1.0 - math.cos(ang)) * (K @ K)
        else:
            d_r = np.eye(3)
        delta_se3 = np.eye(4, dtype=np.float64)
        delta_se3[:3, :3] = d_r
        delta_se3[:3, 3] = d_trans
        se3 = delta_se3 @ se3
        cur_full = (d_r @ cur_full.T).T + d_trans
        if float(np.linalg.norm(delta)) < 1e-4:
            break

    d1, _ = tgt_tree_full.query(cur_full, k=1)
    rms_after = float(np.sqrt(np.mean(d1**2)))
    return (
        cur_full,
        se3,
        rms_before,
        rms_after,
        {
            "algorithm": "FPFH_RANSAC_PLUS_POINT_TO_PLANE_GICP",
            "fpfh_keypoints": int(len(s_ds)),
            "rms_before_mm": rms_before,
            "rms_after_mm": rms_after,
        },
    )


class ParetoCleaningBackend:
    """Regional Pareto cleaning filter optimization balancing noise removal vs detail recall (F-045, A-20)."""

    def probe(self) -> CapabilityReport:
        return CapabilityReport(
            backend_id="pareto_cleaning",
            available=True,
            version="1.1.0",
            description="Multi-filter Pareto evaluation (no-op, SOR 2sigma, SOR 2.5sigma, radius) minimizing roughness & feature loss.",
            supported_representations=[CandidateRepresentation.POINT_CLOUD],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return any(
            obs.evidence_kind
            in (EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED)
            and len(obs.samples) > 0
            for obs in request.observations
        )

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=256.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.2,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts, _ = _extract_roi_points(
            request,
            allowed_kinds={EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED},
        )
        if len(pts) == 0:
            return BackendResult(
                backend_id="pareto_cleaning", status="FAILED", failure_code="NO_POINTS"
            )
        if len(pts) < 10:
            return BackendResult(
                backend_id="pareto_cleaning",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        kdtree = scipy.spatial.KDTree(pts)
        k = min(16, len(pts))
        dists, _ = kdtree.query(pts, k=k)
        mean_dists = np.mean(dists[:, 1:], axis=1)

        global_mean = float(np.mean(mean_dists))
        global_std = float(np.std(mean_dists))
        coeff_var = global_std / (global_mean + 1e-6)

        # Build explicit Pareto candidate filter set
        median_nn = float(np.median(mean_dists))
        filters: dict[str, np.ndarray] = {
            "NO_OP_PRESERVE_DETAILS": np.ones(len(pts), dtype=bool)
        }
        if coeff_var >= 0.25:
            filters["SOR_2_5SIGMA"] = mean_dists <= (global_mean + 2.5 * global_std)
            filters["STATISTICAL_OUTLIER_REMOVAL"] = mean_dists <= (
                global_mean + 2.0 * global_std
            )
            # Radius isolation filter (drops lone sensor dust while preserving dense clusters/thin walls)
            filters["RADIUS_ISOLATION_FILTER"] = dists[:, min(4, k - 1)] <= max(
                median_nn * 3.0, 1e-3
            )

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
            bidir_rmse = math.sqrt(
                0.5 * (float(np.mean(fwd**2)) + float(np.mean(bwd**2)))
            )
            drop_fraction = 1.0 - float(len(sub) / len(pts))
            # Pareto cost: prioritize zero damage when clean, penalize residual roughness + detail drop
            pareto_cost = (
                roughness_cv
                + 0.5 * (bidir_rmse / max(median_nn, 1e-3))
                + 2.0 * max(0.0, drop_fraction - 0.15)
            )
            evaluations.append(
                {
                    "filter": name,
                    "retained": int(len(sub)),
                    "roughness_cv": roughness_cv,
                    "bidirectional_rmse_mm": bidir_rmse,
                    "pareto_cost": pareto_cost,
                }
            )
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
        bidirectional_rmse = math.sqrt(
            0.5 * (float(np.mean(fwd_d**2)) + float(np.mean(bwd_d**2)))
        )

        clean_hash = sha256_of_array(cleaned_pts)
        out_obs = Observation(
            id=f"clean_obs_{clean_hash[:12]}",
            asset_hash=clean_hash,
            source_kind="PARETO_CLEANED_PRIOR",
            samples=cleaned_pts,
            # F-045 / F-009: Derived cleaned cloud is ANALYTIC_INFERRED, never raw/registered measurement!
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            correlation_group=request.observations[0].correlation_group
            or request.observations[0].id,
            metadata={
                "filter": best_name,
                "original_count": len(pts),
                "cleaned_count": len(cleaned_pts),
                "bidirectional_rmse_mm": bidirectional_rmse,
                "pareto_candidates": evaluations,
            },
        )

        conf = float(
            np.clip(
                1.0 - min(0.8, bidirectional_rmse / max(median_nn * 3.0, 1.0)),
                0.1,
                0.96,
            )
        )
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
            metrics={
                "point_count": float(len(cleaned_pts)),
                "bidirectional_rmse_mm": bidirectional_rmse,
            },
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
            return BackendResult(
                backend_id="semantic_segmentation",
                status="FAILED",
                failure_code="NO_POINTS",
            )
        if len(pts) < 15:
            return BackendResult(
                backend_id="semantic_segmentation",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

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

                seg = GeometricPointSegmenter(
                    min_inliers=min(20, max(10, len(pts) // 6))
                ).segment(pts)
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
