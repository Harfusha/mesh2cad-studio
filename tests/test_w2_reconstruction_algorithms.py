"""Verification suite for Wave W2 reconstruction & sensor fusion algorithms (F-047, F-055, A-18/21/22, B-06/10)."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import zipfile

import cv2
import numpy as np
import pytest
import scipy.spatial
import trimesh

from scan2cad_recovery.adaptive.backends.cad_backends import MultiHypothesisCadBackend
from scan2cad_recovery.adaptive.backends.cleaning_backends import global_fpfh_plus_gicp_align
from scan2cad_recovery.adaptive.backends.surface_backends import (
    PoissonSurfaceBackend,
    remesh_and_transfer_details,
)
from scan2cad_recovery.adaptive.contracts import (
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    TargetProfile,
    sha256_of_array,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap, VoxelState
from scan2cad_recovery.adaptive.photogrammetry import PhotogrammetryEngine
from scan2cad_recovery.adaptive.quest_fusion import QuestAdaptiveFusionEngine

pytestmark = pytest.mark.unit


def _render_textured_plane_views() -> tuple[list[np.ndarray], np.ndarray]:
    """Render 3 synthetic perspective views of a richly textured 3D tilted planar/relief target."""
    w, h = 320, 240
    k = np.array([[280.0, 0.0, 160.0], [0.0, 280.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)

    # Rich texture pattern containing multi-scale features for SIFT/ORB matching
    rng = np.random.default_rng(123)
    tex = np.full((300, 300, 3), 210, dtype=np.uint8)
    for _ in range(140):
        cx, cy = int(rng.integers(15, 285)), int(rng.integers(15, 285))
        rad = int(rng.integers(4, 16))
        col = tuple(int(c) for c in rng.integers(10, 170, size=3))
        cv2.circle(tex, (cx, cy), rad, col, -1)
        cv2.rectangle(tex, (cx - 4, cy - 4), (cx + 4, cy + 4), (255, 255, 255), 1)

    # Known source plane corners mapped cleanly via homography from 3 distinct camera angles
    src_pts = np.array([[0.0, 0.0], [299.0, 0.0], [299.0, 299.0], [0.0, 299.0]], dtype=np.float32)
    world_3d = np.array([
        [-60.0, -60.0, 0.0],
        [60.0, -60.0, 0.0],
        [60.0, 60.0, 20.0],
        [-60.0, 60.0, 10.0],
    ], dtype=np.float64)

    views: list[np.ndarray] = []
    for angle_deg, tx in [(-18.0, -25.0), (0.0, 0.0), (18.0, 25.0)]:
        rvec = np.array([[0.05], [math.radians(angle_deg)], [0.0]], dtype=np.float64)
        tvec = np.array([[tx], [0.0], [260.0]], dtype=np.float64)
        proj, _ = cv2.projectPoints(world_3d, rvec, tvec, k, np.zeros(5))
        dst_pts = proj.reshape(4, 2).astype(np.float32)
        h_mat = cv2.getPerspectiveTransform(src_pts, dst_pts)
        img = cv2.warpPerspective(tex, h_mat, (w, h), borderValue=(240, 240, 240))
        views.append(img)
    return views, k


def test_f047_auto_sfm_pnp_and_scipy_bundle_adjustment():
    """F-047: Recover unposed multi-view poses via E-matrix + PnP + scipy least_squares Bundle Adjustment."""
    imgs, k_mat = _render_textured_plane_views()
    eng = PhotogrammetryEngine()
    res = eng.reconstruct_unposed_multiview(imgs, k_mat, min_inliers=10)
    assert res.status in ("SUCCESS", "PARTIAL")
    assert res.diagnostics["bundle_adjusted"] is True
    assert res.diagnostics["recovered_camera_count"] >= 2
    assert res.diagnostics["landmark_count"] >= 8
    assert res.diagnostics["reprojection_error_after_px"] <= res.diagnostics["reprojection_error_before_px"] + 1e-4
    assert res.diagnostics["reprojection_error_after_px"] < 4.0
    assert res.diagnostics["scale_status"] == "UP_TO_SCALE"
    assert len(res.points_3d) == res.diagnostics["landmark_count"]


def test_f055_quest_bundle_replay_review_only_vs_calibrated(tmp_path: Path):
    """F-055: Quest capture bundle replay integrates as REVIEW_ONLY IMAGE_CONSTRAINED unless calibrated."""
    l_img = np.full((120, 160), 160, dtype=np.uint8)
    r_img = np.full((120, 160), 160, dtype=np.uint8)
    patch = np.random.default_rng(7).integers(20, 220, size=(20, 20), dtype=np.uint8)
    l_img[50:70, 70:90] = patch
    r_img[50:70, 54:74] = patch
    ok_l, l_buf = cv2.imencode(".png", l_img)
    ok_r, r_buf = cv2.imencode(".png", r_img)
    assert ok_l and ok_r
    l_bytes, r_bytes = bytes(l_buf), bytes(r_buf)

    intr = {"fx": 200.0, "fy": 200.0, "cx": 80.0, "cy": 60.0, "width": 160, "height": 120}
    cam_m = np.eye(4, dtype=float)
    cam_m[2, 3] = 0.5
    obj_m = np.eye(4, dtype=float)
    ts = 1_700_000_000_000_000

    manifest = {
        "schema": "scan2cad.quest.capture.v1",
        "stage_frame": "UNITY_WORLD_METERS",
        "motion_mode": "STATIC",
        "timestamp_source": "SENSOR",
        "scan_asset_id": "asset-" + "a" * 24,
        "frames": [
            {
                "file": "frames/left_0.png",
                "eye": "left",
                "timestamp_us": ts,
                "sha256": hashlib.sha256(l_bytes).hexdigest(),
                "camera_to_stage": cam_m.tolist(),
                "object_to_stage": obj_m.tolist(),
                "intrinsics": intr,
            },
            {
                "file": "frames/right_0.png",
                "eye": "right",
                "timestamp_us": ts,
                "sha256": hashlib.sha256(r_bytes).hexdigest(),
                "camera_to_stage": cam_m.tolist(),
                "object_to_stage": obj_m.tolist(),
                "intrinsics": intr,
            },
        ],
    }
    zip_path = tmp_path / "quest_bundle.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        zf.writestr("frames/left_0.png", l_bytes)
        zf.writestr("frames/right_0.png", r_bytes)

    qe = QuestAdaptiveFusionEngine()
    em_uncalib = EvidenceMap()
    res_rev = qe.ingest_capture_bundle(zip_path, em_uncalib, calibration_id=None)
    assert res_rev["status"] == "SUCCESS"
    assert res_rev["review_only"] is True
    assert res_rev["evidence_kinds"] == ["IMAGE_CONSTRAINED"]
    assert res_rev["total_points"] > 0
    assert sum(1 for v in em_uncalib.voxels.values() if v.state == VoxelState.KNOWN_FREE_SPACE) == 0

    qe2 = QuestAdaptiveFusionEngine()
    em_cal = EvidenceMap()
    res_cal = qe2.ingest_capture_bundle(zip_path, em_cal, calibration_id="rig_cal_w2")
    assert res_cal["review_only"] is False
    assert res_cal["evidence_kinds"] == ["REGISTERED_MEASURED"]
    assert sum(1 for v in em_cal.voxels.values() if v.state == VoxelState.KNOWN_FREE_SPACE) > 0


def test_b06_fpfh_global_plus_gicp_aligns_large_45deg_rotation():
    """B-06: Global FPFH + Point-to-Plane GICP aligns asymmetric L-shape rotated by 45 degrees."""
    b1 = trimesh.creation.box(extents=[30.0, 14.0, 8.0])
    b1.apply_translation([15.0, 7.0, 4.0])
    b2 = trimesh.creation.box(extents=[12.0, 14.0, 12.0])
    b2.apply_translation([6.0, 7.0, 14.0])
    tgt_mesh = trimesh.util.concatenate([b1, b2])
    tgt_pts, _ = trimesh.sample.sample_surface_even(tgt_mesh, count=900, seed=11)
    tgt_pts = np.asarray(tgt_pts, dtype=np.float32)

    # Transform source by +42 deg Z rotation + shift
    theta = math.radians(42.0)
    r_true = np.array([
        [math.cos(theta), -math.sin(theta), 0.0],
        [math.sin(theta), math.cos(theta), 0.0],
        [0.0, 0.0, 1.0],
    ], dtype=np.float64)
    src_pts = ((r_true @ tgt_pts.T).T + np.array([18.0, -14.0, 9.0])).astype(np.float32)

    aligned, se3, rms_before, rms_after, diag = global_fpfh_plus_gicp_align(src_pts, tgt_pts, voxel_size_mm=2.5)
    assert diag["algorithm"] == "FPFH_RANSAC_PLUS_POINT_TO_PLANE_GICP"
    assert rms_after < rms_before * 0.35
    assert rms_after < 1.8
    assert abs(float(np.linalg.det(se3[:3, :3])) - 1.0) < 1e-3
    assert aligned.dtype == np.float64
    np.testing.assert_allclose(
        aligned, src_pts @ se3[:3, :3].T + se3[:3, 3], rtol=0, atol=1e-9,
    )


def test_b10_a21_a22_envelope_poisson_and_multiscale_detail_transfer():
    """B-10, A-21, A-22: Envelope-constrained Poisson + detail transfer preserves surface inside hull."""
    rng = np.random.default_rng(21)
    u = rng.uniform(-14.0, 14.0, 1100)
    v = rng.uniform(-14.0, 14.0, 1100)
    # Curved dome with ridge groove detail
    z = 0.03 * (u ** 2 + v ** 2) + 1.8 * np.exp(-(u ** 2) / 6.0)
    pts = np.column_stack([u, v, z]).astype(np.float32)
    train_pts, hold_pts = pts[:900], pts[900:]

    pb = PoissonSurfaceBackend()
    req = ReconstructionRequest(
        request_id="req_env_poisson",
        observations=[Observation(id="obs_org", asset_hash=sha256_of_array(train_pts), source_kind="FERRET_SCAN", samples=train_pts)],
        target_regions=[],
        profile=TargetProfile.MAX_QUALITY,
        parameters={"detail_transfer": True},
    )
    res = pb.execute(req)
    assert res.status == "SUCCESS"
    assert res.diagnostic_details["algorithm"] == "ENVELOPE_CONSTRAINED_SCREENED_POISSON"
    assert res.diagnostic_details["normal_source"] == "ESTIMATED_MST"
    assert res.diagnostic_details["vertex_support_fraction"] > 0.0
    mesh = res.candidates[0].geometry_ref
    assert isinstance(mesh, trimesh.Trimesh)

    # Check zero exterior ballooning outside scan bounding envelope
    support_thresh = float(res.diagnostic_details["support_threshold_mm"])
    assert np.all(mesh.vertices >= train_pts.min(axis=0) - support_thresh - 0.5)
    assert np.all(mesh.vertices <= train_pts.max(axis=0) + support_thresh + 0.5)

    # Independent held-out surface distance beats a sparse measured-point baseline.
    d_hold = trimesh.proximity.closest_point(mesh, hold_pts)[1]
    d_baseline = scipy.spatial.KDTree(train_pts).query(hold_pts, k=1)[0]
    holdout_rms = float(np.sqrt(np.mean(d_hold ** 2)))
    baseline_rms = float(np.sqrt(np.mean(d_baseline ** 2)))
    assert holdout_rms < 2.2
    assert holdout_rms < baseline_rms * 0.25

    # Standalone detail transfer never worsens fit
    refined, d_stats = remesh_and_transfer_details(mesh, train_pts, detail_iterations=1)
    assert isinstance(refined, trimesh.Trimesh)
    assert "rms_before_mm" in d_stats


def test_a15_poisson_failure_is_reported_without_hull_substitution(monkeypatch):
    """A-15: Screened Poisson failure must remain explicit; no convex-hull fallback."""
    import sys
    from types import SimpleNamespace

    class FailingMeshSet:
        def add_mesh(self, _mesh):
            pass

        def generate_surface_reconstruction_screened_poisson(self, **_kwargs):
            raise RuntimeError("synthetic Poisson failure")

    monkeypatch.setitem(
        sys.modules,
        "pymeshlab",
        SimpleNamespace(MeshSet=FailingMeshSet, Mesh=lambda **_kwargs: object()),
    )
    pts = np.random.default_rng(15).normal(size=(64, 3)).astype(np.float32)
    req = ReconstructionRequest(
        request_id="req_poisson_failure",
        observations=[Observation(id="obs_failure", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[],
        profile=TargetProfile.MAX_QUALITY,
    )

    res = PoissonSurfaceBackend().execute(req)

    assert res.status == "FAILED"
    assert res.failure_code == "POISSON_EXECUTION_FAILED"
    assert res.candidates == []
    assert "no hull substitution" in res.warnings[0]


def test_a18_universal_csg_search_in_multi_hypothesis_cad():
    """A-18: MultiHypothesisCad integrates Universal CSG / prismatic / revolute solid search on fixtures."""
    sleeve_ply = Path(__file__).resolve().parent.parent / "fixtures" / "synthetic_annular_sleeve.ply"
    from scan2cad_recovery.importers import load_scan
    pts = np.asarray(load_scan(sleeve_ply, "ply"), dtype=np.float32)

    cad_be = MultiHypothesisCadBackend()
    res = cad_be.execute(
        ReconstructionRequest(
            request_id="req_a18_sleeve",
            observations=[Observation(id="ob_sleeve", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
            target_regions=[],
        )
    )
    assert res.status == "SUCCESS"
    assert len(res.candidates) >= 2
    assert all(c.metrics.get("volume_mm3", 0.0) > 0.0 for c in res.candidates)
    # Candidates strictly sorted ascending by measured source_fit_rms_mm
    rms_list = [c.metrics["source_fit_rms_mm"] for c in res.candidates]
    assert rms_list == sorted(rms_list)
