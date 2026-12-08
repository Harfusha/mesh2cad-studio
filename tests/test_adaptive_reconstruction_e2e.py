"""End-to-end adaptive reconstruction scenarios T01 to T18 conforming to §9.2 & audit F-071/F-072."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any
import cv2
import numpy as np
import pytest

from scan2cad_recovery.adaptive.backends.cad_backends import (
    InverseRenderingOptimizerBackend,
    MultiHypothesisCadBackend,
    PointCloudCompletionBackend,
)
from scan2cad_recovery.adaptive.backends.cleaning_backends import ParetoCleaningBackend
from scan2cad_recovery.adaptive.backends.photogrammetry_backend import PhotogrammetryBackend
from scan2cad_recovery.adaptive.backends.registry import BackendRegistry
from scan2cad_recovery.adaptive.backends.surface_backends import (
    DualContouringSurfaceBackend,
    HybridCadMeshBridgeBackend,
    LocalPatchSurfaceBackend,
    NeuralKernelSurfaceBackend,
    PoissonSurfaceBackend,
    RbfDensitySurfaceBackend,
)
from scan2cad_recovery.adaptive.contracts import (
    Action,
    ActionKind,
    Candidate,
    CandidateRepresentation,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    Region,
    TargetProfile,
    sha256_of_array,
)
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionEngine
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap, VoxelState
from scan2cad_recovery.adaptive.photogrammetry import CameraParameters
from scan2cad_recovery.adaptive.pipeline import AdaptiveReconstructionPipeline
from scan2cad_recovery.adaptive.quest_fusion import QuestAdaptiveFusionEngine
from scan2cad_recovery.network_policy import NetworkPolicyViolation, strict_egress_guard

pytestmark = pytest.mark.unit


def _make_scale_receipt(pts: np.ndarray) -> dict[str, Any]:
    return {
        "asset_hash": sha256_of_array(pts.astype(np.float32)),
        "units": "mm",
        "scale_mm_per_unit": 1.0,
        "status": "USER_CONFIRMED",
        "method": "USER_DIRECT_SCALE",
        "reference_id": "calib_marker_test_mm",
        "verified": True,
    }


def _generate_synthetic_box_cloud(n: int = 360) -> np.ndarray:
    """Generate a clean synthetic 40x30x10 mm box point cloud."""
    rng = np.random.default_rng(42)
    pts = []
    for _ in range(n // 6):
        pts.append([rng.uniform(-20, 20), rng.uniform(-15, 15), 5.0])
        pts.append([rng.uniform(-20, 20), rng.uniform(-15, 15), -5.0])
        pts.append([rng.uniform(-20, 20), 15.0, rng.uniform(-5, 5)])
        pts.append([rng.uniform(-20, 20), -15.0, rng.uniform(-5, 5)])
        pts.append([20.0, rng.uniform(-15, 15), rng.uniform(-5, 5)])
        pts.append([-20.0, rng.uniform(-15, 15), rng.uniform(-5, 5)])
    return np.array(pts, dtype=np.float32)


def _generate_organic_cloud(n: int = 240) -> np.ndarray:
    """Generate an organic curved dome point cloud."""
    rng = np.random.default_rng(123)
    u = rng.uniform(0, 2 * math.pi, n)
    v = rng.uniform(0, math.pi / 2, n)
    r = 25.0
    x = r * np.sin(v) * np.cos(u)
    y = r * np.sin(v) * np.sin(u)
    z = r * np.cos(v)
    return np.column_stack([x, y, z]).astype(np.float32)


def _render_textured_box_photos(
    k_mat: np.ndarray,
    poses: list[tuple[np.ndarray, np.ndarray]],
    width: int = 320,
    height: int = 240,
) -> list[dict[str, Any]]:
    """Render deterministic textured stereo/photogrammetry images from calibrated camera poses."""
    rng = np.random.default_rng(77)
    box_corners = np.array([
        [sx * 20.0, sy * 15.0, sz * 5.0]
        for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)
    ], dtype=np.float64)
    # Deterministic surface feature points across faces for SIFT/ORB correspondences
    feat_3d = rng.uniform([-18.0, -13.0, -4.5], [18.0, 13.0, 4.5], size=(120, 3))
    feat_colors = rng.integers(30, 240, size=(120, 3))

    photos: list[dict[str, Any]] = []
    for idx, (r_mat, t_vec) in enumerate(poses):
        img = np.full((height, width, 3), 20, dtype=np.uint8)
        fg_mask = np.zeros((height, width), dtype=np.uint8)
        rvec, _ = cv2.Rodrigues(r_mat)
        dist = np.zeros(5, dtype=np.float64)
        proj_c, _ = cv2.projectPoints(box_corners, rvec, t_vec, k_mat, dist)
        hull = cv2.convexHull(np.round(proj_c.reshape(-1, 2)).astype(np.int32))
        cv2.fillConvexPoly(fg_mask, hull, 255)
        cv2.fillConvexPoly(img, hull, (140, 140, 145))

        proj_f, _ = cv2.projectPoints(feat_3d, rvec, t_vec, k_mat, dist)
        for (u, v), col in zip(proj_f.reshape(-1, 2), feat_colors):
            iu, iv = int(round(u)), int(round(v))
            if 4 <= iu < width - 4 and 4 <= iv < height - 4:
                cv2.circle(img, (iu, iv), 3, (int(col[0]), int(col[1]), int(col[2])), -1)
        photos.append({
            "hash": sha256_of_array(img),
            "calibration_id": f"calib_cam_{idx}",
            "units": "mm",
            "k_matrix": k_mat,
            "r_mat": r_mat,
            "t_vec": t_vec,
            "dist_coeffs": dist,
            "image_bgr": img,
            "foreground_mask": fg_mask,
        })
    return photos


# ==========================================
# Scenario T01: scan + 4 calibrated photos
# ==========================================
def test_t01_scan_plus_four_photos_auto_registration():
    pipe = AdaptiveReconstructionPipeline()
    # Keep the synthetic end-to-end case independent of host free-memory fluctuations.
    pipe.registry.ram_limit_mb = 4096.0
    pts = _generate_synthetic_box_cloud(180)
    k_mat = np.array([[400.0, 0.0, 160.0], [0.0, 400.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    poses = [
        (np.eye(3, dtype=np.float64), np.array([[0.0], [0.0], [180.0]])),
        (cv2.Rodrigues(np.array([0.0, 0.15, 0.0]))[0], np.array([[25.0], [0.0], [180.0]])),
        (cv2.Rodrigues(np.array([0.1, -0.1, 0.0]))[0], np.array([[-20.0], [15.0], [180.0]])),
        (cv2.Rodrigues(np.array([-0.1, 0.1, 0.0]))[0], np.array([[15.0], [-15.0], [185.0]])),
    ]
    photos = _render_textured_box_photos(k_mat, poses)

    res = pipe.run(pts, reference_photos=photos, scale_receipt=_make_scale_receipt(pts), max_steps=4)
    assert res.status in ("COMPLETED", "REVIEW_REQUIRED")
    assert len(res.candidates) > 0
    assert any("INGEST_4_PHOTOS" in trace for trace in res.action_trace)
    assert res.evidence_map is not None
    assert len(res.evidence_map.observations) >= 5
    assert len(res.validation_receipts) >= 1
    assert len(res.execution_receipts) >= 1


# ==========================================
# Scenario T02: smooth textureless object fails SfM honestly (F-006, F-008)
# ==========================================
def test_t02_smooth_textureless_object_fails_sfm_without_fake_triangulation():
    backend = PhotogrammetryBackend()
    k_mat = np.array([[400.0, 0.0, 50.0], [0.0, 400.0, 50.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    img1 = np.full((100, 100, 3), 200, dtype=np.uint8)
    img2 = np.full((100, 100, 3), 200, dtype=np.uint8)
    req = ReconstructionRequest(
        request_id="req_t02",
        observations=[
            Observation(
                id="p1", asset_hash=sha256_of_array(img1), source_kind="REFERENCE_PHOTO",
                metadata={"image_bgr": img1, "k_matrix": k_mat, "r_mat": np.eye(3), "t_vec": [0, 0, 200], "units": "mm"},
            ),
            Observation(
                id="p2", asset_hash=sha256_of_array(img2), source_kind="REFERENCE_PHOTO",
                metadata={"image_bgr": img2, "k_matrix": k_mat, "r_mat": np.eye(3), "t_vec": [40, 0, 200], "units": "mm"},
            ),
        ],
        target_regions=[Region(id="r1", bounds=((-25, -25, -25), (25, 25, 25)))],
    )
    res = backend.execute(req)
    # Uniform blank frames must NEVER claim MULTIVIEW_TRIANGULATED SUCCESS!
    assert res.status == "FAILED"
    assert res.failure_code == "INSUFFICIENT_TRIANGULATED_CORRESPONDENCES"
    assert len(res.evidence_produced) == 0


# ==========================================
# Scenario T03: ambiguity abstains -> targeted evidence distinguishes hole vs occlusion (F-061)
# ==========================================
def test_t03_true_hole_vs_missing_patch():
    de = DecisionEngine()
    # Ambiguous flat region without hole flag -> must abstain as UNKNOWN
    ambig_region = Region(id="r_ambig", bounds=((0, 0, 0), (10, 10, 5)), point_density=0.8, observability=0.85, residuals_rms_mm=0.3, flags={"FLAT"})
    resp_ambig = de.diagnose_defect_cause(ambig_region)
    assert resp_ambig.selected_option == "UNKNOWN"
    assert resp_ambig.is_abstain is True

    # Real hole with confirmed HOLE evidence vs occlusion with low observability
    hole_region = Region(id="r_hole", bounds=((0, 0, 0), (10, 10, 5)), point_density=0.8, observability=0.85, residuals_rms_mm=0.3, flags={"HOLE"})
    gap_region = Region(id="r_gap", bounds=((0, 0, 0), (10, 10, 5)), point_density=0.01, observability=0.05, flags=set())

    resp_hole = de.diagnose_defect_cause(hole_region)
    resp_gap = de.diagnose_defect_cause(gap_region)

    assert resp_hole.selected_option == "REAL_HOLE"
    assert resp_gap.selected_option == "OCCLUSION"
    assert resp_hole.selected_option != resp_gap.selected_option


# ==========================================
# Scenario T04: organic with gap (honest NKSR unavailability + working RBF & DC baselines)
# ==========================================
def test_t04_organic_with_gap():
    pts = _generate_organic_cloud(200)
    pts_with_gap = pts[pts[:, 0] <= 10.0]

    nksr = NeuralKernelSurfaceBackend()
    req = ReconstructionRequest(
        request_id="req_t04",
        observations=[Observation(id="obs_org", asset_hash=sha256_of_array(pts_with_gap), source_kind="FERRET_SCAN", samples=pts_with_gap)],
        target_regions=[Region(id="r_org", bounds=((-30, -30, 0), (30, 30, 30)), noise_level=0.1, flags={"HIGH_CURVATURE"})],
    )
    # Without nksr installed locally, NeuralKernelSurfaceBackend must report honest UNAVAILABLE (F-013)
    if not nksr.probe().available:
        res_nksr = nksr.execute(req)
        assert res_nksr.status == "UNAVAILABLE"

    # Authentic RBF baseline via VTK isosurface produces IMPLICIT_SURFACE with measured RMS
    rbf = RbfDensitySurfaceBackend()
    assert rbf.probe().available is True
    res_rbf = rbf.execute(req)
    assert res_rbf.status == "SUCCESS"
    assert len(res_rbf.candidates) == 1
    assert res_rbf.candidates[0].representation == CandidateRepresentation.IMPLICIT_SURFACE
    assert math.isfinite(res_rbf.candidates[0].metrics["source_fit_rms_mm"])


# ==========================================
# Scenario T05: technical gridded model (no unverified blind hole fabrication F-043)
# ==========================================
def test_t05_technical_gridded_model():
    pts = _generate_synthetic_box_cloud(360)
    backend = MultiHypothesisCadBackend()
    req = ReconstructionRequest(
        request_id="req_t05",
        observations=[Observation(id="obs_box", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r_box", bounds=((-20, -15, -5), (20, 15, 5)), flags={"FLAT"}, target_family="plate")],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert len(res.candidates) >= 1
    cad_cand = res.candidates[0]
    assert cad_cand.is_solid is True
    assert cad_cand.metrics.get("volume_mm3", 0) > 0
    # Best hypothesis on solid box must NOT fabricate an unverified bore hole
    assert "evidence_hole" not in cad_cand.metadata.get("features", [])


# ==========================================
# Scenario T06: Quest supplementation (calibrated vs review-only gate F-018, F-052)
# ==========================================
def test_t06_quest_supplementation_review_only():
    qe = QuestAdaptiveFusionEngine()
    left_img = np.full((120, 160), 150, dtype=np.uint8)
    right_img = np.full((120, 160), 150, dtype=np.uint8)
    rng = np.random.default_rng(7)
    patch = rng.integers(20, 220, size=(20, 20), dtype=np.uint8)
    # 16 px disparity at fx=200, baseline=64mm -> z = 800 mm (within max_range_mm=1200)
    left_img[50:70, 70:90] = patch
    right_img[50:70, 54:74] = patch

    intr = {"fx": 200.0, "fy": 200.0, "cx": 80.0, "cy": 60.0}
    pts, conf = qe.compute_dense_stereo(left_img, right_img, intr, intr, baseline_mm=64.0, timestamp_us=100_000)

    em = EvidenceMap()
    cam_pose = np.eye(4, dtype=np.float32)
    cam_pose[:3, 3] = [0, 0, 500]
    # Uncalibrated Quest integration must remain IMAGE_CONSTRAINED review-only without free-space carving
    qe.integrate_into_evidence_map(em, pts, cam_pose, observation_id="quest_uncalib", confidence=conf)
    assert em.observations["quest_uncalib"].evidence_kind == EvidenceKind.IMAGE_CONSTRAINED

    nbv = qe.compute_next_best_view(em)
    assert nbv.expected_gain > 0
    assert "quest" in nbv.hud_guidance_text.lower() or "díl" in nbv.hud_guidance_text.lower()


# ==========================================
# Scenario T07: competing geometrically distinct candidates (F-030)
# ==========================================
def test_t07_competing_incompatible_poses():
    de = DecisionEngine()
    em = EvidenceMap()
    pts = _generate_synthetic_box_cloud(120)
    obs1 = Observation(id="obs1", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)
    em.add_observation(obs1)
    em.partition_regions()

    c1 = Candidate(id="cand_pose_a", geometry_hash="hash_geom_a", region_ids=list(em.regions.keys()), confidence=0.75)
    c2 = Candidate(id="cand_pose_b", geometry_hash="hash_geom_b", region_ids=list(em.regions.keys()), confidence=0.74)

    ranked = de.ranker.rank_actions(em, [c1, c2])
    ops = [r.action.operation for r in ranked]
    assert any(op in (ActionKind.REQUEST_PHOTO, ActionKind.REQUEST_QUEST_VIEW, ActionKind.GENERATE_HYPOTHESES) for op in ops)


# ==========================================
# Scenario T08: good raw scan (no-op wins, derived obs marked ANALYTIC_INFERRED F-045)
# ==========================================
def test_t08_good_raw_scan_noop_wins():
    pts = _generate_synthetic_box_cloud(180).astype(np.float64) + 1e-8
    backend = ParetoCleaningBackend()
    req = ReconstructionRequest(
        request_id="req_t08",
        observations=[Observation(id="obs_clean", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r1", bounds=((-20, -15, -5), (20, 15, 5)), noise_level=0.01)],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert res.candidates[0].metadata.get("selected_filter") == "NO_OP_PRESERVE_DETAILS"
    np.testing.assert_array_equal(res.candidates[0].geometry_ref, pts)
    assert res.evidence_produced[0].evidence_kind == EvidenceKind.ANALYTIC_INFERRED


# ==========================================
# Scenario T09: generated surface provenance never contaminates OBSERVED_SURFACE (F-009)
# ==========================================
def test_t09_generated_surface_provenance():
    pts = _generate_organic_cloud(100)
    backend = PointCloudCompletionBackend()
    req = ReconstructionRequest(
        request_id="req_t09",
        observations=[Observation(id="obs_part", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r_gap", bounds=((-25, -25, 0), (25, 25, 25)), observability=0.3)],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert res.evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS
    assert res.candidates[0].metadata.get("is_generative") is True
    assert res.candidates[0].is_solid is False

    em = EvidenceMap()
    em.add_observation(req.observations[0])
    before_surface_count = len(em.get_surface_cloud())
    if res.evidence_produced:
        assert res.evidence_produced[0].evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS
        em.add_observation(res.evidence_produced[0])
    # Generative points must NOT inflate OBSERVED_SURFACE cloud!
    assert len(em.get_surface_cloud()) == before_surface_count


# ==========================================
# Scenario T10: known dimension invalidation
# ==========================================
def test_t10_known_dimension_revision_invalidation():
    em = EvidenceMap()
    pts = _generate_synthetic_box_cloud(120)
    obs = Observation(id="obs_1", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)
    em.add_observation(obs)
    em.partition_regions()

    cand = Candidate(id="c_old", region_ids=list(em.regions.keys()), revision=1)
    em.register_candidate(cand)

    first_reg = list(em.regions.values())[0]
    em.dirty_regions.add(first_reg.id)
    invalidated = em.get_invalidated_candidates()
    assert "c_old" in invalidated


# ==========================================
# Scenario T11: restart in WAITING_FOR_INPUT & self-asserted bool rejected (F-022)
# ==========================================
def test_t11_restart_in_waiting_for_input(tmp_path: Path):
    pipe = AdaptiveReconstructionPipeline(checkpoint_dir=tmp_path / "ckpt")
    pts = _generate_synthetic_box_cloud(120)
    res = pipe.run(pts, scale_verified=False, max_steps=2, project_revision=7)
    assert res.status == "WAITING_FOR_INPUT"
    assert res.clarification_request is not None
    assert res.clarification_request.accepted_input_kind == "MARKER"
    assert res.clarification_request.expected_revision == 7
    assert bool(res.clarification_request.evidence_snapshot_hash)

    # Self-asserted boolean scale_verified=True without scale_receipt MUST ALSO fail closed!
    res_bool = pipe.run(pts, scale_verified=True, max_steps=2)
    assert res_bool.status == "WAITING_FOR_INPUT"
    assert res_bool.diagnostics.get("scale_warning") == "SELF_ASSERTED_BOOLEAN_REJECTED_REQUIRE_SCALE_RECEIPT"


# ==========================================
# Scenario T12: GPU VRAM budget=0 forces CPU device on RBF baseline (F-020, F-072)
# ==========================================
def test_t12_gpu_oom_offline_no_weights_fallback():
    reg = BackendRegistry(vram_limit_mb=0.0)
    reg.register(RbfDensitySurfaceBackend())
    reg.register(NeuralKernelSurfaceBackend())

    pts = _generate_synthetic_box_cloud(90)
    req = ReconstructionRequest(
        request_id="req_t12",
        observations=[Observation(id="obs_oom", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r_oom", bounds=((-20, -15, -5), (20, 15, 5)))],
    )
    res = reg.execute_backend("rbf_density_baseline", req)
    assert res.status == "SUCCESS"
    assert res.diagnostic_details["device"] == "cpu"
    assert res.diagnostic_details["scheduler_assigned_device"] == "cpu"
    assert res.peak_vram_mb == 0.0
    assert len(res.candidates) == 1

    # Official NKSR with requires_gpu=True cleanly returns UNAVAILABLE / VRAM_BUDGET_EXCEEDED
    res_nksr = reg.execute_backend("neural_kernel_surface", req)
    assert res_nksr.status in ("UNAVAILABLE", "FAILED")


# ==========================================
# Scenario T13: invalid model confidence/option -> strict abstain & no layer 5 fake claim (F-017, F-060)
# ==========================================
def test_t13_local_decision_model_schema_rejection_abstain():
    de = DecisionEngine()
    em = EvidenceMap()
    resp = de._consult_local_decision_model(
        task_type="INVALID_TASK",
        options=["ACTION_A", "ACTION_B"],
        evidence_map=em,
        top_ranked="NON_WHITELISTED_ACTION",
    )
    assert resp.is_abstain is True
    assert resp.model_used is False
    assert resp.layer_used <= 1
    assert "LOCAL_DECISION_MODEL_AFFIRMED" not in resp.reason_codes


# ==========================================
# Scenario T14: cloud disabled offline run under strict egress guard (§0.3)
# ==========================================
def test_t14_cloud_disabled_offline_full_run():
    pipe = AdaptiveReconstructionPipeline()
    pts = _generate_synthetic_box_cloud(120)
    with strict_egress_guard(allow_lan=False):
        res = pipe.run(pts, scale_receipt=_make_scale_receipt(pts), max_steps=3)
    assert res.status in ("COMPLETED", "REVIEW_REQUIRED", "WAITING_FOR_INPUT")
    assert not any("jev" in trace.lower() for trace in res.action_trace)

    # Confirm egress guard genuinely blocks external hosts
    import urllib.request
    with strict_egress_guard(allow_lan=False):
        with pytest.raises(NetworkPolicyViolation):
            from scan2cad_recovery.network_policy import assert_local_url
            assert_local_url("https://api.openai.com/v1/chat/completions")


# ==========================================
# Scenario T15: stop on plateau via pipeline & ranker
# ==========================================
def test_t15_stop_on_no_further_input():
    de = DecisionEngine()
    em = EvidenceMap()
    pts = _generate_synthetic_box_cloud(120)
    obs = Observation(id="obs1", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)
    em.add_observation(obs)
    em.partition_regions()

    de.ranker.record_execution(Action(id="a0", backend_id="b", operation=ActionKind.RUN_BACKEND), loss_after=5.0)
    de.ranker.record_execution(Action(id="a1", backend_id="b", operation=ActionKind.RUN_BACKEND), loss_after=4.998)
    de.ranker.record_execution(Action(id="a2", backend_id="b", operation=ActionKind.RUN_BACKEND), loss_after=4.995)

    assert de.ranker.is_plateau_reached(max_stagnant=2) is True
    resp = de.decide_next_step(em, [], scale_verified=True)
    assert resp.selected_option == "STOP"


# ==========================================
# Scenario T16: invalid solid blocked in evidence map AND pipeline validator (F-003, F-010, F-072)
# ==========================================
def test_t16_invalid_solid_blocked_by_evidence_gate():
    em = EvidenceMap(voxel_size_mm=5.0)
    pts = np.array([[0, 0, 50], [5, 0, 50], [0, 5, 50], [10, 10, 50], [10, 0, 50]], dtype=np.float32)

    # Uncalibrated observation MUST NOT carve free space (F-010)
    uncalib = Observation(
        id="o_uncalib", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN",
        samples=pts, metadata={"camera_position": [0, 0, 0]},
    )
    em.add_observation(uncalib, carve_free_space=True)
    assert em.evaluate_free_space_violations(np.array([[0, 0, 20]], dtype=np.float32)) == 0.0

    # Calibrated observation DOES carve and catches solid filling free-space hole via validate_candidate!
    calib = Observation(
        id="o_calib", asset_hash="calib_sha_" + sha256_of_array(pts), source_kind="FERRET_SCAN",
        sensor_calibration_id="calib_ferret_t16",
        samples=pts + np.array([1.0, 0.0, 0.0], dtype=np.float32),
        metadata={"camera_position": [0, 0, 0]},
    )
    em.add_observation(calib, carve_free_space=True)
    assert em.evaluate_free_space_violations(np.array([[0, 0, 20]], dtype=np.float32)) > 0.0

    # Even a watertight CadQuery solid enclosing free-space [0,0,20] MUST BE REJECTED by validate_candidate!
    import cadquery as cq
    from scan2cad_recovery.adaptive.validation import validate_candidate
    intruding_box = cq.Workplane("XY").box(20, 20, 45).translate((5, 5, 30)).val()
    bad_cand = Candidate(
        id="bad_solid",
        region_ids=list(em.regions.keys()),
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_ref=intruding_box,
        is_solid=True,
        confidence=0.99,
    )
    receipt = validate_candidate(bad_cand, em)
    assert receipt.validation_status == "REJECTED"
    assert receipt.export_eligible is False
    assert bad_cand.is_exportable is False


# ==========================================
# Scenario T17: NBV targets highest uncertainty region & allows 0 gain when covered
# ==========================================
def test_t17_next_best_action_discriminates_competing_reconstructions():
    qe = QuestAdaptiveFusionEngine()
    em = EvidenceMap()
    pts = _generate_synthetic_box_cloud(120)
    obs = Observation(id="o", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)
    em.add_observation(obs)
    regions = em.partition_regions()

    nbv = qe.compute_next_best_view(em, target_regions=regions)
    assert nbv.expected_gain > 0
    assert len(nbv.target_region_ids) > 0


# ==========================================
# Scenario T18: new algorithm reachable in pipeline trace with receipts (F-001, F-002)
# ==========================================
def test_t18_new_algorithm_in_real_workflow_trace():
    pipe = AdaptiveReconstructionPipeline()
    pts = _generate_synthetic_box_cloud(120)
    res = pipe.run(pts, scale_receipt=_make_scale_receipt(pts), max_steps=3)
    assert res.step_count > 0
    assert len(res.action_trace) >= 2
    assert any("STEP_" in item for item in res.action_trace)
    assert len(res.execution_receipts) >= 1
    assert len(pipe.telemetry.records) >= 1


# ==========================================
# Hybrid CAD + Organic Mesh Bridge (B-16, F-015)
# ==========================================
def test_hybrid_cad_mesh_bridge_b16():
    backend = HybridCadMeshBridgeBackend()
    assert backend.probe().available is True
    box_pts = _generate_synthetic_box_cloud(240)
    dome_pts = _generate_organic_cloud(240) + np.array([0, 0, 5.0], dtype=np.float32)
    pts = np.vstack([box_pts, dome_pts])
    req = ReconstructionRequest(
        request_id="req_hybrid",
        observations=[Observation(id="obs_h", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[
            Region(id="r_flat", bounds=((-20, -15, -5), (20, 15, 5)), flags={"FLAT"}),
            Region(id="r_curved", bounds=((-25, -25, 5), (25, 25, 30)), flags={"HIGH_CURVATURE"}),
        ],
    )
    assert backend.applicable(req, req.target_regions[0]) is True
    res = backend.execute(req)
    assert res.status in ("SUCCESS", "PARTIAL")
    assert len(res.candidates) == 1
    cand = res.candidates[0]
    assert cand.representation == CandidateRepresentation.HYBRID_CAD_MESH
    assert cand.metrics.get("volume_mm3", 0) > 0
    assert "measured_seam_gap_mm" in cand.metrics


def test_hybrid_pipeline_e2e(adaptive_reconstruction_ram):
    pipe = AdaptiveReconstructionPipeline()
    box_pts = _generate_synthetic_box_cloud(240)
    dome_pts = _generate_organic_cloud(240)
    combined_pts = np.vstack([box_pts, dome_pts + np.array([0, 0, 5.0], dtype=np.float32)])

    res = pipe.run(combined_pts, scale_receipt=_make_scale_receipt(combined_pts), max_steps=3)
    assert res.step_count > 0
    assert len(res.candidates) > 0
    assert res.active_candidate is not None
    assert len(res.validation_receipts) >= 1


def test_spatial_lod_massive_cloud_a24():
    import time
    rng = np.random.default_rng(42)
    pts = rng.uniform(-40, 40, (1_000_000, 3)).astype(np.float32)
    em = EvidenceMap(voxel_size_mm=2.0)
    obs = Observation(id="massive_obs", asset_hash=sha256_of_array(pts), source_kind="FERRET_SCAN", samples=pts)

    t0 = time.perf_counter()
    em.add_observation(obs, carve_free_space=False)
    elapsed = time.perf_counter() - t0

    assert obs.metadata.get("decimated_from") == 1_000_000
    assert obs.metadata.get("lod_active") is True
    assert len(em.voxels) <= 200_000
    assert elapsed < 3.0


def test_spatial_lod_keeps_first_original_point_and_normal_per_voxel():
    pts = np.array(
        [[1.1, 0, 0], [0, 0, 0], [1.2, 0, 0], [-1, 0, 0], [0, 1, 0]],
        dtype=np.float32,
    )
    normals = np.arange(15, dtype=np.float32).reshape(5, 3)
    em = EvidenceMap(voxel_size_mm=1.0)

    sampled_pts, sampled_normals = em._decimate_cloud_adaptive_lod(
        pts, normals, max_points=2
    )

    np.testing.assert_array_equal(sampled_pts, pts[[3, 4]])
    np.testing.assert_array_equal(sampled_normals, normals[[3, 4]])


def test_tabular_loss_predictor_layer2_parity(tmp_path: Path):
    from scan2cad_recovery.adaptive.decision.learning import ReconstructionStepRecord
    from scan2cad_recovery.adaptive.decision.tabular_predictor import TabularLossPredictor

    pred = TabularLossPredictor()
    f_0 = {"observability": 0.8, "criticality": 0.8, "flags": ["FLAT"], "candidate_count": 0, "is_solid_present": False}
    f_1 = {"observability": 0.8, "criticality": 0.8, "flags": ["FLAT"], "candidate_count": 3, "is_solid_present": True}
    # F-028 parity check: changing candidate_count / is_solid_present MUST alter predict()!
    assert pred.predict(f_0, "VALIDATE") != pred.predict(f_1, "VALIDATE")

    records = [
        ReconstructionStepRecord(
            step_id=f"s_{i}", project_id="p1", timestamp=float(i),
            state_features={"observability": 0.1 * i, "criticality": 0.8, "flags": ["FLAT"]},
            available_actions=["RUN_BACKEND"], chosen_action="RUN_BACKEND",
            action_backend="multi_hypothesis_cad", execution_status="SUCCESS",
            runtime_seconds=0.5, user_seconds=0.0, loss_before=5.0,
            loss_after=5.0 - (0.5 * i), loss_reduction=0.5 * i,
            candidate_count=1, metadata={"is_solid_present": True},
        )
        for i in range(1, 10)
    ]

    fit_receipt = pred.fit(records, l2_reg=0.5)
    assert fit_receipt["trained"] is True
    learned_gain = pred.predict(f_0, "RUN_BACKEND")

    model_file = tmp_path / "loss_model.json"
    pred.save(model_file)
    loaded = TabularLossPredictor.load(model_file)
    assert loaded.model_digest == pred.model_digest
    assert abs(learned_gain - loaded.predict(f_0, "RUN_BACKEND")) < 1e-5


def test_local_model_client_and_dense_mvs():
    from scan2cad_recovery.adaptive.decision.local_model_client import check_ollama_available
    from scan2cad_recovery.adaptive.contracts import FailureCause
    from scan2cad_recovery.adaptive.photogrammetry import PhotogrammetryEngine

    is_available = check_ollama_available(timeout_s=0.5)
    assert isinstance(is_available, bool)

    engine = DecisionEngine()
    test_roi = np.full((120, 120, 3), 150, dtype=np.uint8)
    reg = Region(id="r_defect", bounds=((-10, -10, 0), (10, 10, 5)), observability=0.15)
    diag = engine.diagnose_defect_cause(reg, image_roi=test_roi)
    assert diag.selected_option in {e.value for e in FailureCause}
    if not diag.model_used:
        assert "LOCAL_JEV_INFERRED" not in str(diag.reason_codes)

    photo_engine = PhotogrammetryEngine()
    default_k = np.array([[800.0, 0.0, 320.0], [0.0, 800.0, 240.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    dist = np.zeros(5, dtype=np.float64)
    cam1 = CameraParameters(k_matrix=default_k, dist_coeffs=dist, r_mat=np.eye(3), t_vec=np.zeros((3, 1)), units="mm")
    cam2 = CameraParameters(k_matrix=default_k, dist_coeffs=dist, r_mat=np.eye(3), t_vec=np.array([[100.0], [0.0], [0.0]]), units="mm")

    rng = np.random.default_rng(99)
    img1 = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)
    img2 = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)
    dense_res = photo_engine.triangulate_dense_stereo_views(img1, img2, cam1, cam2)
    assert dense_res.status in ("SUCCESS", "FAILED")
    assert dense_res.points_3d.ndim == 2


def test_candidate_rank_prefers_current_validated_geometry():
    from scan2cad_recovery.adaptive.pipeline import _candidate_rank_key
    mesh = Candidate(id="mesh", representation=CandidateRepresentation.ORGANIC_MESH,
                     validation_status="VALIDATED", metrics={"source_fit_rms_mm": 0.05, "free_space_violation_rate": 0.0})
    solid = Candidate(id="solid", representation=CandidateRepresentation.BREP_SOLID,
                      validation_status="UNVALIDATED", metrics={"source_fit_rms_mm": 0.001, "free_space_violation_rate": 0.0})
    assert _candidate_rank_key(mesh) > _candidate_rank_key(solid)


def test_action_attempt_identity_changes_only_when_evidence_changes():
    from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
    ranker = ActionRanker()
    action = Action(id="one", backend_id="backend", operation=ActionKind.RUN_BACKEND, target_regions=["region"])
    ranker.prepare_evidence(1)
    ranker.record_execution(action, loss_after=5.0, success=False)
    ranker.record_execution(action, loss_after=5.0, success=False)
    assert ranker.is_plateau_reached()
    assert ranker._action_signature(action, 1) in ranker.executed_action_hashes
    ranker.prepare_evidence(2)
    assert not ranker.is_plateau_reached()
    assert ranker._action_signature(action, 2) not in ranker.executed_action_hashes


def test_predictor_rejects_missing_digest_legacy_and_unknown_schema(tmp_path):
    import json
    from scan2cad_recovery.adaptive.decision.tabular_predictor import TabularLossPredictor
    model_file = tmp_path / "predictor.json"
    predictor = TabularLossPredictor()
    predictor.save(model_file)
    current = json.loads(model_file.read_text())
    for bad in (current["weights"], {**current, "schema_version": 999},
                {**current, "model_digest": None}, {**current, "model_digest": "0"*64}):
        model_file.write_text(json.dumps(bad))
        with pytest.raises(ValueError, match="PREDICTOR_"):
            TabularLossPredictor.load(model_file)


def test_calibration_receipt_requires_matching_hash():
    from scan2cad_recovery.adaptive.contracts import validate_scale_receipt
    ok, _, reason = validate_scale_receipt(
        {"status": "USER_CONFIRMED", "scale": 1.0, "units": "mm", "reference_id": "ref"},
        "a"*64,
    )
    assert not ok
    assert reason == "SCALE_RECEIPT_ASSET_HASH_REQUIRED"


def test_registry_uses_scheduler_and_rejects_gpu_only_cpu_fallback(monkeypatch):
    from contextlib import contextmanager
    from scan2cad_recovery.gpu_scheduler import GPUScheduler
    from scan2cad_recovery.adaptive.contracts import (
        BackendResult, CapabilityReport, ResourceEstimate,
    )

    calls = []

    @contextmanager
    def lease(cls, required_vram_mb, **kwargs):
        calls.append((required_vram_mb, kwargs))
        yield "cpu"

    monkeypatch.setattr(GPUScheduler, "lease_vram", classmethod(lease))

    class GpuOnlyBackend:
        def probe(self):
            return CapabilityReport(
                backend_id="gpu_only_probe", available=True, version="1",
                description="GPU-only test backend", supported_representations=[],
                supported_evidence_kinds=[], requires_gpu=True,
            )

        def estimate(self, request):
            return ResourceEstimate(
                estimated_vram_mb=128.1,
                gpu_required=True,
                cpu_fallback_available=False,
            )

        def execute(self, request):
            pytest.fail("A GPU-only backend must not execute without a GPU lease")

    registry = BackendRegistry(vram_limit_mb=1024)
    registry.register(GpuOnlyBackend())
    request = ReconstructionRequest(
        request_id="gpu-admission",
        observations=[],
        target_regions=[],
        vram_budget_mb=512,
    )
    result = registry.execute_backend("gpu_only_probe", request)
    assert calls == [(129, {"client": "adaptive:gpu_only_probe"})]
    assert result.status == "UNAVAILABLE"
    assert result.failure_code == "GPU_LEASE_UNAVAILABLE"
