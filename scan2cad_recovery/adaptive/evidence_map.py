"""Unified 3D spatial evidence map, region manager, and dependency graph."""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any, Iterable
import numpy as np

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


@dataclass
class EvidenceVoxel:
    """Micro-volume element holding fused multi-sensory evidence."""
    coord: tuple[int, int, int]
    state: int = VoxelState.UNKNOWN
    point_count: int = 0
    confidence: float = 0.0
    mean_position: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=np.float32))
    mean_normal: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=np.float32))
    variance: float = 0.0
    observation_ids: set[str] = field(default_factory=set)
    region_id: str | None = None


class EvidenceMap:
    """Unified multi-modal spatial evidence map conforming to spec §3 A-01, A-02."""

    def __init__(self, voxel_size_mm: float = 2.0, max_voxels: int = 250_000) -> None:
        self.voxel_size_mm = float(voxel_size_mm)
        self.inv_voxel_size = 1.0 / self.voxel_size_mm
        self.max_voxels = max_voxels
        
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

    def add_observation(self, obs: Observation, carve_free_space: bool = True) -> set[str]:
        """Incorporate a new sensory observation into the evidence map.
        
        Returns the set of region IDs affected by this observation.
        """
        self.observations[obs.id] = obs
        affected_regions: set[str] = set()
        
        pts = np.asarray(obs.samples, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0:
            return affected_regions
            
        normals = obs.normals
        if normals is not None and (normals.shape != pts.shape or not np.isfinite(normals).all()):
            normals = None

        # Adaptive spatial LOD decimation for massive point clouds (A-24)
        orig_count = len(pts)
        if orig_count > 250_000:
            pts, normals = self._decimate_cloud_adaptive_lod(pts, normals, max_points=200_000)
            obs.metadata["decimated_from"] = orig_count
            obs.metadata["lod_active"] = True

        # 1. Integrate surface points into voxel grid
        vcoords = np.floor(pts * self.inv_voxel_size).astype(np.int32)
        for i in range(len(pts)):
            if len(self.voxels) >= self.max_voxels:
                break
            coord = (int(vcoords[i, 0]), int(vcoords[i, 1]), int(vcoords[i, 2]))
            voxel = self.voxels.get(coord)
            if voxel is None:
                voxel = EvidenceVoxel(coord=coord, state=VoxelState.OBSERVED_SURFACE)
                self.voxels[coord] = voxel
                
            voxel.state = VoxelState.OBSERVED_SURFACE
            voxel.observation_ids.add(obs.id)
            voxel.point_count += 1
            # Running average of position
            weight = 1.0 / voxel.point_count
            voxel.mean_position = voxel.mean_position * (1.0 - weight) + pts[i] * weight
            if normals is not None:
                norm_i = normals[i]
                norm_len = float(np.linalg.norm(norm_i))
                if norm_len > 1e-4:
                    unit_norm = norm_i / norm_len
                    voxel.mean_normal = voxel.mean_normal * (1.0 - weight) + unit_norm * weight
            
            # Confidence based on evidence kind and point count
            base_conf = 1.0 if obs.evidence_kind in (EvidenceKind.RAW_MEASURED, EvidenceKind.REGISTERED_MEASURED) else 0.7
            voxel.confidence = min(1.0, voxel.confidence + base_conf * 0.1)

        # 2. Carve free space if camera/sensor center is specified in observation metadata
        cam_pos = obs.metadata.get("camera_position") or obs.metadata.get("sensor_origin")
        if carve_free_space and cam_pos is not None:
            self._carve_sensor_rays(np.asarray(cam_pos, dtype=np.float32), pts, obs.id)

        # 3. Determine which existing regions overlap with new observation
        min_p = pts.min(axis=0)
        max_p = pts.max(axis=0)
        obs_bounds = ((float(min_p[0]), float(min_p[1]), float(min_p[2])),
                      (float(max_p[0]), float(max_p[1]), float(max_p[2])))
        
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
        
        # If no regions exist yet, partition the map
        if not self.regions:
            self.partition_regions()
            affected_regions = set(self.regions.keys())
            
        return affected_regions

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
        _, unique_indices = np.unique(vcoords, axis=0, return_index=True)

        if len(unique_indices) > max_points:
            stride = int(math.ceil(len(unique_indices) / max_points))
            unique_indices = unique_indices[::stride]

        sampled_pts = pts[unique_indices]
        sampled_normals = normals[unique_indices] if normals is not None else None
        return sampled_pts, sampled_normals

    def _carve_sensor_rays(self, sensor_origin: np.ndarray, surface_pts: np.ndarray, obs_id: str) -> None:
        """Ray-carve known free space between sensor origin and observed surface points."""
        # Sample subset of rays to keep carving bounded and efficient
        n_pts = len(surface_pts)
        step = max(1, n_pts // 500)
        sampled_pts = surface_pts[::step]
        
        origin = sensor_origin.astype(np.float32)
        for pt in sampled_pts:
            direction = pt - origin
            dist = float(np.linalg.norm(direction))
            if dist < self.voxel_size_mm * 2.0:
                continue
                
            unit_dir = direction / dist
            # Step along the ray up to slightly before the surface (leaving a safety margin)
            max_t = dist - (self.voxel_size_mm * 1.5)
            if max_t <= 0:
                continue
                
            ray_step = self.voxel_size_mm * 2.0
            cur_t = self.voxel_size_mm
            while cur_t < max_t:
                sample_p = origin + unit_dir * cur_t
                coord = (int(math.floor(sample_p[0] * self.inv_voxel_size)),
                         int(math.floor(sample_p[1] * self.inv_voxel_size)),
                         int(math.floor(sample_p[2] * self.inv_voxel_size)))
                
                voxel = self.voxels.get(coord)
                if voxel is None:
                    if len(self.voxels) < self.max_voxels:
                        self.voxels[coord] = EvidenceVoxel(coord=coord, state=VoxelState.KNOWN_FREE_SPACE)
                elif voxel.state == VoxelState.UNKNOWN:
                    voxel.state = VoxelState.KNOWN_FREE_SPACE
                    
                cur_t += ray_step

    def partition_regions(self, target_region_size_mm: float = 25.0) -> list[Region]:
        """Partition the voxel evidence space into cohesive functional/geometric regions."""
        surface_voxels = [v for v in self.voxels.values() if v.state == VoxelState.OBSERVED_SURFACE]
        if not surface_voxels:
            return []
            
        pts = np.array([v.mean_position for v in surface_voxels], dtype=np.float32)
        min_b = pts.min(axis=0)
        max_b = pts.max(axis=0)
        extent = max_b - min_b
        
        # Grid dimensions for region partition
        nx = max(1, int(math.ceil(extent[0] / target_region_size_mm)))
        ny = max(1, int(math.ceil(extent[1] / target_region_size_mm)))
        nz = max(1, int(math.ceil(extent[2] / target_region_size_mm)))
        
        step_x = max(extent[0] / nx, self.voxel_size_mm)
        step_y = max(extent[1] / ny, self.voxel_size_mm)
        step_z = max(extent[2] / nz, self.voxel_size_mm)
        
        new_regions: dict[str, Region] = {}
        for ix in range(nx):
            for iy in range(ny):
                for iz in range(nz):
                    reg_min = min_b + np.array([ix * step_x, iy * step_y, iz * step_z], dtype=np.float32)
                    reg_max = reg_min + np.array([step_x, step_y, step_z], dtype=np.float32)
                    
                    # Find voxels in this cell
                    mask = (
                        (pts[:, 0] >= reg_min[0]) & (pts[:, 0] <= reg_max[0]) &
                        (pts[:, 1] >= reg_min[1]) & (pts[:, 1] <= reg_max[1]) &
                        (pts[:, 2] >= reg_min[2]) & (pts[:, 2] <= reg_max[2])
                    )
                    cell_pts = pts[mask]
                    if len(cell_pts) < 5:
                        continue
                        
                    reg_id = f"reg_{ix}_{iy}_{iz}"
                    
                    # Compute region geometric properties
                    # Normal variation / curvature
                    cell_normals = np.array([surface_voxels[idx].mean_normal for idx in np.where(mask)[0]], dtype=np.float32)
                    norm_lengths = np.linalg.norm(cell_normals, axis=1)
                    valid_normals = cell_normals[norm_lengths > 1e-3]
                    
                    flags: set[str] = set()
                    if len(valid_normals) > 5:
                        norm_cov = np.cov(valid_normals.T)
                        eigvals = np.linalg.eigvalsh(norm_cov)
                        curvature = float(eigvals[0] / (np.sum(eigvals) + 1e-6))
                        if curvature < 0.05:
                            flags.add("FLAT")
                        elif curvature > 0.2:
                            flags.add("HIGH_CURVATURE")
                    elif len(cell_pts) >= 5:
                        # Fallback: PCA on point positions for surface variation
                        pt_cov = np.cov(cell_pts.T)
                        eigvals = np.linalg.eigvalsh(pt_cov)
                        curv = float(eigvals[0] / (np.sum(eigvals) + 1e-6))
                        if curv < 0.05:
                            flags.add("FLAT")
                        elif curv > 0.10:
                            flags.add("HIGH_CURVATURE")
                            
                    # Point density
                    cell_volume = max(1.0, float(step_x * step_y * step_z))
                    density = float(len(cell_pts) / cell_volume)
                    
                    # Gather observation IDs
                    obs_ids: set[str] = set()
                    for idx in np.where(mask)[0]:
                        obs_ids.update(surface_voxels[idx].observation_ids)
                        surface_voxels[idx].region_id = reg_id
                        
                    bounds = ((float(reg_min[0]), float(reg_min[1]), float(reg_min[2])),
                              (float(reg_max[0]), float(reg_max[1]), float(reg_max[2])))
                              
                    region = Region(
                        id=reg_id,
                        bounds=bounds,
                        observability=min(1.0, len(cell_pts) / 50.0),
                        evidence_ids=sorted(list(obs_ids)),
                        criticality=0.5,
                        noise_level=0.1,
                        point_density=density,
                        flags=flags,
                        uncertainty=max(0.05, 1.0 - min(1.0, len(cell_pts) / 100.0)),
                    )
                    new_regions[reg_id] = region
                    
        self.regions = new_regions
        self.dirty_regions = set(new_regions.keys())
        return list(new_regions.values())

    def register_candidate(self, candidate: Candidate) -> None:
        """Register a candidate in the dependency graph."""
        self.candidates[candidate.id] = candidate
        for reg_id in candidate.region_ids:
            if reg_id not in self.region_to_candidates:
                self.region_to_candidates[reg_id] = set()
            self.region_to_candidates[reg_id].add(candidate.id)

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
        """Extract array of surface point coordinates, optionally filtered by regions."""
        if region_ids is not None:
            target_set = set(region_ids)
            pts = [v.mean_position for v in self.voxels.values()
                   if v.state == VoxelState.OBSERVED_SURFACE and v.region_id in target_set]
        else:
            pts = [v.mean_position for v in self.voxels.values() if v.state == VoxelState.OBSERVED_SURFACE]
            
        if not pts:
            return np.zeros((0, 3), dtype=np.float32)
        return np.array(pts, dtype=np.float32)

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
    def _boxes_intersect(b1: tuple[tuple[float, float, float], tuple[float, float, float]],
                         b2: tuple[tuple[float, float, float], tuple[float, float, float]]) -> bool:
        """Check if two axis-aligned bounding boxes intersect."""
        (min1, max1) = b1
        (min2, max2) = b2
        for i in range(3):
            if min1[i] > max2[i] or max1[i] < min2[i]:
                return False
        return True
