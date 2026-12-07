"""Massively parallel GPU RANSAC and primitive surface fitting (planes, cylinders, spheres, cones)."""

from __future__ import annotations
import hashlib
import math
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import torch
from .gpu_pointcloud import get_torch_device, gpu_pairwise_dist


_PLANE_RANSAC_SCORE_PAIR_BUDGET = 16_777_216
_PLANE_RANSAC_CANDIDATE_BATCH = 256


def _count_plane_candidate_inliers(
    local_points: torch.Tensor,
    normals: Optional[torch.Tensor],
    candidate_normals: torch.Tensor,
    candidate_offsets: torch.Tensor,
    dist_thresh: float,
    normal_thresh: float,
) -> torch.Tensor:
    """Score every plane candidate with a hard bound on point-candidate pairs."""
    candidate_count = len(candidate_normals)
    candidate_batch = min(candidate_count, _PLANE_RANSAC_CANDIDATE_BATCH)
    point_batch = max(1, _PLANE_RANSAC_SCORE_PAIR_BUDGET // candidate_batch)
    counts = torch.zeros(candidate_count, dtype=torch.int64, device=local_points.device)

    for candidate_start in range(0, candidate_count, candidate_batch):
        candidate_stop = min(candidate_start + candidate_batch, candidate_count)
        normals_batch = candidate_normals[candidate_start:candidate_stop]
        offsets_batch = candidate_offsets[candidate_start:candidate_stop]
        batch_counts = torch.zeros(
            candidate_stop - candidate_start,
            dtype=torch.int64,
            device=local_points.device,
        )
        for point_start in range(0, len(local_points), point_batch):
            point_stop = min(point_start + point_batch, len(local_points))
            point_block = local_points[point_start:point_stop]
            distances = torch.matmul(
                point_block, normals_batch.T
            ) + offsets_batch.unsqueeze(0)
            inliers = distances.abs() <= dist_thresh
            if normals is not None:
                point_normals = normals[point_start:point_stop]
                normal_alignment = torch.matmul(point_normals, normals_batch.T).abs()
                inliers &= normal_alignment >= normal_thresh
            batch_counts += inliers.sum(dim=0)
        counts[candidate_start:candidate_stop] = batch_counts
    return counts


def _input_generator(
    points: torch.Tensor, algorithm: str, seed: Optional[int] = None
) -> Tuple[torch.Generator, int]:
    if seed is None:
        raw = points.detach().contiguous().cpu().numpy().tobytes()
        digest = hashlib.sha256(algorithm.encode("utf-8") + b"\0" + raw).digest()
        seed = int.from_bytes(digest[:8], "big") & 0x7FFFFFFFFFFFFFFF
    generator = torch.Generator(device=points.device)
    generator.manual_seed(int(seed))
    return generator, int(seed)


class GPUMultiPrimitiveRANSAC:
    def __init__(self, device: Optional[torch.device] = None):
        self.device = device or get_torch_device()

    def fit_plane_batch(
        self,
        points: torch.Tensor,
        normals: Optional[torch.Tensor] = None,
        num_candidates: int = 4096,
        dist_thresh: float = 0.5,
        normal_thresh: float = 0.85,
        seed: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fit a planar primitive using parallel candidate evaluation on GPU."""
        n = len(points)
        if n < 10:
            return None

        world_origin = points.mean(dim=0)
        local_points = points - world_origin
        # Sample 3 random points per candidate
        generator, seed = _input_generator(points, "plane-v2", seed)
        idx = torch.randint(
            0, n, (num_candidates, 3), device=self.device, generator=generator
        )
        p0 = local_points[idx[:, 0]]
        p1 = local_points[idx[:, 1]]
        p2 = local_points[idx[:, 2]]

        # Normal vector: cross(p1 - p0, p2 - p0)
        v1 = p1 - p0
        v2 = p2 - p0
        cand_normals = torch.cross(v1, v2, dim=1)
        norm_len = torch.norm(cand_normals, dim=1, keepdim=True).clamp(min=1e-8)
        cand_normals = cand_normals / norm_len

        # Plane equation: n . x + d = 0 => d = - n . p0
        cand_d = -(cand_normals * p0).sum(dim=1)

        inlier_counts = _count_plane_candidate_inliers(
            local_points,
            normals,
            cand_normals,
            cand_d,
            dist_thresh,
            normal_thresh,
        )
        best_cand_idx = int(torch.argmax(inlier_counts).item())
        best_count = inlier_counts[best_cand_idx].item()

        if best_count < 10:
            return None

        inliers = (
            torch.matmul(local_points, cand_normals[best_cand_idx])
            + cand_d[best_cand_idx]
        ).abs() <= dist_thresh
        if normals is not None:
            inliers &= (
                torch.matmul(normals, cand_normals[best_cand_idx]).abs()
                >= normal_thresh
            )
        inlier_pts = local_points[inliers]

        # Refine plane via PCA on inlier points
        centroid_local = inlier_pts.mean(dim=0)
        shifted = inlier_pts - centroid_local
        cov = torch.matmul(shifted.T, shifted) / len(inlier_pts)
        evals, evecs = torch.linalg.eigh(cov)
        refined_normal = evecs[:, 0]  # Smallest eigenvalue
        refined_d_local = -torch.dot(refined_normal, centroid_local).item()

        # Reclassify points against the refined hypothesis before reporting metrics.
        residuals = torch.matmul(local_points, refined_normal) + refined_d_local
        refined_inliers = residuals.abs() <= dist_thresh
        if normals is not None:
            refined_inliers &= (
                torch.matmul(normals, refined_normal).abs() >= normal_thresh
            )
        if int(refined_inliers.sum().item()) < 10:
            return None
        refined_points = points[refined_inliers]
        min_b = refined_points.min(dim=0).values.cpu().numpy().tolist()
        max_b = refined_points.max(dim=0).values.cpu().numpy().tolist()
        centroid = centroid_local + world_origin
        refined_d = refined_d_local - torch.dot(refined_normal, world_origin).item()

        return {
            "type": "PLANE",
            "normal": refined_normal.cpu().numpy().tolist(),
            "offset_d": refined_d,
            "centroid": centroid.cpu().numpy().tolist(),
            "inlier_count": int(refined_inliers.sum().item()),
            "inlier_mask": refined_inliers,
            "bounds": {"min": min_b, "max": max_b},
            "rms_error": float(residuals[refined_inliers].pow(2).mean().sqrt().item()),
            "algorithm_version": "plane-v2",
            "seed": seed,
        }

    def fit_cylinder_batch(
        self,
        points: torch.Tensor,
        normals: Optional[torch.Tensor],
        num_candidates: int = 4096,
        dist_thresh: float = 0.5,
        normal_thresh: float = 0.85,
        seed: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fit a cylinder primitive using parallel axis and radius estimation on GPU."""
        n = len(points)
        if n < 20 or normals is None:
            return None

        world_origin = points.mean(dim=0)
        local_points = points - world_origin
        # Sample 2 random points with their normals
        generator, seed = _input_generator(points, "cylinder-v2", seed)
        idx = torch.randint(
            0, n, (num_candidates, 2), device=self.device, generator=generator
        )
        n0 = normals[idx[:, 0]]
        n1 = normals[idx[:, 1]]

        # Candidate axis is perpendicular to both surface normals
        cand_axis = torch.cross(n0, n1, dim=1)
        axis_len = torch.norm(cand_axis, dim=1, keepdim=True)
        valid_axis = axis_len.squeeze(1) > 0.1
        cand_axis = cand_axis / axis_len.clamp(min=1e-8)

        # Use point 0 as reference point on axis
        p0 = local_points[idx[:, 0]]

        # Subsample points for candidate scoring to maintain ultra-fast speed
        sample_size = min(n, 2048)
        s_idx = torch.randperm(n, device=self.device, generator=generator)[:sample_size]
        sub_pts = local_points[s_idx]

        # For each candidate axis, compute distance of sub_pts to axis line:
        # dist = ||(p - p0) - ((p - p0).axis) axis||
        # Score promising axes as one tensor batch. The old Python loop called
        # .item() for every candidate, forcing thousands of GPU synchronizations
        # on realistic scans and making scan_to_cad exceed its MCP deadline.
        promising_idx = torch.where(valid_axis)[0][:256]
        if promising_idx.numel() == 0:
            return None

        axes = cand_axis[promising_idx]
        pa = p0[promising_idx]
        pb = local_points[idx[promising_idx, 1]]
        na = n0[promising_idx]
        nb = n1[promising_idx]

        pa_proj = pa - (pa * axes).sum(dim=1, keepdim=True) * axes
        pb_proj = pb - (pb * axes).sum(dim=1, keepdim=True) * axes
        na_proj = na - (na * axes).sum(dim=1, keepdim=True) * axes
        nb_proj = nb - (nb * axes).sum(dim=1, keepdim=True) * axes
        na_len = torch.norm(na_proj, dim=1)
        nb_len = torch.norm(nb_proj, dim=1)
        na_proj = na_proj / na_len.clamp(min=1e-8).unsqueeze(1)
        nb_proj = nb_proj / nb_len.clamp(min=1e-8).unsqueeze(1)
        diff_n_norm = torch.norm(na_proj - nb_proj, dim=1)
        diff_p_norm = torch.norm(pa_proj - pb_proj, dim=1)
        radii = diff_p_norm / diff_n_norm.clamp(min=1e-8)
        valid = (na_len >= 0.1) & (nb_len >= 0.1) & (diff_n_norm >= 0.1)
        valid &= torch.isfinite(radii) & (radii >= 0.5) & (radii <= 5000.0)
        if not valid.any():
            return None

        axes = axes[valid]
        radii = radii[valid]
        na_proj = na_proj[valid]
        pa_proj = pa_proj[valid]
        origins = torch.stack(
            (
                pa_proj - radii.unsqueeze(1) * na_proj,
                pa_proj + radii.unsqueeze(1) * na_proj,
            ),
            dim=0,
        )

        # Bound score memory even if this fitter's limits change later.
        point_sq = (sub_pts * sub_pts).sum(dim=1, keepdim=True)
        best_count = 0
        best_cand = None
        best_r = 0.0
        for start in range(0, len(axes), 128):
            stop = min(start + 128, len(axes))
            axis_batch = axes[start:stop]
            radius_batch = radii[start:stop]
            origin_batch = origins[:, start:stop]
            for sign_index in range(2):
                origin_batch_sign = origin_batch[sign_index]
                radial_sq = (
                    point_sq
                    + (origin_batch_sign * origin_batch_sign).sum(dim=1).unsqueeze(0)
                    - 2.0 * torch.matmul(sub_pts, origin_batch_sign.T)
                ).clamp(min=0.0)
                axial = torch.matmul(sub_pts, axis_batch.T) - (
                    origin_batch_sign * axis_batch
                ).sum(dim=1).unsqueeze(0)
                radius_distance = torch.sqrt(
                    (radial_sq - axial.square()).clamp(min=0.0)
                )
                counts = (
                    (radius_distance - radius_batch.unsqueeze(0)).abs() <= dist_thresh
                ).sum(dim=0)
                local_best = int(counts.argmax().item())
                local_count = int(counts[local_best].item())
                if local_count > best_count:
                    best_count = local_count
                    best_cand = (axis_batch[local_best], origin_batch_sign[local_best])
                    best_r = float(radius_batch[local_best].item())

        if best_cand is None or best_count < 15:
            return None

        axis, origin = best_cand
        # Evaluate over all points
        diff = local_points - origin
        proj = (diff * axis).sum(dim=1, keepdim=True) * axis
        rad_vec = diff - proj
        rads = torch.norm(rad_vec, dim=1)
        err = (rads - best_r).abs()
        inlier_mask = err <= dist_thresh
        total_inliers = int(inlier_mask.sum().item())

        if total_inliers < 20:
            return None

        inlier_pts = points[inlier_mask]
        inlier_local = local_points[inlier_mask]
        proj_along_axis = (inlier_local - origin).matmul(axis)
        h_min = float(proj_along_axis.min().item())
        h_max = float(proj_along_axis.max().item())
        height = max(0.1, h_max - h_min)

        return {
            "type": "CYLINDER",
            "axis": axis.cpu().numpy().tolist(),
            "origin": (origin + world_origin).cpu().numpy().tolist(),
            "radius": float(best_r),
            "height": float(height),
            "inlier_count": total_inliers,
            "inlier_mask": inlier_mask,
            "bounds": {
                "min": inlier_pts.min(dim=0).values.cpu().numpy().tolist(),
                "max": inlier_pts.max(dim=0).values.cpu().numpy().tolist(),
            },
            "rms_error": float(err[inlier_mask].pow(2).mean().sqrt().item()),
            "algorithm_version": "cylinder-v2",
            "seed": seed,
        }

    def fit_sphere_batch(
        self,
        points: torch.Tensor,
        num_candidates: int = 2048,
        dist_thresh: float = 0.5,
        seed: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fit a spherical primitive on GPU."""
        n = len(points)
        if n < 20:
            return None

        world_origin = points.mean(dim=0)
        local_points = points - world_origin
        generator, seed = _input_generator(points, "sphere-v2", seed)
        idx = torch.randint(
            0, n, (num_candidates, 4), device=self.device, generator=generator
        )
        p0 = local_points[idx[:, 0]]
        delta = local_points[idx[:, 1:]] - p0.unsqueeze(1)
        matrix = 2.0 * delta
        rhs = (delta * delta).sum(dim=2)
        conditions = torch.linalg.cond(matrix)
        valid = torch.isfinite(conditions) & (conditions <= 1e8)
        candidate_indices = torch.where(valid)[0]
        if not len(candidate_indices):
            return None
        centers_local, solve_info = torch.linalg.solve_ex(
            matrix[candidate_indices],
            rhs[candidate_indices].unsqueeze(-1),
            check_errors=False,
        )
        centers_local = centers_local.squeeze(-1)
        solvable = (solve_info == 0) & torch.isfinite(centers_local).all(dim=1)
        candidate_indices = candidate_indices[solvable]
        centers_local = centers_local[solvable]
        if not len(candidate_indices):
            return None
        cand_center = p0[candidate_indices] + centers_local
        cand_radius = torch.norm(centers_local, dim=1)
        valid_radius = (
            torch.isfinite(cand_radius) & (cand_radius >= 1.0) & (cand_radius <= 5000.0)
        )
        candidate_indices = candidate_indices[valid_radius]
        cand_center = cand_center[valid_radius]
        cand_radius = cand_radius[valid_radius]
        if not len(candidate_indices):
            return None

        # Subsample for evaluation
        sample_size = min(n, 2048)
        s_idx = torch.randperm(n, device=self.device, generator=generator)[:sample_size]
        sub_pts = local_points[s_idx]

        # Evaluate candidate spheres
        dists = gpu_pairwise_dist(cand_center, sub_pts)  # [num_cand, sample_size]
        errs = (dists - cand_radius.unsqueeze(1)).abs()
        inlier_counts = (errs <= dist_thresh).sum(dim=1)

        best_idx = torch.argmax(inlier_counts).item()
        if inlier_counts[best_idx].item() < 15:
            return None

        best_center = cand_center[best_idx]
        best_r = float(cand_radius[best_idx].item())
        if best_r < 1.0 or best_r > 5000.0:
            return None

        # Robust least-squares refit in local coordinates, followed by final reclassification.
        initial_mask = (
            torch.norm(local_points - best_center, dim=1) - best_r
        ).abs() <= dist_thresh
        if int(initial_mask.sum().item()) < 20:
            return None
        # Keep the seeded hypothesis in the source dtype, but refit in float64:
        # float32 least-squares rounding can vary between identical CPU runs.
        fit_points = torch.unique(local_points[initial_mask].to(torch.float64), dim=0)
        if len(fit_points) < 20:
            return None
        origin = fit_points.mean(dim=0)
        local = fit_points - origin
        design = torch.cat(
            (
                2.0 * local,
                torch.ones((len(local), 1), dtype=local.dtype, device=local.device),
            ),
            dim=1,
        )
        target = (local * local).sum(dim=1)
        try:
            solution = torch.linalg.lstsq(design, target.unsqueeze(1)).solution[:, 0]
        except RuntimeError:
            return None
        refined_center = origin + solution[:3]
        refined_radius = torch.sqrt(
            torch.clamp(solution[3] + (solution[:3] * solution[:3]).sum(), min=0.0)
        )
        if not torch.isfinite(refined_center).all() or not torch.isfinite(
            refined_radius
        ):
            return None
        best_center = refined_center
        best_r = float(refined_radius.item())
        if best_r < 1.0 or best_r > 5000.0:
            return None
        all_dists = torch.norm(local_points - best_center, dim=1)
        inlier_mask = (all_dists - best_r).abs() <= dist_thresh
        total_inliers = int(inlier_mask.sum().item())

        if total_inliers < 20:
            return None

        return {
            "type": "SPHERE",
            "center": (best_center + world_origin).cpu().numpy().tolist(),
            "radius": float(best_r),
            "inlier_count": total_inliers,
            "inlier_mask": inlier_mask,
            "bounds": {
                "min": points[inlier_mask].min(dim=0).values.cpu().numpy().tolist(),
                "max": points[inlier_mask].max(dim=0).values.cpu().numpy().tolist(),
            },
            "rms_error": float(
                (all_dists[inlier_mask] - best_r).pow(2).mean().sqrt().item()
            ),
            "algorithm_version": "sphere-v2",
            "seed": seed,
        }

    def segment_all_primitives(
        self,
        points: torch.Tensor,
        normals: Optional[torch.Tensor] = None,
        min_inliers: int = 50,
        max_primitives: int = 25,
        dist_thresh: float = 0.5,
        num_candidates: int = 4096,
    ) -> List[Dict[str, Any]]:
        """Iterative greedy multi-primitive segmentation on GPU."""
        candidate_count = max(1, int(num_candidates))
        points = points.to(self.device)
        if normals is not None:
            normals = normals.to(self.device)
        remaining_mask = torch.ones(len(points), dtype=torch.bool, device=self.device)
        primitives: List[Dict[str, Any]] = []

        for _ in range(max_primitives):
            rem_count = remaining_mask.sum().item()
            if rem_count < min_inliers:
                break

            current_pts = points[remaining_mask]
            current_norms = normals[remaining_mask] if normals is not None else None

            # Test Plane
            plane = self.fit_plane_batch(
                current_pts,
                current_norms,
                num_candidates=candidate_count,
                dist_thresh=dist_thresh,
            )
            # Test Cylinder
            cylinder = self.fit_cylinder_batch(
                current_pts,
                current_norms,
                num_candidates=candidate_count,
                dist_thresh=dist_thresh,
            )
            # Test Sphere
            sphere = self.fit_sphere_batch(
                current_pts,
                num_candidates=max(1, candidate_count // 2),
                dist_thresh=dist_thresh,
            )

            candidates = [c for c in (plane, cylinder, sphere) if c is not None]
            if not candidates:
                break

            # Pick candidate with most inliers
            best = max(candidates, key=lambda c: c["inlier_count"])
            if best["inlier_count"] < min_inliers:
                break

            # Map inlier mask back to global indices
            rem_indices = torch.where(remaining_mask)[0]
            local_inliers = best["inlier_mask"]
            global_inliers = rem_indices[local_inliers]

            global_mask = torch.zeros(len(points), dtype=torch.bool, device=self.device)
            global_mask[global_inliers] = True
            best["inlier_mask"] = global_mask
            best["primitive_id"] = f"prim_{len(primitives):03d}_{best['type'].lower()}"

            primitives.append(best)
            remaining_mask[global_inliers] = False

        return primitives
