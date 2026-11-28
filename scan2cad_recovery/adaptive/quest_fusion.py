"""Quest 3 calibrated dense stereo, sparse TSDF fusion, and visibility-aware Next Best View (F-018, F-052..054, F-068)."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import numpy as np

from .contracts import (
    EvidenceKind,
    Observation,
    Region,
    sha256_of_array,
)
from .evidence_map import EvidenceMap, VoxelState

logger = logging.getLogger(__name__)


def _validate_intrinsics(
    intr: dict[str, Any], name: str
) -> tuple[float, float, float, float]:
    if not isinstance(intr, dict):
        raise ValueError(f"MISSING_{name}_INTRINSICS")
    for k in ("fx", "fy", "cx", "cy"):
        v = intr.get(k)
        if (
            v is None
            or isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(float(v))
        ):
            raise ValueError(f"INVALID_{name}_INTRINSIC_{k.upper()}")
    fx, fy, cx, cy = (
        float(intr["fx"]),
        float(intr["fy"]),
        float(intr["cx"]),
        float(intr["cy"]),
    )
    if fx <= 0.0 or fy <= 0.0:
        raise ValueError(f"NONPOSITIVE_{name}_FOCAL_LENGTH")
    return fx, fy, cx, cy


def validate_rigid_se3(
    mat: np.ndarray, *, max_translation_mm: float = 1e5
) -> np.ndarray:
    """Strictly validate a 4x4 homogeneous SE(3) rigid transform (F-018)."""
    arr = np.asarray(mat, dtype=np.float64)
    if arr.shape != (4, 4) or not np.isfinite(arr).all():
        raise ValueError("TRANSFORM_MUST_BE_FINITE_4X4")
    if not np.allclose(arr[3], [0.0, 0.0, 0.0, 1.0], atol=1e-5, rtol=0.0):
        raise ValueError("TRANSFORM_BOTTOM_ROW_INVALID")
    rot = arr[:3, :3]
    if not np.allclose(rot.T @ rot, np.eye(3), atol=2e-3, rtol=0.0):
        raise ValueError("TRANSFORM_ROTATION_NOT_ORTHONORMAL")
    det = float(np.linalg.det(rot))
    if abs(det - 1.0) > 2e-3:
        raise ValueError(f"TRANSFORM_DET_NOT_PROPER_ROTATION ({det:.4f})")
    if float(np.max(np.abs(arr[:3, 3]))) > max_translation_mm:
        raise ValueError("TRANSFORM_TRANSLATION_OUT_OF_RANGE")
    return arr


@dataclass
class NextBestViewRecommendation:
    """Recommended camera viewpoint to maximize information gain (A-14)."""

    recommended_position: np.ndarray  # (3,) in object frame (mm)
    look_at: np.ndarray  # (3,) in object frame (mm)
    view_direction: np.ndarray  # (3,) unit vector
    azimuth_deg: float
    elevation_deg: float  # Elevation above horizontal XY plane in [-90, +90]
    expected_gain: (
        float  # Occlusion-aware unseen/uncertain voxel information gain (>= 0.0)
    )
    target_region_ids: list[str] = field(default_factory=list)
    hud_guidance_text: str = ""
    recommends_flip: bool = False


class QuestAdaptiveFusionEngine:
    """Calibrated Quest stereo, truncated signed distance fusion, and visibility NBV."""

    def __init__(
        self, voxel_size_mm: float = 2.0, max_range_mm: float = 1200.0
    ) -> None:
        self.voxel_size_mm = float(voxel_size_mm)
        self.max_range_mm = float(max_range_mm)
        self.last_timestamp_us: int = 0
        self.max_eye_skew_us: int = 10_000

    def compute_dense_stereo(
        self,
        left_gray: np.ndarray,
        right_gray: np.ndarray,
        left_intrinsics: dict[str, float],
        right_intrinsics: dict[str, float],
        baseline_mm: float = 64.0,
        timestamp_us: int = 0,
        right_timestamp_us: int | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Compute metric 3D cloud & LR-checked confidence from calibrated stereo pair (F-052, F-053)."""
        import cv2

        # F-053: Strict monotonic timestamp gate (reject replayed or older frames)
        if self.last_timestamp_us > 0 and timestamp_us <= self.last_timestamp_us:
            logger.warning(
                "Non-monotonic/replayed Quest stereo frame rejected (%d <= %d).",
                timestamp_us,
                self.last_timestamp_us,
            )
            return np.zeros((0, 3), dtype=np.float32), np.zeros(0, dtype=np.float32)
        if (
            right_timestamp_us is not None
            and abs(int(right_timestamp_us) - int(timestamp_us)) > self.max_eye_skew_us
        ):
            logger.warning(
                "Right-left eye timestamp skew exceeded threshold (%dus).",
                abs(int(right_timestamp_us) - int(timestamp_us)),
            )
            return np.zeros((0, 3), dtype=np.float32), np.zeros(0, dtype=np.float32)

        fx_l, fy_l, cx_l, cy_l = _validate_intrinsics(left_intrinsics, "LEFT")
        fx_r, fy_r, cx_r, cy_r = _validate_intrinsics(right_intrinsics, "RIGHT")
        b_mm = float(baseline_mm)
        if not math.isfinite(b_mm) or b_mm <= 1.0 or b_mm > 500.0:
            raise ValueError(f"INVALID_STEREO_BASELINE_MM: {baseline_mm!r}")

        l_img = (
            cv2.cvtColor(left_gray, cv2.COLOR_BGR2GRAY)
            if left_gray.ndim == 3
            else left_gray
        )
        r_img = (
            cv2.cvtColor(right_gray, cv2.COLOR_BGR2GRAY)
            if right_gray.ndim == 3
            else right_gray
        )
        h, w = l_img.shape[:2]

        # If left & right intrinsics differ, warp right image into left rectified geometry (F-052)
        if (
            abs(fx_l - fx_r) > 1.0
            or abs(fy_l - fy_r) > 1.0
            or abs(cx_l - cx_r) > 1.0
            or abs(cy_l - cy_r) > 1.0
        ):
            k_l = np.array(
                [[fx_l, 0.0, cx_l], [0.0, fy_l, cy_l], [0.0, 0.0, 1.0]],
                dtype=np.float64,
            )
            k_r = np.array(
                [[fx_r, 0.0, cx_r], [0.0, fy_r, cy_r], [0.0, 0.0, 1.0]],
                dtype=np.float64,
            )
            map_x, map_y = cv2.initUndistortRectifyMap(
                k_r, np.zeros(5), np.eye(3), k_l, (w, h), cv2.CV_32FC1
            )
            r_img = cv2.remap(r_img, map_x, map_y, cv2.INTER_LINEAR)

        self.last_timestamp_us = int(timestamp_us)

        from .photogrammetry import compute_stereo_disparity_with_lr_check

        num_disp = 64
        disp_l, valid_disp, lr_err, _yy, _xr = compute_stereo_disparity_with_lr_check(
            l_img,
            r_img,
            num_disparities=num_disp,
            block_size=5,
            lr_tolerance=2.5,
            min_disp=0.5,
        )

        if not valid_disp.any():
            return np.zeros((0, 3), dtype=np.float32), np.zeros(0, dtype=np.float32)

        v_indices, u_indices = np.where(valid_disp)
        disparities = disp_l[valid_disp]
        lr_vals = lr_err[valid_disp]

        z = (fx_l * b_mm) / np.maximum(disparities, 0.1)
        valid_z = (z >= 100.0) & (z <= self.max_range_mm)

        u = u_indices[valid_z]
        v = v_indices[valid_z]
        z = z[valid_z]
        if len(z) == 0:
            return np.zeros((0, 3), dtype=np.float32), np.zeros(0, dtype=np.float32)

        x = (u - cx_l) * z / fx_l
        y = (v - cy_l) * z / fy_l
        pts_3d = np.column_stack([x, y, z]).astype(np.float32)

        lr_ok = lr_vals[valid_z]
        confidence = np.clip(
            (disparities[valid_z] / (num_disp * 0.75)) * (1.0 - lr_ok / 3.0),
            0.1,
            1.0,
        ).astype(np.float32)

        return pts_3d, confidence

    def integrate_into_evidence_map(
        self,
        evidence_map: EvidenceMap,
        points_3d: np.ndarray,
        camera_pose_to_object: np.ndarray,
        observation_id: str,
        confidence: np.ndarray | None = None,
        sensor_calibration_id: str | None = None,
    ) -> set[str]:
        """Integrate Quest points strictly validating rigid transform and calibration proof (F-018, F-068)."""
        if len(points_3d) == 0:
            return set()

        pts_arr = np.asarray(points_3d, dtype=np.float64)
        if pts_arr.ndim != 2 or pts_arr.shape[1] != 3 or not np.isfinite(pts_arr).all():
            raise ValueError("INVALID_OR_NONFINITE_QUEST_POINTS")

        se3 = validate_rigid_se3(camera_pose_to_object)
        r_mat = se3[:3, :3]
        t_vec = se3[:3, 3]
        pts_obj = (r_mat @ pts_arr.T + t_vec[:, None]).T.astype(np.float32)
        cam_center = t_vec.astype(np.float32)

        # F-018: Uncalibrated Quest frame stays review-only (IMAGE_CONSTRAINED, NO free-space carving!)
        is_calibrated = bool(
            sensor_calibration_id and str(sensor_calibration_id).strip()
        )
        ev_kind = (
            EvidenceKind.REGISTERED_MEASURED
            if is_calibrated
            else EvidenceKind.IMAGE_CONSTRAINED
        )
        pts_hash = sha256_of_array(pts_obj)

        # Also update TSDF distances along calibrated rays (F-068)
        obs = Observation(
            id=observation_id,
            asset_hash=pts_hash,
            source_kind="QUEST_STEREO",
            sensor_calibration_id=sensor_calibration_id if is_calibrated else None,
            samples=pts_obj,
            covariance=(
                confidence
                if confidence is not None and len(confidence) == len(pts_obj)
                else None
            ),
            evidence_kind=ev_kind,
            frame_id="object_local_mm",
            metadata={
                "camera_position": cam_center.tolist(),
                "sensor": "Meta_Quest_3",
                "calibrated": is_calibrated,
                "review_only": not is_calibrated,
            },
        )
        affected = evidence_map.add_observation(obs, carve_free_space=is_calibrated)
        if is_calibrated:
            self.integrate_depth_tsdf(evidence_map, pts_obj, cam_center, confidence)
        return affected

    def ingest_capture_bundle(
        self,
        bundle_path: Path | str,
        evidence_map: EvidenceMap,
        *,
        calibration_id: str | None = None,
        observation_prefix: str = "quest_bundle",
    ) -> dict[str, Any]:
        """Ingest captured Meta Quest 3 ZIP bundle preserving REVIEW_ONLY gating unless calibrated (F-055)."""
        import cv2
        from ..quest_capture import inspect_bundle

        manifest, frame_entries = inspect_bundle(Path(bundle_path))
        ordered = sorted(
            frame_entries,
            key=lambda item: (int(item[0]["timestamp_us"]), str(item[0]["eye"])),
        )

        left_frames = [item for item in ordered if item[0]["eye"] == "left"]
        right_frames = [item for item in ordered if item[0]["eye"] == "right"]
        integrated_pairs = 0
        total_points = 0
        evidence_kinds: set[str] = set()

        for idx, l_item in enumerate(left_frames):
            l_meta, l_bytes, _ = l_item
            # Find nearest right eye within max_eye_skew_us
            r_candidates = [
                r_item
                for r_item in right_frames
                if abs(int(r_item[0]["timestamp_us"]) - int(l_meta["timestamp_us"]))
                <= self.max_eye_skew_us
            ]
            if not r_candidates:
                continue
            r_meta, r_bytes, _ = min(
                r_candidates,
                key=lambda r_it: abs(
                    int(r_it[0]["timestamp_us"]) - int(l_meta["timestamp_us"])
                ),
            )

            l_img = cv2.imdecode(
                np.frombuffer(l_bytes, dtype=np.uint8), cv2.IMREAD_GRAYSCALE
            )
            r_img = cv2.imdecode(
                np.frombuffer(r_bytes, dtype=np.uint8), cv2.IMREAD_GRAYSCALE
            )
            if l_img is None or r_img is None:
                continue

            cam_stage = np.asarray(l_meta["camera_to_stage"], dtype=np.float64).reshape(
                4, 4
            )
            obj_stage = np.asarray(l_meta["object_to_stage"], dtype=np.float64).reshape(
                4, 4
            )
            rel_m = np.linalg.inv(obj_stage) @ cam_stage
            rel_mm = rel_m.copy()
            rel_mm[:3, 3] *= 1000.0
            validate_rigid_se3(rel_mm)

            pts, conf = self.compute_dense_stereo(
                l_img,
                r_img,
                l_meta["intrinsics"],
                r_meta["intrinsics"],
                baseline_mm=64.0,
                timestamp_us=int(l_meta["timestamp_us"]),
                right_timestamp_us=int(r_meta["timestamp_us"]),
            )
            if len(pts) == 0:
                continue
            obs_id = f"{observation_prefix}_{idx}"
            self.integrate_into_evidence_map(
                evidence_map,
                pts,
                rel_mm,
                observation_id=obs_id,
                confidence=conf,
                sensor_calibration_id=calibration_id,
            )
            integrated_pairs += 1
            total_points += len(pts)
            obs_rec = evidence_map.observations.get(obs_id)
            if obs_rec is not None:
                evidence_kinds.add(obs_rec.evidence_kind.value)

        return {
            "status": "SUCCESS" if integrated_pairs > 0 else "REVIEW_REQUIRED",
            "review_only": calibration_id is None,
            "integrated_pairs": integrated_pairs,
            "total_points": total_points,
            "evidence_kinds": sorted(evidence_kinds),
            "scan_asset_id": manifest.get("scan_asset_id"),
        }

    def integrate_depth_tsdf(
        self,
        evidence_map: EvidenceMap,
        surface_pts: np.ndarray,
        sensor_origin: np.ndarray,
        confidence: np.ndarray | None = None,
    ) -> dict[tuple[int, int, int], tuple[float, float]]:
        """Update sparse signed distance values in truncation band ±3 voxels (F-068)."""
        trunc = max(evidence_map.voxel_size_mm * 3.0, 4.0)
        tsdf_band: dict[tuple[int, int, int], tuple[float, float]] = {}
        n_pts = len(surface_pts)
        if n_pts == 0:
            return tsdf_band

        step_idx = max(1, n_pts // 400)
        for i in range(0, n_pts, step_idx):
            pt = surface_pts[i]
            w = (
                float(confidence[i])
                if confidence is not None and i < len(confidence)
                else 1.0
            )
            w = max(0.05, min(1.0, w))
            ray = pt - sensor_origin
            dist = float(np.linalg.norm(ray))
            if dist < 1.0:
                continue
            u_ray = ray / dist
            for signed_offset in (
                -trunc,
                -evidence_map.voxel_size_mm,
                0.0,
                evidence_map.voxel_size_mm,
                trunc,
            ):
                t = dist - signed_offset
                if t <= 0:
                    continue
                sample_p = sensor_origin + u_ray * t
                coord = (
                    int(math.floor(sample_p[0] * evidence_map.inv_voxel_size)),
                    int(math.floor(sample_p[1] * evidence_map.inv_voxel_size)),
                    int(math.floor(sample_p[2] * evidence_map.inv_voxel_size)),
                )
                tsdf_val = max(-1.0, min(1.0, signed_offset / trunc))
                prev_val, prev_w = tsdf_band.get(coord, (0.0, 0.0))
                new_w = prev_w + w
                tsdf_band[coord] = ((prev_val * prev_w + tsdf_val * w) / new_w, new_w)
                vx = evidence_map.voxels.get(coord)
                if vx is not None:
                    vx.variance = float(
                        vx.variance * 0.8
                        + (abs(tsdf_val) * evidence_map.voxel_size_mm) * 0.2
                    )
        return tsdf_band

    def compute_next_best_view(
        self,
        evidence_map: EvidenceMap,
        target_regions: list[Region] | None = None,
        candidate_count: int = 24,
        view_distance_mm: float = 300.0,
    ) -> NextBestViewRecommendation:
        """Compute occlusion-aware spherical NBV recommendation allowing 0.0 gain and underside/flip (F-054)."""
        if target_regions:
            sorted_regions = sorted(
                target_regions,
                key=lambda r: r.criticality * r.uncertainty,
                reverse=True,
            )
            chosen_region = sorted_regions[0]
            min_b, max_b = chosen_region.bounds
            center = (
                np.array(min_b, dtype=np.float32) + np.array(max_b, dtype=np.float32)
            ) / 2.0
            target_ids = [chosen_region.id]
        else:
            pts = evidence_map.get_surface_cloud()
            center = (
                np.mean(pts, axis=0) if len(pts) > 0 else np.zeros(3, dtype=np.float32)
            )
            target_ids = []

        # Full sphere elevations (-60° to +75°) to evaluate bottom/underside vs top hemisphere (F-054)
        elevations_deg = np.linspace(-60.0, 75.0, 4)
        n_az = max(4, candidate_count // len(elevations_deg))
        azimuths_deg = np.linspace(0.0, 360.0, n_az, endpoint=False)

        best_score = 0.0
        best_cam_pos = center + np.array([0.0, 0.0, view_distance_mm], dtype=np.float32)
        best_azimuth = 0.0
        best_elevation = 45.0

        for elev_deg in elevations_deg:
            elev_rad = math.radians(float(elev_deg))
            r_xy = view_distance_mm * math.cos(elev_rad)
            dz = view_distance_mm * math.sin(elev_rad)
            for az_deg in azimuths_deg:
                az_rad = math.radians(float(az_deg))
                dx = r_xy * math.cos(az_rad)
                dy = r_xy * math.sin(az_rad)

                cam_pos = center + np.array([dx, dy, dz], dtype=np.float32)
                view_dir = (center - cam_pos) / max(
                    float(np.linalg.norm(center - cam_pos)), 1e-6
                )
                score = self._evaluate_view_information_gain(
                    evidence_map, cam_pos, center, view_dir
                )
                if score > best_score:
                    best_score = score
                    best_cam_pos = cam_pos
                    best_azimuth = float(az_deg)
                    best_elevation = float(elev_deg)

        best_dir = (center - best_cam_pos) / max(
            float(np.linalg.norm(center - best_cam_pos)), 1e-6
        )
        recommends_flip = best_elevation < -15.0
        if best_score <= 0.0:
            guidance = "Povrch v cílové oblasti je plně pokrytý a konzistentní; další pohled není potřeba."
        elif recommends_flip:
            guidance = (
                f"Otoč díl / nasnímej spodní stranu pod úhlem {int(round(best_elevation))}° "
                f"(azimut {int(round(best_azimuth))}°) přes Quest."
            )
        else:
            guidance = (
                f"Přesuň Quest pod elevací ~{int(round(best_elevation))}° (azimut {int(round(best_azimuth))}°) "
                f"pro doskenování nepozorované oblasti."
            )

        return NextBestViewRecommendation(
            recommended_position=best_cam_pos,
            look_at=center,
            view_direction=best_dir,
            azimuth_deg=best_azimuth,
            elevation_deg=best_elevation,
            expected_gain=float(best_score),
            target_region_ids=target_ids,
            hud_guidance_text=guidance,
            recommends_flip=recommends_flip,
        )

    def _evaluate_view_information_gain(
        self,
        evidence_map: EvidenceMap,
        cam_pos: np.ndarray,
        target_center: np.ndarray,
        view_dir: np.ndarray,
    ) -> float:
        """Visibility raycast stopping at first OBSERVED_SURFACE occluder near target surface (F-054)."""
        # Build orthonormal camera right/up basis perpendicular to view_dir
        up_ref = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        if abs(float(np.dot(view_dir, up_ref))) > 0.95:
            up_ref = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        right = np.cross(view_dir, up_ref)
        right /= max(float(np.linalg.norm(right)), 1e-6)
        cam_up = np.cross(right, view_dir)

        gain = 0.0
        step_size = max(evidence_map.voxel_size_mm, 2.0)
        for ox in (-15.0, 0.0, 15.0):
            for oy in (-15.0, 0.0, 15.0):
                ray_target = target_center + right * ox + cam_up * oy
                ray_vec = ray_target - cam_pos
                dist = float(np.linalg.norm(ray_vec))
                if dist < step_size:
                    continue
                unit_ray = ray_vec / dist
                # Inspect band strictly near target surface [dist - 30, dist + 15], stopping at occluder!
                t_start = max(20.0, dist - 40.0)
                t_end = dist + 20.0
                t = t_start
                hit_occluder = False
                while t <= t_end:
                    sample_pt = cam_pos + unit_ray * t
                    coord = (
                        int(math.floor(sample_pt[0] * evidence_map.inv_voxel_size)),
                        int(math.floor(sample_pt[1] * evidence_map.inv_voxel_size)),
                        int(math.floor(sample_pt[2] * evidence_map.inv_voxel_size)),
                    )
                    voxel = evidence_map.voxels.get(coord)
                    if voxel is not None and voxel.state == VoxelState.OBSERVED_SURFACE:
                        if voxel.confidence < 0.7:
                            gain += 0.5
                        hit_occluder = True
                        break  # Occluded behind observed wall!
                    elif (
                        voxel is not None and voxel.state == VoxelState.PRIOR_HYPOTHESIS
                    ):
                        # Unverified prior hypothesis visible directly along line of sight -> high gain to confirm/disprove
                        gain += 1.0
                        hit_occluder = True
                        break
                    t += step_size
                if not hit_occluder:
                    # Target patch along this ray is neither confirmed observed nor known free -> unobserved target gain
                    t_mid = min(dist, t_end)
                    mid_pt = cam_pos + unit_ray * t_mid
                    mid_c = (
                        int(math.floor(mid_pt[0] * evidence_map.inv_voxel_size)),
                        int(math.floor(mid_pt[1] * evidence_map.inv_voxel_size)),
                        int(math.floor(mid_pt[2] * evidence_map.inv_voxel_size)),
                    )
                    mv = evidence_map.voxels.get(mid_c)
                    if mv is None or mv.state == VoxelState.UNKNOWN:
                        gain += 1.0
        return gain
