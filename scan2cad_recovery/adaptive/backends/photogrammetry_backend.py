"""Photogrammetry and multi-view stereo reconstruction backend (F-006, F-007, F-008)."""

from __future__ import annotations

import logging
from typing import Any
import numpy as np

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
    compute_geometry_hash,
    sha256_of_array,
    sha256_of_bytes,
)
from ..photogrammetry import CameraParameters, PhotogrammetryEngine
from .registry import ReconstructionBackend

logger = logging.getLogger(__name__)


def _decode_image_bgr(meta: dict[str, Any]) -> np.ndarray | None:
    """Decode validated BGR image array from observation metadata (never fabricates mock pixels)."""
    img = meta.get("image_bgr")
    if isinstance(img, np.ndarray) and img.ndim in (2, 3) and img.size > 0:
        return img
    raw_bytes = meta.get("image_bytes")
    if isinstance(raw_bytes, (bytes, bytearray)) and len(raw_bytes) > 0:
        import cv2

        arr = np.frombuffer(bytes(raw_bytes), dtype=np.uint8)
        decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if decoded is not None and decoded.size > 0:
            return decoded
    return None


def _extract_camera(
    meta: dict[str, Any], img_shape: tuple[int, ...]
) -> CameraParameters | None:
    """Extract explicitly calibrated camera intrinsics & extrinsics in canonical mm (no fake defaults)."""
    raw_pose = meta.get("camera_pose")
    pose: dict[str, Any] = raw_pose if isinstance(raw_pose, dict) else {}
    r_mat = meta.get("r_mat", pose.get("r_mat"))
    t_vec = meta.get("t_vec", pose.get("t_vec"))
    k_mat = meta.get("k_matrix", pose.get("k_matrix"))
    units = meta.get("units", pose.get("units"))

    if r_mat is None or t_vec is None or k_mat is None or not units:
        return None

    r_arr = np.asarray(r_mat, dtype=np.float64)
    t_arr = np.asarray(t_vec, dtype=np.float64).reshape(3, 1)
    k_arr = np.asarray(k_mat, dtype=np.float64)
    if r_arr.shape != (3, 3) or k_arr.shape != (3, 3):
        return None
    if not (
        np.isfinite(r_arr).all()
        and np.isfinite(t_arr).all()
        and np.isfinite(k_arr).all()
    ):
        return None
    dist = np.asarray(
        meta.get("dist_coeffs", pose.get("dist_coeffs", np.zeros(5))), dtype=np.float64
    )
    h, w = img_shape[:2]
    cam = CameraParameters(
        k_matrix=k_arr,
        dist_coeffs=dist,
        r_mat=r_arr,
        t_vec=t_arr,
        image_size=(int(w), int(h)),
        units=str(units),
        calibration_id=meta.get("calibration_id"),
    )
    return cam.normalized_to_mm()


