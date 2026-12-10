"""Unified 3D spatial evidence map, region manager, and dependency graph."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any, Iterable
import numpy as np

from ..rust_geometry import (
    sensor_ray_voxels_cuda,
    sensor_ray_voxels_rust,
    unique_voxel_first_indices,
    voxel_welford_rust,
    voxel_welford_update_available,
    voxel_welford_update_rust,
)
from .contracts import (
    Candidate,
    EvidenceKind,
    Observation,
    Region,
)


class VoxelState(int):
    UNKNOWN = 0
    KNOWN_FREE_SPACE = 1
    OBSERVED_SURFACE = 2
    PRIOR_HYPOTHESIS = 3
    CONFLICT = 4


_MEASURED_KINDS = frozenset(
    {
        EvidenceKind.RAW_MEASURED,
        EvidenceKind.REGISTERED_MEASURED,
        EvidenceKind.MULTIVIEW_TRIANGULATED,
    }
)


def _is_exactly_representable_as_float32(values: np.ndarray) -> bool:
    values = np.asarray(values, dtype=np.float64)
    with np.errstate(over="ignore", invalid="ignore"):
        narrowed = values.astype(np.float32)
    return bool(
        np.isfinite(narrowed).all()
        and np.array_equal(values, narrowed.astype(np.float64))
    )


def _python_sensor_ray_coords(
    point: np.ndarray,
    origin: np.ndarray,
    voxel_size: float,
    inv_voxel_size: float,
) -> Iterable[tuple[int, int, int]]:
    direction = point - origin
    dist = float(np.linalg.norm(direction))
    if not math.isfinite(dist) or dist < voxel_size * 2.0:
        return
    unit_dir = direction / dist
    max_t = dist - voxel_size * 1.5
    if max_t <= 0.0:
        return
    ray_step = voxel_size * 0.5
    cur_t = max(voxel_size, max_t - ray_step * 2000)
    visited: set[tuple[int, int, int]] = set()
    n_steps = 0
    while cur_t < max_t and n_steps < 2000:
        n_steps += 1
        sample_p = origin + unit_dir * cur_t
        coord = (
            int(math.floor(sample_p[0] * inv_voxel_size)),
            int(math.floor(sample_p[1] * inv_voxel_size)),
            int(math.floor(sample_p[2] * inv_voxel_size)),
        )
        if coord not in visited:
            visited.add(coord)
            yield coord
        cur_t += ray_step


@dataclass
class EvidenceVoxel:
    """Micro-volume element holding separated measured, prior, and free-space evidence."""

    coord: tuple[int, int, int]
    state: int = VoxelState.UNKNOWN
    point_count: int = 0
    confidence: float = 0.0
    mean_position: np.ndarray = field(
        default_factory=lambda: np.zeros(3, dtype=np.float64)
    )
    mean_normal: np.ndarray = field(
        default_factory=lambda: np.zeros(3, dtype=np.float64)
    )
    variance: float = 0.0
    welford_m2: float = 0.0
    sensor_variance: float = 0.0
    observation_ids: set[str] = field(default_factory=set)
    independent_groups: set[str] = field(default_factory=set)
    carved_by_obs_ids: set[str] = field(default_factory=set)
    region_id: str | None = None
    evidence_kinds: set[EvidenceKind] = field(default_factory=set)
    is_measured: bool = False
    is_prior: bool = False
    conflict_count: int = 0
    prior_point_count: int = 0
    prior_confidence: float = 0.0
    prior_mean_position: np.ndarray = field(
        default_factory=lambda: np.zeros(3, dtype=np.float64)
    )
    source_observation_ids: dict[str, str] = field(
        default_factory=dict
    )  # {obs_id: evidence_kind}


class EvidenceMap:
    """Unified multi-modal spatial evidence map conforming to spec §3 A-01, A-02."""

    def __init__(
        self,
        voxel_size_mm: float = 2.0,
        max_voxels: int = 250_000,
        max_coord_mm: float = 1e6,
    ) -> None:
        vs = float(voxel_size_mm)
        if not math.isfinite(vs) or vs <= 0.0:
            raise ValueError(f"INVALID_VOXEL_SIZE_MM: {voxel_size_mm!r}")
        if int(max_voxels) < 1:
            raise ValueError(f"INVALID_MAX_VOXELS: {max_voxels!r}")
        self.voxel_size_mm = vs
        self.inv_voxel_size = 1.0 / self.voxel_size_mm
        self.max_voxels = int(max_voxels)
        self.max_coord_mm = float(max_coord_mm)
        self.revision: int = 0
        self.dropped_new_voxels: int = 0
        self.conflicts: list[dict[str, Any]] = []

        # Spatial storage: map from (ix, iy, iz) -> EvidenceVoxel
        self.voxels: dict[tuple[int, int, int], EvidenceVoxel] = {}

        # Observations registry
        self.observations: dict[str, Observation] = {}

        # Regions registry
        self.regions: dict[str, Region] = {}

        # Invalidation dependency graph:
        # observation_id -> set[region_id]
        self.obs_to_regions: dict[str, set[str]] = {}
        # region_id -> set[candidate_id]
        self.region_to_candidates: dict[str, set[str]] = {}
        # candidate_id -> Candidate
        self.candidates: dict[str, Candidate] = {}
        # Invalidation flags
        self.dirty_regions: set[str] = set()
        self.residual_distributions: dict[str, np.ndarray] = {}

    def add_observation(
        self, obs: Observation, carve_free_space: bool = True
    ) -> set[str]:
        """Incorporate a new sensory observation into the evidence map.

        Returns the set of region IDs affected by this observation.
        Raises ValueError if obs.id already registered with a different asset_hash.
        """
        # F-009 / F-036: Duplicate / idempotent check BEFORE validation or mutation
        existing = self.observations.get(obs.id)
        if existing is not None:
            if existing.asset_hash != obs.asset_hash:
                raise ValueError(
                    f"Observation id={obs.id!r} already registered with asset_hash="
                    f"{existing.asset_hash!r}, rejecting re-ingest with {obs.asset_hash!r}"
                )
            # Idempotent: same id + same hash -> no metric/confidence change
            return set(self.obs_to_regions.get(obs.id, set()))

        source_samples = np.asarray(obs.samples)
        raw_samples = np.asarray(source_samples, dtype=np.float64)
        if raw_samples.size > 0:
            if raw_samples.ndim != 2 or raw_samples.shape[1] != 3:
                raise ValueError(f"INVALID_OBSERVATION_SHAPE: {raw_samples.shape}")
            if not np.isfinite(raw_samples).all():
                raise ValueError("NONFINITE_OBSERVATION_POINTS")
            if float(np.max(np.abs(raw_samples))) > self.max_coord_mm:
                raise ValueError(
                    f"OBSERVATION_COORDINATES_OUT_OF_RANGE_MM (max={float(np.max(np.abs(raw_samples))):.1f})"
                )

        cam_pos = obs.metadata.get("camera_position")
        if cam_pos is None:
            cam_pos = obs.metadata.get("sensor_origin")
        cam_arr: np.ndarray | None = None
        if cam_pos is not None:
            cam_arr = np.asarray(cam_pos, dtype=np.float64).reshape(-1)
            if cam_arr.shape != (3,) or not np.isfinite(cam_arr).all():
                raise ValueError("INVALID_SENSOR_CAMERA_POSITION")
            if float(np.max(np.abs(cam_arr))) > self.max_coord_mm:
                raise ValueError("SENSOR_CAMERA_POSITION_OUT_OF_RANGE_MM")

        normals = obs.normals
        if normals is not None:
            norm_arr = np.asarray(normals, dtype=np.float64)
            if raw_samples.size > 0 and norm_arr.shape != raw_samples.shape:
                raise ValueError(f"INVALID_NORMALS_SHAPE: {norm_arr.shape}")
            if not np.isfinite(norm_arr).all():
                normals = None
            else:
                normals = norm_arr

        # Validation succeeded: commit observation
        self.observations[obs.id] = obs
        self.revision += 1
        affected_regions: set[str] = set()

        pts = raw_samples
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0:
            return affected_regions

        # Adaptive spatial LOD decimation for massive point clouds (A-24)
        orig_count = len(pts)
        cov_arr: np.ndarray | None = None
        fallback_cov: float = 0.0
        if obs.covariance is not None:
            raw_cov = np.asarray(obs.covariance, dtype=np.float64)
            if raw_cov.ndim == 0:
                fallback_cov = (
                    max(0.0, float(raw_cov)) if math.isfinite(float(raw_cov)) else 0.0
                )
            elif raw_cov.ndim == 1 and len(raw_cov) == orig_count:
                cov_arr = np.where(
                    np.isfinite(raw_cov) & (raw_cov >= 0.0), raw_cov, 0.0
                )
            elif raw_cov.ndim == 2 and len(raw_cov) == orig_count:
                row_mean = np.mean(raw_cov, axis=1)
                cov_arr = np.where(
                    np.isfinite(row_mean) & (row_mean >= 0.0), row_mean, 0.0
                )

        if orig_count > 250_000:
            pts, normals = self._decimate_cloud_adaptive_lod(
                pts, normals, max_points=200_000
            )
            if cov_arr is not None and len(cov_arr) > 0:
                fallback_cov = float(np.mean(cov_arr))
                cov_arr = None
            obs.metadata["decimated_from"] = orig_count
            obs.metadata["lod_active"] = True

        is_measured_obs = obs.evidence_kind in _MEASURED_KINDS
        group_key = obs.correlation_group or obs.asset_hash or obs.id

        # 1. Integrate points into strictly separated measured / prior voxel layers
        vcoords = np.floor(pts * self.inv_voxel_size).astype(np.int32)
        should_carve = (
            carve_free_space
            and cam_arr is not None
            and obs.evidence_kind
            in (EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED)
            and bool(obs.sensor_calibration_id)
        )
        aggregates = None
        integrated = False
        if (
            len(pts) >= 16_384
            and is_measured_obs
            and normals is None
            and cov_arr is None
            and fallback_cov == 0.0
            and not should_carve
        ):
            if self.voxels:
                integrated = self._integrate_measured_update(obs, group_key, pts, vcoords)
            elif not self.regions:
                aggregates = voxel_welford_rust(pts, vcoords)

        if aggregates is not None:
            agg_coords, agg_means, agg_m2, agg_counts = aggregates
            for i, raw_coord in enumerate(agg_coords):
                coord = (int(raw_coord[0]), int(raw_coord[1]), int(raw_coord[2]))
                self._commit_measured_aggregate(
                    coord, obs, group_key, agg_means[i], int(agg_counts[i]), float(agg_m2[i]), 0.0
                )
            integrated = True

        integration_pts = pts[:0] if integrated else pts
        integration_vcoords = vcoords

        for i in range(len(integration_pts)):
            coord = (
                int(integration_vcoords[i, 0]),
                int(integration_vcoords[i, 1]),
                int(integration_vcoords[i, 2]),
            )
            existing_voxel = self.voxels.get(coord)
            if existing_voxel is None:
                if len(self.voxels) >= self.max_voxels:
                    self.dropped_new_voxels += 1
                    continue
                initial_state = (
                    VoxelState.OBSERVED_SURFACE
                    if is_measured_obs
                    else VoxelState.PRIOR_HYPOTHESIS
                )
                existing_voxel = EvidenceVoxel(coord=coord, state=initial_state)
                self.voxels[coord] = existing_voxel
            voxel = existing_voxel

            voxel.evidence_kinds.add(obs.evidence_kind)
            voxel.observation_ids.add(obs.id)
            voxel.source_observation_ids[obs.id] = obs.evidence_kind.value

            if is_measured_obs:
                if voxel.state == VoxelState.KNOWN_FREE_SPACE:
                    voxel.conflict_count += 1
                    voxel.observation_ids.add(f"CONFLICT:{obs.id}")
                    self.conflicts.append(
                        {
                            "coord": coord,
                            "obs_id": obs.id,
                            "reason": "MEASURED_SURFACE_IN_CARVED_FREE_SPACE",
                        }
                    )
                voxel.state = VoxelState.OBSERVED_SURFACE
                voxel.is_measured = True
                prev_n = voxel.point_count
                voxel.point_count = prev_n + 1
                delta = integration_pts[i] - voxel.mean_position
                voxel.mean_position = voxel.mean_position + delta / float(
                    voxel.point_count
                )
                if prev_n > 0:
                    delta2 = integration_pts[i] - voxel.mean_position
                    voxel.welford_m2 += float(np.dot(delta, delta2))
                pt_cov = float(cov_arr[i]) if cov_arr is not None else fallback_cov
                voxel.sensor_variance += (pt_cov - voxel.sensor_variance) / float(
                    voxel.point_count
                )
                pos_var = (
                    (voxel.welford_m2 / float(voxel.point_count)) if prev_n > 0 else 0.0
                )
                voxel.variance = pos_var + voxel.sensor_variance
                if normals is not None:
                    norm_i = normals[i]
                    norm_len = float(np.linalg.norm(norm_i))
                    if norm_len > 1e-4:
                        unit_norm = norm_i / norm_len
                        w_n = 1.0 / float(voxel.point_count)
                        voxel.mean_normal = (
                            voxel.mean_normal * (1.0 - w_n) + unit_norm * w_n
                        )

                # Measured confidence bounded by unique independent correlation groups (never copy count!)
                voxel.independent_groups.add(group_key)
                n_indep = len(voxel.independent_groups)
                base_weight = (
                    0.85
                    if obs.evidence_kind == EvidenceKind.MULTIVIEW_TRIANGULATED
                    else 1.0
                )
                var_penalty = 1.0 / (1.0 + 0.1 * max(0.0, voxel.variance))
                voxel.confidence = min(
                    1.0, (1.0 - (0.55**n_indep)) * base_weight * var_penalty
                )
            else:
                # Prior / Generative hypothesis NEVER promotes UNKNOWN -> OBSERVED_SURFACE
                # and NEVER increases measured confidence or overwrites KNOWN_FREE_SPACE.
                voxel.is_prior = True
                if voxel.state == VoxelState.KNOWN_FREE_SPACE:
                    voxel.conflict_count += 1
                    voxel.observation_ids.add(f"CONFLICT:{obs.id}")
                    self.conflicts.append(
                        {
                            "coord": coord,
                            "obs_id": obs.id,
                            "reason": "PRIOR_HYPOTHESIS_IN_FREE_SPACE",
                        }
                    )
                elif voxel.state == VoxelState.UNKNOWN:
                    voxel.state = VoxelState.PRIOR_HYPOTHESIS
                voxel.prior_point_count += 1
                w_p = 1.0 / float(voxel.prior_point_count)
                voxel.prior_mean_position = (
                    voxel.prior_mean_position * (1.0 - w_p) + integration_pts[i] * w_p
                )
                voxel.prior_confidence = (
                    min(0.75, voxel.prior_confidence + 0.05)
                    if voxel.prior_confidence < 0.75
                    else voxel.prior_confidence
                )

        # 2. Carve free space ONLY with calibrated metric ray provenance (F-010)
        if should_carve and cam_arr is not None:
            self._carve_sensor_rays(
                cam_arr, pts, obs.id, calibration_id=obs.sensor_calibration_id
            )

        # 3. Determine which existing regions overlap with new observation (only measured/triangulated expand/dirty measured surfaces cleanly)
        min_p = pts.min(axis=0)
        max_p = pts.max(axis=0)
        obs_bounds = (
            (float(min_p[0]), float(min_p[1]), float(min_p[2])),
            (float(max_p[0]), float(max_p[1]), float(max_p[2])),
        )

        for reg_id, region in self.regions.items():
            if self._boxes_intersect(region.bounds, obs_bounds):
                affected_regions.add(reg_id)
                self.dirty_regions.add(reg_id)
                if obs.id not in region.evidence_ids:
                    region.evidence_ids.append(obs.id)

        # Track in dependency graph
        if obs.id not in self.obs_to_regions:
            self.obs_to_regions[obs.id] = set()
        self.obs_to_regions[obs.id].update(affected_regions)

        # If no regions exist yet (and we have measured points), partition the map
        if not self.regions:
            self.partition_regions()
            affected_regions = set(self.regions.keys())
        elif is_measured_obs:
            # Refresh affected regions or spawn regions for points outside old bounds (F-033)
            if affected_regions:
                self.refresh_region_metrics(affected_regions)
            else:
                self._expand_regions_for_points(pts, obs.id, affected_regions)

        return affected_regions

    def _integrate_measured_update(
        self, obs: Observation, group_key: str, pts: np.ndarray, vcoords: np.ndarray
    ) -> bool:
        if not voxel_welford_update_available():
            return False

        coords, first, inverse = np.unique(
            vcoords, axis=0, return_index=True, return_inverse=True
        )
        # When most samples start a voxel, grouping adds work without
        # reducing the number of Python voxel updates enough to pay for it.
        if len(coords) * 2 > len(pts):
            return False

        keys: list[tuple[int, int, int]] = [(x, y, z) for x, y, z in coords.tolist()]
        statistics = np.zeros((len(keys), 5), dtype=np.float64)
        counts = np.zeros(len(keys), dtype=np.uintp)
        max_count = int(np.iinfo(np.uintp).max)
        for i, coord in enumerate(keys):
            voxel = self.voxels.get(coord)
            if voxel is None:
                continue
            if voxel.state == VoxelState.KNOWN_FREE_SPACE:
                # The sequential loop records conflicts in raw point order.
                return False
            if not 0 <= voxel.point_count <= max_count:
                return False
            statistics[i, :3] = voxel.mean_position
            statistics[i, 3:] = voxel.welford_m2, voxel.sensor_variance
            counts[i] = voxel.point_count

        if not voxel_welford_update_rust(
            np.ascontiguousarray(pts),
            np.ascontiguousarray(inverse, dtype=np.uintp),
            statistics,
            counts,
        ):
            return False

        # Apply groups by first appearance so capacity and insertion order
        # match the point-by-point path, regardless of coordinate order.
        for i in np.argsort(first):
            self._commit_measured_aggregate(
                keys[i], obs, group_key, statistics[i, :3], int(counts[i]),
                float(statistics[i, 3]), float(statistics[i, 4]),
            )
        return True

    def _commit_measured_aggregate(
        self,
        coord: tuple[int, int, int],
        obs: Observation,
        group_key: str,
        mean: np.ndarray,
        point_count: int,
        m2: float,
        sensor_variance: float,
    ) -> None:
        voxel = self.voxels.get(coord)
        if voxel is None:
            if len(self.voxels) >= self.max_voxels:
                self.dropped_new_voxels += point_count
                return
            voxel = EvidenceVoxel(coord=coord)
            self.voxels[coord] = voxel

        voxel.state = VoxelState.OBSERVED_SURFACE
        voxel.is_measured = True
        voxel.evidence_kinds.add(obs.evidence_kind)
        voxel.observation_ids.add(obs.id)
        voxel.source_observation_ids[obs.id] = obs.evidence_kind.value
        voxel.independent_groups.add(group_key)
        voxel.point_count = point_count
        voxel.mean_position = mean.copy()
        voxel.welford_m2 = m2
        voxel.sensor_variance = sensor_variance
        voxel.variance = (m2 / point_count if point_count > 1 else 0.0) + sensor_variance
        base_weight = 0.85 if obs.evidence_kind == EvidenceKind.MULTIVIEW_TRIANGULATED else 1.0
        var_penalty = 1.0 / (1.0 + 0.1 * max(0.0, voxel.variance))
        voxel.confidence = min(
            1.0, (1.0 - (0.55 ** len(voxel.independent_groups))) * base_weight * var_penalty
        )

    def _decimate_cloud_adaptive_lod(
        self,
        pts: np.ndarray,
        normals: np.ndarray | None,
        max_points: int = 200_000,
    ) -> tuple[np.ndarray, np.ndarray | None]:
        """Perform fast, streaming spatial voxel grid LOD decimation to bound memory (§A-24)."""
        n = len(pts)
        if n <= max_points:
            return pts, normals

        # Fast voxel coordinate quantization
        vcoords = np.floor(pts * self.inv_voxel_size).astype(np.int32)
        unique_indices = unique_voxel_first_indices(vcoords)

        if len(unique_indices) > max_points:
            stride = int(math.ceil(len(unique_indices) / max_points))
            unique_indices = unique_indices[::stride]

        sampled_pts = pts[unique_indices]
        sampled_normals = normals[unique_indices] if normals is not None else None
        return sampled_pts, sampled_normals

    def _carve_sensor_rays(
        self,
        sensor_origin: np.ndarray,
        surface_pts: np.ndarray,
        obs_id: str,
        calibration_id: str | None = None,
    ) -> None:
        """Ray-carve known free space without skipping voxels, recording conflicts & bounds (F-010, F-038, F-039)."""
        n_pts = len(surface_pts)
        step = max(1, n_pts // 500)
        sampled_pts = surface_pts[::step]

        origin = sensor_origin

        # Native ray kernels use float32; preserve the Python result when that cast
        # would move a measured point or calibrated sensor origin.
        native_rays = None
        if _is_exactly_representable_as_float32(sampled_pts) and (
            _is_exactly_representable_as_float32(origin)
        ):
            native_rays = sensor_ray_voxels_rust(
                sampled_pts, origin, self.voxel_size_mm, self.inv_voxel_size
            )
            if native_rays is None:
                native_rays = sensor_ray_voxels_cuda(
                    sampled_pts, origin, self.voxel_size_mm, self.inv_voxel_size
                )
        if native_rays is None:
            ray_groups = (
                _python_sensor_ray_coords(
                    pt, origin, self.voxel_size_mm, self.inv_voxel_size
                )
                for pt in sampled_pts
            )
        else:
            coords, counts = native_rays
            ray_groups = (
                coords[i, : int(count)] for i, count in enumerate(counts)
            )

        for ray_coords in ray_groups:
            for raw_coord in ray_coords:
                coord = (
                    int(raw_coord[0]),
                    int(raw_coord[1]),
                    int(raw_coord[2]),
                )
                voxel = self.voxels.get(coord)
                if voxel is None:
                    if len(self.voxels) < self.max_voxels:
                        vx = EvidenceVoxel(
                            coord=coord, state=VoxelState.KNOWN_FREE_SPACE
                        )
                        vx.carved_by_obs_ids.add(obs_id)
                        self.voxels[coord] = vx
                elif voxel.state == VoxelState.UNKNOWN:
                    voxel.state = VoxelState.KNOWN_FREE_SPACE
                    voxel.carved_by_obs_ids.add(obs_id)
                elif voxel.state == VoxelState.PRIOR_HYPOTHESIS:
                    voxel.state = VoxelState.KNOWN_FREE_SPACE
                    voxel.carved_by_obs_ids.add(obs_id)
                    voxel.conflict_count += 1
                    voxel.observation_ids.add(f"CONFLICT:{obs_id}")
                    self.conflicts.append(
                        {
                            "coord": coord,
                            "obs_id": obs_id,
                            "calibration_id": calibration_id,
                            "reason": "FREE_SPACE_RAY_DISPROVES_PRIOR",
                        }
                    )
                elif voxel.state == VoxelState.OBSERVED_SURFACE:
                    # Calibrated rays stop at the first measured surface.
                    voxel.conflict_count += 1
                    voxel.observation_ids.add(f"CONFLICT:{obs_id}")
                    self.conflicts.append(
                        {
                            "coord": coord,
                            "obs_id": obs_id,
                            "calibration_id": calibration_id,
                            "reason": "FREE_SPACE_RAY_INTERSECTS_SURFACE",
                        }
                    )
                    break

    def partition_regions(
        self, target_region_size_mm: float = 25.0, max_regions: int = 512
    ) -> list[Region]:
        """Sparse O(N) grouping of observed surface voxels into bounded functional/geometric regions (F-038)."""
        surface_voxels = [
            v for v in self.voxels.values() if v.state == VoxelState.OBSERVED_SURFACE
        ]
        if not surface_voxels:
            return []

        pts = np.array([v.mean_position for v in surface_voxels], dtype=np.float64)
        min_b = pts.min(axis=0)
        max_b = pts.max(axis=0)
        extent = np.maximum(max_b - min_b, self.voxel_size_mm)

        # Auto-expand step size if object is huge to keep region count bounded
        est_cells = max(
            1.0,
            (extent[0] / target_region_size_mm)
            * (extent[1] / target_region_size_mm)
            * (extent[2] / target_region_size_mm),
        )
        scale_up = max(1.0, (est_cells / float(max_regions)) ** (1.0 / 3.0))
        step = max(float(target_region_size_mm) * scale_up, self.voxel_size_mm)

        cell_coords = np.floor((pts - min_b) / step).astype(np.int64)
        cell_bins: dict[tuple[int, int, int], list[int]] = {}
        for idx, c in enumerate(cell_coords):
            key = (int(c[0]), int(c[1]), int(c[2]))
            cell_bins.setdefault(key, []).append(idx)

        new_regions: dict[str, Region] = {}
        # Deterministic ordering; sort largest clusters first if capped
        sorted_items = sorted(cell_bins.items(), key=lambda kv: (-len(kv[1]), kv[0]))[
            :max_regions
        ]

        for (ix, iy, iz), voxel_indices in sorted_items:
            if len(voxel_indices) < 5:
                continue

            idx_arr = np.asarray(voxel_indices, dtype=np.int64)
            cell_pts = pts[idx_arr]
            reg_min = min_b + np.array(
                [ix * step, iy * step, iz * step], dtype=np.float64
            )
            reg_max = reg_min + np.array([step, step, step], dtype=np.float64)
            reg_id = f"reg_{ix}_{iy}_{iz}"

            cell_normals = np.array(
                [surface_voxels[int(i)].mean_normal for i in idx_arr], dtype=np.float64
            )
            norm_lengths = np.linalg.norm(cell_normals, axis=1)
            valid_normals = cell_normals[norm_lengths > 1e-3]

            flags: set[str] = set()
            if len(valid_normals) > 5:
                norm_cov = np.cov(valid_normals.T)
                normal_eigenvalues = np.linalg.eigvalsh(norm_cov)
                curvature = float(
                    normal_eigenvalues[0] / (np.sum(normal_eigenvalues) + 1e-6)
                )
                if curvature < 0.05:
                    flags.add("FLAT")
                elif curvature > 0.2:
                    flags.add("HIGH_CURVATURE")
            elif len(cell_pts) >= 5:
                pt_cov = np.cov(cell_pts.T)
                point_eigenvalues = np.linalg.eigvalsh(pt_cov)
                curv = float(
                    point_eigenvalues[0] / (np.sum(point_eigenvalues) + 1e-6)
                )
                if curv < 0.05:
                    flags.add("FLAT")
                elif curv > 0.10:
                    flags.add("HIGH_CURVATURE")

            cell_volume = max(1.0, float(step * step * step))
            density = float(len(cell_pts) / cell_volume)

            obs_ids: set[str] = set()
            for idx in idx_arr:
                obs_ids.update(surface_voxels[int(idx)].observation_ids)
                surface_voxels[int(idx)].region_id = reg_id

            bounds = (
                (float(reg_min[0]), float(reg_min[1]), float(reg_min[2])),
                (float(reg_max[0]), float(reg_max[1]), float(reg_max[2])),
            )

            norm_var = float(
                np.mean([surface_voxels[int(i)].variance for i in idx_arr])
            )
            noise_est = float(
                min(1.0, math.sqrt(max(0.0, norm_var)) / max(self.voxel_size_mm, 1e-3))
            )
            obs_ratio = float(
                min(
                    1.0,
                    sum(1 for i in idx_arr if surface_voxels[int(i)].is_measured)
                    / 50.0,
                )
            )
            uncert = float(
                min(1.0, max(0.02, (1.0 - obs_ratio) * 0.7 + noise_est * 0.3))
            )

            region = Region(
                id=reg_id,
                bounds=bounds,
                observability=obs_ratio,
                evidence_ids=sorted(list(obs_ids)),
                criticality=0.5,
                noise_level=noise_est,
                point_density=density,
                flags=flags,
                uncertainty=uncert,
            )
            new_regions[reg_id] = region

        self.regions = new_regions
        self.dirty_regions = set(new_regions.keys())
        return list(new_regions.values())

    def refresh_region_metrics(self, region_ids: Iterable[str] | None = None) -> None:
        """Incrementally recompute noise, density, observability, and uncertainty for regions (F-033, F-035)."""
        targets = (
            list(region_ids) if region_ids is not None else list(self.regions.keys())
        )
        surface_voxels = [
            v for v in self.voxels.values() if v.state == VoxelState.OBSERVED_SURFACE
        ]
        if not surface_voxels:
            return
        pts = np.array([v.mean_position for v in surface_voxels], dtype=np.float64)
        for rid in targets:
            reg = self.regions.get(rid)
            if reg is None:
                continue
            min_b, max_b = reg.bounds
            mask = (
                (pts[:, 0] >= min_b[0])
                & (pts[:, 0] <= max_b[0])
                & (pts[:, 1] >= min_b[1])
                & (pts[:, 1] <= max_b[1])
                & (pts[:, 2] >= min_b[2])
                & (pts[:, 2] <= max_b[2])
            )
            indices = np.where(mask)[0]
            if len(indices) == 0:
                continue
            ext = np.maximum(np.array(max_b) - np.array(min_b), self.voxel_size_mm)
            vol = max(1.0, float(ext[0] * ext[1] * ext[2]))
            reg.point_density = float(len(indices) / vol)
            mean_var = float(np.mean([surface_voxels[i].variance for i in indices]))
            reg.noise_level = float(
                min(1.0, math.sqrt(max(0.0, mean_var)) / max(self.voxel_size_mm, 1e-3))
            )
            reg.observability = float(min(1.0, len(indices) / 50.0))
            reg.uncertainty = float(
                min(
                    1.0,
                    max(0.02, (1.0 - reg.observability) * 0.7 + reg.noise_level * 0.3),
                )
            )

    def _expand_regions_for_points(
        self, pts: np.ndarray, obs_id: str, affected_out: set[str]
    ) -> None:
        """Create new regions for measured observations landing outside existing bounds (F-033)."""
        if len(pts) < 5:
            return
        min_b = pts.min(axis=0)
        max_b = pts.max(axis=0)
        new_id = f"reg_ext_{len(self.regions)}"
        ext = np.maximum(max_b - min_b, self.voxel_size_mm)
        vol = max(1.0, float(ext[0] * ext[1] * ext[2]))
        dens = float(len(pts) / vol)
        obs_r = float(min(1.0, len(pts) / 50.0))
        reg = Region(
            id=new_id,
            bounds=(
                (float(min_b[0]), float(min_b[1]), float(min_b[2])),
                (float(max_b[0]), float(max_b[1]), float(max_b[2])),
            ),
            observability=obs_r,
            evidence_ids=[obs_id],
            point_density=dens,
            uncertainty=max(0.05, 1.0 - obs_r),
        )
        self.regions[new_id] = reg
        self.dirty_regions.add(new_id)
        affected_out.add(new_id)

    def register_candidate(self, candidate: Candidate) -> None:
        """Register a candidate in the dependency graph."""
        self.candidates[candidate.id] = candidate
        for reg_id in candidate.region_ids:
            if reg_id not in self.region_to_candidates:
                self.region_to_candidates[reg_id] = set()
            self.region_to_candidates[reg_id].add(candidate.id)

    def update_observation_pose_or_calibration(
        self,
        obs_id: str,
        new_transform_revision: int | None = None,
        new_calibration_id: str | None = None,
        new_samples: np.ndarray | None = None,
    ) -> set[str]:
        """Update pose/calibration for an observation and invalidate affected candidates (F-077)."""
        obs = self.observations.get(obs_id)
        if obs is None:
            raise KeyError(f"OBSERVATION_NOT_FOUND: {obs_id}")

        obs.transform_revision = (
            new_transform_revision
            if new_transform_revision is not None
            else (obs.transform_revision + 1)
        )
        if new_calibration_id is not None:
            obs.sensor_calibration_id = new_calibration_id
        if new_samples is not None:
            obs.samples = new_samples

        affected_regs = self.obs_to_regions.get(obs_id, set())

        invalidated_candidates: set[str] = set()
        for cand in self.candidates.values():
            needs_invalidation = (
                obs_id in cand.source_lineage
                or obs_id in cand.evidence_ids
                or any(r in cand.region_ids for r in affected_regs)
            )
            if needs_invalidation:
                cand.export_approved = False
                cand.validation_status = "REVIEW_REQUIRED"
                cand.validation_report_id = None
                cand.metadata["lineage_invalidated_by"] = obs_id
                invalidated_candidates.add(cand.id)

        previous_revision = self.revision
        observations = list(self.observations.values())
        candidates = list(self.candidates.values())
        EvidenceMap.__init__(self, self.voxel_size_mm, self.max_voxels, self.max_coord_mm)
        for observation in observations:
            self.add_observation(observation)
        self.revision = previous_revision + 1
        for candidate in candidates:
            self.register_candidate(candidate)

        return invalidated_candidates

    def get_invalidated_candidates(self) -> set[str]:
        """Return candidate IDs that depend on currently dirty regions."""
        invalidated: set[str] = set()
        for reg_id in self.dirty_regions:
            cand_ids = self.region_to_candidates.get(reg_id, set())
            invalidated.update(cand_ids)
        return invalidated

    def clear_dirty(self, region_ids: Iterable[str] | None = None) -> None:
        """Clear dirty flags for regions once recomputed."""
        if region_ids is None:
            self.dirty_regions.clear()
        else:
            for rid in region_ids:
                self.dirty_regions.discard(rid)

    def get_surface_cloud(self, region_ids: list[str] | None = None) -> np.ndarray:
        """Extract ONLY verified measured surface point coordinates (never prior/generative hypotheses)."""
        if region_ids is not None:
            target_set = set(region_ids)
            pts = [
                v.mean_position
                for v in self.voxels.values()
                if v.state == VoxelState.OBSERVED_SURFACE
                and v.is_measured
                and v.region_id in target_set
            ]
        else:
            pts = [
                v.mean_position
                for v in self.voxels.values()
                if v.state == VoxelState.OBSERVED_SURFACE and v.is_measured
            ]

        if not pts:
            return np.zeros((0, 3), dtype=np.float64)
        return np.array(pts, dtype=np.float64)

    def get_prior_cloud(self, region_ids: list[str] | None = None) -> np.ndarray:
        """Extract separate prior / generative hypothesis points without mixing into observed surface."""
        pts = [
            v.prior_mean_position
            for v in self.voxels.values()
            if v.prior_point_count > 0
            and (region_ids is None or v.region_id in region_ids)
        ]
        if not pts:
            return np.zeros((0, 3), dtype=np.float64)
        return np.array(pts, dtype=np.float64)

    def evaluate_free_space_violations(self, candidate_points: np.ndarray) -> float:
        """Evaluate penalty for geometry intruding into known free space."""
        if len(candidate_points) == 0:
            return 0.0

        vcoords = np.floor(candidate_points * self.inv_voxel_size).astype(np.int32)
        violations = 0
        for i in range(len(vcoords)):
            coord = (int(vcoords[i, 0]), int(vcoords[i, 1]), int(vcoords[i, 2]))
            voxel = self.voxels.get(coord)
            if voxel is not None and voxel.state == VoxelState.KNOWN_FREE_SPACE:
                violations += 1

        return float(violations / len(candidate_points))

    @staticmethod
    def _boxes_intersect(
        b1: tuple[tuple[float, float, float], tuple[float, float, float]],
        b2: tuple[tuple[float, float, float], tuple[float, float, float]],
    ) -> bool:
        """Check if two axis-aligned bounding boxes intersect."""
        (min1, max1) = b1
        (min2, max2) = b2
        for i in range(3):
            if min1[i] > max2[i] or max1[i] < min2[i]:
                return False
        return True
