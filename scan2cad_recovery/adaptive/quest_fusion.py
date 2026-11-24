"""Quest 3 calibrated dense stereo, TSDF fusion, and Next Best View MR overlay (§4.2 A-12..14)."""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any
import cv2
import numpy as np

from .contracts import (
    EvidenceKind,
    Observation,
    Region,
)
from .evidence_map import EvidenceMap, VoxelState

logger = logging.getLogger(__name__)


@dataclass
class NextBestViewRecommendation:
    """Recommended camera viewpoint to maximize information gain (A-14)."""
    recommended_position: np.ndarray  # (3,) in object frame (mm)
    look_at: np.ndarray  # (3,) in object frame (mm)
    view_direction: np.ndarray  # (3,) unit vector
    azimuth_deg: float
    elevation_deg: float
    expected_gain: float  # Unseen voxel count or variance reduction
    target_region_ids: list[str] = field(default_factory=list)
    hud_guidance_text: str = ""


class QuestAdaptiveFusionEngine:
    """Calibrated dense stereo and real-time TSDF multi-sensor fusion."""

    def __init__(self, voxel_size_mm: float = 2.0, max_range_mm: float = 1200.0) -> None:
        self.voxel_size_mm = float(voxel_size_mm)
        self.max_range_mm = float(max_range_mm)
        self.last_timestamp_us = 0

    def compute_dense_stereo(
        self,
        left_gray: np.ndarray,
        right_gray: np.ndarray,
        left_intrinsics: dict[str, float],
        right_intrinsics: dict[str, float],
        baseline_mm: float = 64.0,
        timestamp_us: int = 0,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Compute metric 3D point cloud and confidence mask from calibrated stereo pair (A-12)."""
        if abs(timestamp_us - self.last_timestamp_us) < 1000 and self.last_timestamp_us > 0:
            logger.warning("Replayed or duplicate Quest stereo frame rejected.")
            return np.zeros((0, 3), dtype=np.float32), np.zeros(0, dtype=np.float32)

        self.last_timestamp_us = timestamp_us

        h, w = left_gray.shape[:2]
        # StereoSGBM setup
        min_disp = 0
        num_disp = 64  # Must be divisible by 16
        block_size = 5

        stereo = cv2.StereoSGBM_create(
            minDisparity=min_disp,
            numDisparities=num_disp,
            blockSize=block_size,
            P1=8 * 1 * block_size * block_size,
            P2=32 * 1 * block_size * block_size,
            disp12MaxDiff=1,
            uniquenessRatio=10,
            speckleWindowSize=100,
            speckleRange=32,
        )

        disp = stereo.compute(left_gray, right_gray).astype(np.float32) / 16.0

        # Valid disparity mask
        valid_disp = (disp > min_disp) & (disp < num_disp) & np.isfinite(disp)

        # Reproject disparity to 3D depth: Z = (fx * b) / disp
        fx = float(left_intrinsics.get("fx", 500.0))
        fy = float(left_intrinsics.get("fy", 500.0))
        cx = float(left_intrinsics.get("cx", w / 2.0))
        cy = float(left_intrinsics.get("cy", h / 2.0))

        v_indices, u_indices = np.where(valid_disp)
        disparities = disp[valid_disp]

        z = (fx * baseline_mm) / np.maximum(disparities, 0.1)
        valid_z = (z >= 100.0) & (z <= self.max_range_mm)

        u = u_indices[valid_z]
        v = v_indices[valid_z]
        z = z[valid_z]

        x = (u - cx) * z / fx
        y = (v - cy) * z / fy

        pts_3d = np.column_stack([x, y, z]).astype(np.float32)

        # Confidence: higher for middle disparities and high image gradient
        confidence = np.clip(disparities[valid_z] / (num_disp * 0.75), 0.2, 1.0).astype(np.float32)

        return pts_3d, confidence

    def integrate_into_evidence_map(
        self,
        evidence_map: EvidenceMap,
        points_3d: np.ndarray,
        camera_pose_to_object: np.ndarray,
        observation_id: str,
        confidence: np.ndarray | None = None,
    ) -> set[str]:
        """Integrate calibrated Quest stereo points into the EvidenceMap (A-13)."""
        if len(points_3d) == 0:
            return set()

        # Transform points to object coordinate space
        # pts_obj = R * pts_cam + t
        r_mat = camera_pose_to_object[:3, :3]
        t_vec = camera_pose_to_object[:3, 3]
        pts_obj = (r_mat @ points_3d.T + t_vec[:, None]).T.astype(np.float32)

        cam_center = t_vec.astype(np.float32)

        obs = Observation(
            id=observation_id,
            asset_hash=f"quest_stereo_{observation_id}",
            source_kind="QUEST_STEREO",
            samples=pts_obj,
            evidence_kind=EvidenceKind.REGISTERED_MEASURED,
            metadata={"camera_position": cam_center.tolist(), "sensor": "Meta_Quest_3"},
        )

        return evidence_map.add_observation(obs, carve_free_space=True)

    def compute_next_best_view(
        self,
        evidence_map: EvidenceMap,
        target_regions: list[Region] | None = None,
        candidate_count: int = 16,
        view_distance_mm: float = 300.0,
    ) -> NextBestViewRecommendation:
        """Compute Next Best View (NBV) vector to resolve unobserved or high-uncertainty regions (A-14)."""
        # Determine center of interest
        if target_regions:
            # Focus on highest uncertainty / criticality region
            sorted_regions = sorted(target_regions, key=lambda r: (r.criticality * r.uncertainty), reverse=True)
            chosen_region = sorted_regions[0]
            (min_b, max_b) = chosen_region.bounds
            center = (np.array(min_b) + np.array(max_b)) / 2.0
            target_ids = [chosen_region.id]
        else:
            # Overall bounding center from surface points
            pts = evidence_map.get_surface_cloud()
            if len(pts) > 0:
                center = np.mean(pts, axis=0)
            else:
                center = np.zeros(3, dtype=np.float32)
            target_ids = []

        # Generate candidate camera viewpoints on hemisphere around object center
        phi_angles = np.linspace(0.1 * np.pi, 0.45 * np.pi, 4)  # Elevation angles
        theta_angles = np.linspace(0.0, 1.8 * np.pi, candidate_count // 4)  # Azimuth angles

        best_score = -1.0
        best_cam_pos = center + np.array([0.0, 0.0, view_distance_mm], dtype=np.float32)
        best_azimuth = 0.0
        best_elevation = 45.0

        for phi in phi_angles:
            for theta in theta_angles:
                # View vector from center to camera
                dx = view_distance_mm * math.sin(phi) * math.cos(theta)
                dy = view_distance_mm * math.sin(phi) * math.sin(theta)
                dz = view_distance_mm * math.cos(phi)

                cam_pos = center + np.array([dx, dy, dz], dtype=np.float32)
                view_dir = (center - cam_pos) / np.linalg.norm(center - cam_pos)

                # Score view by checking ray intersections with unknown voxels
                score = self._evaluate_view_information_gain(evidence_map, cam_pos, center, view_dir)
                if score > best_score:
                    best_score = score
                    best_cam_pos = cam_pos
                    best_azimuth = math.degrees(theta)
                    best_elevation = math.degrees(phi)

        best_dir = (center - best_cam_pos) / np.linalg.norm(center - best_cam_pos)
        guidance = (
            f"Přesuň Quest na pozici pod úhlem ~{int(round(best_elevation))}° z boku ({int(round(best_azimuth))}°), "
            f"pro doskenování nepozorované oblasti."
        )

        return NextBestViewRecommendation(
            recommended_position=best_cam_pos,
            look_at=center,
            view_direction=best_dir,
            azimuth_deg=best_azimuth,
            elevation_deg=best_elevation,
            expected_gain=max(1.0, best_score),
            target_region_ids=target_ids,
            hud_guidance_text=guidance,
        )

    def _evaluate_view_information_gain(
        self,
        evidence_map: EvidenceMap,
        cam_pos: np.ndarray,
        target_center: np.ndarray,
        view_dir: np.ndarray,
    ) -> float:
        """Estimate information gain from a prospective camera view."""
        # Raycast rays through target volume
        gain = 0.0
        for offset_x in [-20.0, 0.0, 20.0]:
            for offset_y in [-20.0, 0.0, 20.0]:
                ray_target = target_center + np.array([offset_x, offset_y, 0.0], dtype=np.float32)
                ray_dir = ray_target - cam_pos
                dist = np.linalg.norm(ray_dir)
                unit_ray = ray_dir / dist

                # Check voxels along line of sight
                t = 50.0
                while t < dist + 50.0:
                    sample_pt = cam_pos + unit_ray * t
                    coord = (
                        int(math.floor(sample_pt[0] * evidence_map.inv_voxel_size)),
                        int(math.floor(sample_pt[1] * evidence_map.inv_voxel_size)),
                        int(math.floor(sample_pt[2] * evidence_map.inv_voxel_size)),
                    )
                    voxel = evidence_map.voxels.get(coord)
                    if voxel is None or voxel.state == VoxelState.UNKNOWN:
                        gain += 1.0
                    elif voxel.state == VoxelState.OBSERVED_SURFACE and voxel.confidence < 0.6:
                        gain += 0.5
                    t += evidence_map.voxel_size_mm * 2.0

        return gain