class PhotogrammetryBackend:
    """Calibrated multi-view stereo, PnP camera pose estimation, and silhouette constraint backend."""

    def __init__(self) -> None:
        self._engine: PhotogrammetryEngine | None = None

    @property
    def engine(self) -> PhotogrammetryEngine:
        if self._engine is None:
            self._engine = PhotogrammetryEngine()
        return self._engine

    def probe(self) -> CapabilityReport:
        try:
            import cv2  # noqa: F401

            avail = True
            reason = None
        except ImportError as exc:
            avail = False
            reason = f"OPENCV_UNAVAILABLE: {exc}"
        return CapabilityReport(
            backend_id="photogrammetry_mvs",
            available=avail,
            version="1.1.0",
            description="Calibrated multi-view stereo triangulation, PnP pose estimation, and silhouette space carving.",
            supported_representations=[
                CandidateRepresentation.POINT_CLOUD,
                CandidateRepresentation.ORGANIC_MESH,
            ],
            supported_evidence_kinds=[
                EvidenceKind.MULTIVIEW_TRIANGULATED,
                EvidenceKind.IMAGE_CONSTRAINED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="BSD-3-Clause",
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        photos = [
            obs
            for obs in request.observations
            if obs.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
        ]
        if len(photos) < 2:
            scans = [
                obs for obs in request.observations if obs.source_kind == "FERRET_SCAN"
            ]
            if not (
                len(photos) >= 1
                and scans
                and any("correspondences_3d_2d" in p.metadata for p in photos)
            ):
                return False
        # Must actually contain real image arrays or bytes
        return sum(1 for p in photos if _decode_image_bgr(p.metadata) is not None) >= 1

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        photos = [
            obs
            for obs in request.observations
            if obs.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
        ]
        return ResourceEstimate(
            estimated_ram_mb=300.0 + len(photos) * 50.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=max(0.2, len(photos) * 0.3),
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        photos = [
            obs
            for obs in request.observations
            if obs.source_kind in ("REFERENCE_PHOTO", "QUEST_STEREO")
        ]
        if len(photos) < 2:
            return BackendResult(
                backend_id="photogrammetry_mvs",
                status="FAILED",
                failure_code="INSUFFICIENT_PHOTO_VIEWS",
                warnings=["Need at least 2 real calibrated photos with pixel buffers."],
            )

        decoded_images: list[np.ndarray] = []
        cameras: list[CameraParameters] = []
        masks: list[np.ndarray] = []
        photo_hashes: list[str] = []

        for photo in photos:
            img_bgr = _decode_image_bgr(photo.metadata)
            if img_bgr is None:
                return BackendResult(
                    backend_id="photogrammetry_mvs",
                    status="FAILED",
                    failure_code="MISSING_IMAGE_BYTES",
                    warnings=[
                        f"Photo observation {photo.id!r} has no real image buffer."
                    ],
                )
            cam = _extract_camera(photo.metadata, img_bgr.shape)
            if cam is None:
                # Try calibrated PnP if 3D-2D correspondences & intrinsics were supplied
                corr = photo.metadata.get("correspondences_3d_2d")
                k_mat = photo.metadata.get("k_matrix")
                units = photo.metadata.get("units", "mm")
                if (
                    corr
                    and k_mat is not None
                    and str(units).lower() in ("mm", "cm", "m")
                ):
                    pts3 = np.asarray(corr["points_3d"], dtype=np.float64)
                    pts2 = np.asarray(corr["points_2d"], dtype=np.float64)
                    k_arr = np.asarray(k_mat, dtype=np.float64)
                    dist = np.asarray(
                        photo.metadata.get("dist_coeffs", np.zeros(5)), dtype=np.float64
                    )
                    ok, r_mat, t_vec, err = self.engine.estimate_camera_pose_pnp(
                        pts3, pts2, k_arr, dist
                    )
                    if ok and err < 3.0:
                        cam = CameraParameters(
                            k_matrix=k_arr,
                            dist_coeffs=dist,
                            r_mat=r_mat,
                            t_vec=t_vec,
                            image_size=(img_bgr.shape[1], img_bgr.shape[0]),
                            units=str(units),
                        ).normalized_to_mm()
            if cam is None:
                return BackendResult(
                    backend_id="photogrammetry_mvs",
                    status="FAILED",
                    failure_code="MISSING_OR_UNVERIFIED_CAMERA_POSE",
                    warnings=[
                        f"Photo observation {photo.id!r} lacks calibrated pose/intrinsics/units."
                    ],
                )

            decoded_images.append(img_bgr)
            cameras.append(cam)
            fg_mask = photo.metadata.get("foreground_mask")
            if (
                isinstance(fg_mask, np.ndarray)
                and fg_mask.shape[:2] == img_bgr.shape[:2]
            ):
                masks.append(fg_mask)
            else:
                masks.append(self.engine.extract_foreground_mask(img_bgr))
            photo_hashes.append(sha256_of_array(img_bgr))

        produced_points: list[np.ndarray] = []
        produced_colors: list[np.ndarray] = []
        reproj_errors: list[np.ndarray] = []

        for i in range(len(decoded_images) - 1):
            stereo_res = self.engine.triangulate_dense_stereo_views(
                decoded_images[i],
                decoded_images[i + 1],
                cameras[i],
                cameras[i + 1],
                mask1=masks[i],
                mask2=masks[i + 1],
            )
            if stereo_res.status != "SUCCESS" or len(stereo_res.points_3d) == 0:
                stereo_res = self.engine.triangulate_stereo_views(
                    decoded_images[i],
                    decoded_images[i + 1],
                    cameras[i],
                    cameras[i + 1],
                    mask1=masks[i],
                    mask2=masks[i + 1],
                )
            if stereo_res.status == "SUCCESS" and len(stereo_res.points_3d) > 0:
                produced_points.append(stereo_res.points_3d)
                if stereo_res.colors is not None:
                    produced_colors.append(stereo_res.colors)
                if stereo_res.reprojection_errors is not None:
                    reproj_errors.append(stereo_res.reprojection_errors)

        # Compute bounds strictly in mm from observed target regions or scan points (F-007)
        scan_pts_list = [
            obs.samples for obs in request.observations if len(obs.samples) > 0
        ]
        if request.target_regions:
            min_b = np.min([r.bounds[0] for r in request.target_regions], axis=0) - 5.0
            max_b = np.max([r.bounds[1] for r in request.target_regions], axis=0) + 5.0
            bounds = (
                (float(min_b[0]), float(min_b[1]), float(min_b[2])),
                (float(max_b[0]), float(max_b[1]), float(max_b[2])),
            )
        elif scan_pts_list:
            s_all = np.vstack(scan_pts_list)
            min_b = s_all.min(axis=0) - 5.0
            max_b = s_all.max(axis=0) + 5.0
            bounds = (
                (float(min_b[0]), float(min_b[1]), float(min_b[2])),
                (float(max_b[0]), float(max_b[1]), float(max_b[2])),
            )
        else:
            bounds = ((-50.0, -50.0, -50.0), (50.0, 50.0, 50.0))

        hull_pts = self.engine.compute_visual_hull(
            masks, cameras, bounds, voxel_resolution_mm=5.0
        )

        # F-008: Never emit visual hull or 0 points as MULTIVIEW_TRIANGULATED SUCCESS!
        if not produced_points:
            return BackendResult(
                backend_id="photogrammetry_mvs",
                status="FAILED",
                failure_code="INSUFFICIENT_TRIANGULATED_CORRESPONDENCES",
                evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
                warnings=[
                    "Zero feature correspondences triangulated; visual hull cannot replace measured surface."
                ],
                diagnostic_details={
                    "cameras_calibrated": len(cameras),
                    "points_triangulated": 0,
                    "hull_volumetric_constraint_points": int(len(hull_pts)),
                },
            )

        fused_cloud = np.vstack(produced_points).astype(np.float32)
        fused_colors = np.vstack(produced_colors) if produced_colors else None
        cloud_hash = sha256_of_array(fused_cloud)
        mean_err = (
            float(np.mean(np.concatenate(reproj_errors))) if reproj_errors else 1.5
        )
        conf = float(np.clip(np.exp(-mean_err / 3.0), 0.1, 0.95))

        out_obs = Observation(
            id=f"mvs_obs_{cloud_hash[:12]}",
            asset_hash=cloud_hash,
            source_kind="REFERENCE_PHOTO",
            samples=fused_cloud,
            colors=fused_colors,
            evidence_kind=EvidenceKind.MULTIVIEW_TRIANGULATED,
            sensor_calibration_id=cameras[0].calibration_id,
            frame_id="object_local_mm",
            config_hash=sha256_of_bytes("|".join(photo_hashes).encode("ascii")),
            metadata={
                "camera_count": len(cameras),
                "hull_volumetric_constraint_count": int(len(hull_pts)),
                "mean_reprojection_px": mean_err,
            },
        )

        cand = Candidate(
            id=f"mvs_cand_{cloud_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.POINT_CLOUD,
            artifact_hash=cloud_hash,
            geometry_hash=compute_geometry_hash(fused_cloud),
            geometry_ref=fused_cloud,
            is_solid=False,
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "point_count": float(len(fused_cloud)),
                "mean_reprojection_px": mean_err,
            },
            metadata={"source_photo_hashes": photo_hashes},
        )

        return BackendResult(
            backend_id="photogrammetry_mvs",
            status="SUCCESS",
            candidates=[cand],
            evidence_produced=[out_obs],
            evidence_kind=EvidenceKind.MULTIVIEW_TRIANGULATED,
            diagnostic_details={
                "cameras_calibrated": len(cameras),
                "points_triangulated": int(len(fused_cloud)),
                "hull_volumetric_constraint_points": int(len(hull_pts)),
                "mean_reprojection_px": mean_err,
            },
        )
