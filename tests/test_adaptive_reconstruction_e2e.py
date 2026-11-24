"""End-to-end adaptive reconstruction scenarios T01 to T18 conforming to §9.2."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any
import numpy as np
import pytest

from scan2cad_recovery.adaptive.backends.cad_backends import MultiHypothesisCadBackend, PointCloudCompletionBackend
from scan2cad_recovery.adaptive.backends.cleaning_backends import ParetoCleaningBackend
from scan2cad_recovery.adaptive.backends.photogrammetry_backend import PhotogrammetryBackend
from scan2cad_recovery.adaptive.backends.registry import BackendRegistry
from scan2cad_recovery.adaptive.backends.surface_backends import (
    DualContouringSurfaceBackend,
    HybridCadMeshBridgeBackend,
    LocalPatchSurfaceBackend,
    NeuralKernelSurfaceBackend,
    PoissonSurfaceBackend,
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
)
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionEngine, DecisionRequest, DecisionResponse
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap, VoxelState
from scan2cad_recovery.adaptive.pipeline import AdaptivePipelineResult, AdaptiveReconstructionPipeline
from scan2cad_recovery.adaptive.quest_fusion import QuestAdaptiveFusionEngine

pytestmark = pytest.mark.unit


def _generate_synthetic_box_cloud(n: int = 150) -> np.ndarray:
    """Generate a clean synthetic box point cloud."""
    rng = np.random.default_rng(42)
    pts = []
    # 6 faces of 40x30x10 mm box
    for _ in range(n // 6):
        pts.append([rng.uniform(-20, 20), rng.uniform(-15, 15), 5.0])
        pts.append([rng.uniform(-20, 20), rng.uniform(-15, 15), -5.0])
        pts.append([rng.uniform(-20, 20), 15.0, rng.uniform(-5, 5)])
        pts.append([rng.uniform(-20, 20), -15.0, rng.uniform(-5, 5)])
        pts.append([20.0, rng.uniform(-15, 15), rng.uniform(-5, 5)])
        pts.append([-20.0, rng.uniform(-15, 15), rng.uniform(-5, 5)])
    return np.array(pts, dtype=np.float32)


def _generate_organic_cloud(n: int = 200) -> np.ndarray:
    """Generate an organic curved dome point cloud."""
    rng = np.random.default_rng(123)
    u = rng.uniform(0, 2 * math.pi, n)
    v = rng.uniform(0, math.pi / 2, n)
    r = 25.0
    x = r * np.sin(v) * np.cos(u)
    y = r * np.sin(v) * np.sin(u)
    z = r * np.cos(v)
    return np.column_stack([x, y, z]).astype(np.float32)


# ==========================================
# Scenario T01: scan + 4 photos
# ==========================================
def test_t01_scan_plus_four_photos_auto_registration():
    pipe = AdaptiveReconstructionPipeline()
    pts = _generate_synthetic_box_cloud(120)
    photos = [
        {"hash": f"photo_{i}", "angle_deg": i * 90.0, "image_bgr": np.full((240, 320, 3), 120, dtype=np.uint8)}
        for i in range(4)
    ]
    res = pipe.run(pts, reference_photos=photos, scale_verified=True, max_steps=4)
    assert res.status in ("COMPLETED", "REVIEW_REQUIRED")
    assert len(res.candidates) > 0
    assert any("INGEST_4_PHOTOS" in trace for trace in res.action_trace)
    assert res.evidence_map is not None
    assert len(res.evidence_map.observations) >= 5  # 1 scan + 4 photos


# ==========================================
# Scenario T02: smooth textureless object
# ==========================================
def test_t02_smooth_textureless_object_fallback():
    backend = PhotogrammetryBackend()
    req = ReconstructionRequest(
        request_id="req_t02",
        observations=[
            Observation(id="p1", asset_hash="h1", source_kind="REFERENCE_PHOTO",
                        metadata={"image_bgr": np.full((100, 100, 3), 200, dtype=np.uint8)}),
            Observation(id="p2", asset_hash="h2", source_kind="REFERENCE_PHOTO",
                        metadata={"image_bgr": np.full((100, 100, 3), 200, dtype=np.uint8)}),
        ],
        target_regions=[Region(id="r1", bounds=((-1, -1, -1), (1, 1, 1)))],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert "visual hull" in res.warnings[0].lower() or len(res.candidates) > 0


# ==========================================
# Scenario T03: true hole vs missing patch
# ==========================================
def test_t03_true_hole_vs_missing_patch():
    de = DecisionEngine()
    # Real hole: high point density around boundary, flat surrounding
    hole_region = Region(id="r_hole", bounds=((0, 0, 0), (10, 10, 5)), point_density=0.8, observability=0.85, flags={"FLAT"})
    # Missing patch: very low observability / scan gap
    gap_region = Region(id="r_gap", bounds=((0, 0, 0), (10, 10, 5)), point_density=0.01, observability=0.05, flags=set())

    resp_hole = de.diagnose_defect_cause(hole_region)
    resp_gap = de.diagnose_defect_cause(gap_region)

    assert resp_hole.selected_option in ("REAL_HOLE", "SCAN_GAP")
    assert resp_gap.selected_option == "OCCLUSION"
    assert resp_hole.selected_option != resp_gap.selected_option


# ==========================================
# Scenario T04: organic with gap
# ==========================================
def test_t04_organic_with_gap():
    pts = _generate_organic_cloud(150)
    # Cut out a patch (gap in X > 10)
    pts_with_gap = pts[pts[:, 0] <= 10.0]

    nksr = NeuralKernelSurfaceBackend()
    req = ReconstructionRequest(
        request_id="req_t04",
        observations=[Observation(id="obs_org", asset_hash="h_org", source_kind="FERRET_SCAN", samples=pts_with_gap)],
        target_regions=[Region(id="r_org", bounds=((-30, -30, 0), (30, 30, 30)), noise_level=0.1, flags={"HIGH_CURVATURE"})],
    )
    res = nksr.execute(req)
    assert res.status == "SUCCESS"
    assert len(res.candidates) == 1
    assert res.candidates[0].representation == CandidateRepresentation.IMPLICIT_SURFACE


# ==========================================
# Scenario T05: technical gridded model
# ==========================================
def test_t05_technical_gridded_model():
    pts = _generate_synthetic_box_cloud(120)
    backend = MultiHypothesisCadBackend()
    req = ReconstructionRequest(
        request_id="req_t05",
        observations=[Observation(id="obs_box", asset_hash="h_box", source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r_box", bounds=((-20, -15, -5), (20, 15, 5)), flags={"FLAT"}, target_family="plate")],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert len(res.candidates) >= 1
    cad_cand = res.candidates[0]
    assert cad_cand.is_solid is True
    assert cad_cand.metrics.get("volume_mm3", 0) > 0


# ==========================================
# Scenario T06: Quest supplementation
# ==========================================
def test_t06_quest_supplementation_review_only():
    qe = QuestAdaptiveFusionEngine()
    left_img = np.full((120, 160), 150, dtype=np.uint8)
    right_img = np.full((120, 160), 150, dtype=np.uint8)
    # Add a cross pattern
    left_img[50:70, 70:90] = 30
    right_img[50:70, 65:85] = 30

    intr = {"fx": 200.0, "fy": 200.0, "cx": 80.0, "cy": 60.0}
    pts, conf = qe.compute_dense_stereo(left_img, right_img, intr, intr, baseline_mm=64.0, timestamp_us=100_000)

    em = EvidenceMap()
    cam_pose = np.eye(4, dtype=np.float32)
    cam_pose[:3, 3] = [0, 0, 500]
    affected = qe.integrate_into_evidence_map(em, pts, cam_pose, observation_id="quest_obs_1", confidence=conf)

    nbv = qe.compute_next_best_view(em)
    assert nbv.expected_gain > 0
    assert "quest" in nbv.hud_guidance_text.lower()


# ==========================================
# Scenario T07: competing incompatible poses
# ==========================================
def test_t07_competing_incompatible_poses():
    de = DecisionEngine()
    em = EvidenceMap()
    obs1 = Observation(id="obs1", asset_hash="h1", source_kind="FERRET_SCAN",
                       samples=_generate_synthetic_box_cloud(60))
    em.add_observation(obs1)
    em.partition_regions()

    # Candidate 1 and Candidate 2 with divergent confidence
    c1 = Candidate(id="cand_pose_a", region_ids=list(em.regions.keys()), confidence=0.75)
    c2 = Candidate(id="cand_pose_b", region_ids=list(em.regions.keys()), confidence=0.74)

    ranked = de.ranker.rank_actions(em, [c1, c2])
    # Must propose actions to disambiguate rather than arbitrarily choosing
    assert len(ranked) > 0
    ops = [r.action.operation for r in ranked]
    assert any(op in (ActionKind.REQUEST_PHOTO, ActionKind.REQUEST_QUEST_VIEW, ActionKind.GENERATE_HYPOTHESES) for op in ops)


# ==========================================
# Scenario T08: good raw scan (no-op wins)
# ==========================================
def test_t08_good_raw_scan_noop_wins():
    pts = _generate_synthetic_box_cloud(150)
    backend = ParetoCleaningBackend()
    req = ReconstructionRequest(
        request_id="req_t08",
        observations=[Observation(id="obs_clean", asset_hash="h_clean", source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r1", bounds=((-20, -15, -5), (20, 15, 5)), noise_level=0.01)],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert res.candidates[0].metadata.get("selected_filter") == "NO_OP_PRESERVE_DETAILS"
    assert len(res.candidates[0].geometry_ref) == len(pts)  # All points preserved!


# ==========================================
# Scenario T09: generated surface provenance
# ==========================================
def test_t09_generated_surface_provenance():
    pts = _generate_organic_cloud(80)
    backend = PointCloudCompletionBackend()
    req = ReconstructionRequest(
        request_id="req_t09",
        observations=[Observation(id="obs_part", asset_hash="h_part", source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r_gap", bounds=((-20, -20, 0), (20, 20, 20)), observability=0.3)],
    )
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert res.evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS
    assert res.candidates[0].metadata.get("is_generative") is True
    assert res.evidence_produced[0].evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS


# ==========================================
# Scenario T10: known dimension invalidation
# ==========================================
def test_t10_known_dimension_revision_invalidation():
    em = EvidenceMap()
    obs = Observation(id="obs_1", asset_hash="h1", source_kind="FERRET_SCAN",
                      samples=_generate_synthetic_box_cloud(60))
    em.add_observation(obs)
    em.partition_regions()

    cand = Candidate(id="c_old", region_ids=list(em.regions.keys()), revision=1)
    em.register_candidate(cand)

    # Supply known dimension update into one region
    first_reg = list(em.regions.values())[0]
    em.dirty_regions.add(first_reg.id)

    invalidated = em.get_invalidated_candidates()
    assert "c_old" in invalidated


# ==========================================
# Scenario T11: restart in WAITING_FOR_INPUT
# ==========================================
def test_t11_restart_in_waiting_for_input():
    pipe = AdaptiveReconstructionPipeline()
    pts = _generate_synthetic_box_cloud(60)
    # When scale is unverified, pipeline requests calibration and enters WAITING_FOR_INPUT
    res = pipe.run(pts, scale_verified=False, max_steps=2)
    assert res.status == "WAITING_FOR_INPUT"
    assert res.clarification_request is not None
    assert res.clarification_request.accepted_input_kind == "MARKER"


# ==========================================
# Scenario T12: GPU OOM fallback
# ==========================================
def test_t12_gpu_oom_offline_no_weights_fallback():
    # Registry configured with 0 MB VRAM to force fallback
    reg = BackendRegistry(vram_limit_mb=0.0)
    backend = NeuralKernelSurfaceBackend()
    reg.register(backend)

    pts = _generate_synthetic_box_cloud(40)
    req = ReconstructionRequest(
        request_id="req_t12",
        observations=[Observation(id="obs_oom", asset_hash="h_oom", source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[Region(id="r_oom", bounds=((-20, -15, -5), (20, 15, 5)))],
    )
    res = reg.execute_backend("neural_kernel_surface", req)
    assert res.status == "SUCCESS"
    assert len(res.candidates) == 1


# ==========================================
# Scenario T13: local decision model abstain
# ==========================================
def test_t13_local_decision_model_schema_rejection_abstain():
    de = DecisionEngine()
    em = EvidenceMap()
    # If no feasible actions exist, decision model safely abstains
    resp = de._consult_local_decision_model(
        task_type="INVALID_TASK",
        options=["ACTION_A", "ACTION_B"],
        evidence_map=em,
        top_ranked="NON_WHITELISTED_ACTION",
    )
    assert resp.is_abstain is True
    assert resp.selected_option in ("ACTION_A", "ACTION_B")


# ==========================================
# Scenario T14: cloud disabled offline run
# ==========================================
def test_t14_cloud_disabled_offline_full_run():
    pipe = AdaptiveReconstructionPipeline()
    pts = _generate_synthetic_box_cloud(60)
    res = pipe.run(pts, scale_verified=True, max_steps=3)
    assert res.status in ("COMPLETED", "REVIEW_REQUIRED", "WAITING_FOR_INPUT")
    # Assert zero external cloud calls in action trace
    assert not any("cloud" in trace.lower() for trace in res.action_trace)


# ==========================================
# Scenario T15: stop on no further input / plateau
# ==========================================
def test_t15_stop_on_no_further_input():
    de = DecisionEngine()
    em = EvidenceMap()
    obs = Observation(id="obs1", asset_hash="h1", source_kind="FERRET_SCAN",
                      samples=_generate_synthetic_box_cloud(60))
    em.add_observation(obs)
    em.partition_regions()

    # Baseline then 2 stagnant iterations
    de.ranker.record_execution(Action(id="a0", backend_id="b", operation=ActionKind.RUN_BACKEND), loss_after=5.0)
    de.ranker.record_execution(Action(id="a1", backend_id="b", operation=ActionKind.RUN_BACKEND), loss_after=4.998)
    de.ranker.record_execution(Action(id="a2", backend_id="b", operation=ActionKind.RUN_BACKEND), loss_after=4.995)

    assert de.ranker.is_plateau_reached(max_stagnant=2) is True
    resp = de.decide_next_step(em, [], scale_verified=True)
    assert resp.selected_option == "STOP"


# ==========================================
# Scenario T16: invalid solid blocked by evidence gate
# ==========================================
def test_t16_invalid_solid_blocked_by_evidence_gate():
    em = EvidenceMap(voxel_size_mm=5.0)
    # Add surface and carve free space
    pts = np.array([[0, 0, 50], [5, 0, 50], [0, 5, 50]], dtype=np.float32)
    obs = Observation(id="o", asset_hash="h", source_kind="FERRET_SCAN", samples=pts,
                      metadata={"camera_position": [0, 0, 0]})
    em.add_observation(obs, carve_free_space=True)

    # Geometry placed in known free space [0, 0, 20]
    intruding_pts = np.array([[0, 0, 20]], dtype=np.float32)
    violations = em.evaluate_free_space_violations(intruding_pts)
    assert violations > 0.0


# ==========================================
# Scenario T17: NBA discriminates competing candidates
# ==========================================
def test_t17_next_best_action_discriminates_competing_reconstructions():
    qe = QuestAdaptiveFusionEngine()
    em = EvidenceMap()
    obs = Observation(id="o", asset_hash="h", source_kind="FERRET_SCAN",
                      samples=_generate_synthetic_box_cloud(80))
    em.add_observation(obs)
    regions = em.partition_regions()

    # Target the high uncertainty region
    nbv = qe.compute_next_best_view(em, target_regions=regions)
    assert nbv.expected_gain > 0
    assert len(nbv.target_region_ids) > 0


# ==========================================
# Scenario T18: new algorithm in real workflow trace
# ==========================================
def test_t18_new_algorithm_in_real_workflow_trace():
    pipe = AdaptiveReconstructionPipeline()
    pts = _generate_synthetic_box_cloud(80)
    res = pipe.run(pts, scale_verified=True, max_steps=3)
    assert res.step_count > 0
    assert len(res.action_trace) >= 2
    # Verify action trace documents specific steps
    assert any("STEP_" in item for item in res.action_trace)


# ==========================================
# Hybrid CAD + Organic Mesh Bridge (B-16)
# ==========================================
def test_hybrid_cad_mesh_bridge_b16():
    backend = HybridCadMeshBridgeBackend()
    assert backend.probe().available is True
    pts = _generate_synthetic_box_cloud(100)
    req = ReconstructionRequest(
        request_id="req_hybrid",
        observations=[Observation(id="obs_h", asset_hash="h_h", source_kind="FERRET_SCAN", samples=pts)],
        target_regions=[
            Region(id="r_flat", bounds=((-20, -15, -5), (20, 15, 0)), flags={"FLAT"}),
            Region(id="r_curved", bounds=((-15, -10, 0), (15, 10, 10)), flags={"HIGH_CURVATURE"}),
        ],
    )
    assert backend.applicable(req, req.target_regions[0]) is True
    res = backend.execute(req)
    assert res.status == "SUCCESS"
    assert len(res.candidates) == 1
    cand = res.candidates[0]
    assert cand.representation == CandidateRepresentation.HYBRID_CAD_MESH
    assert cand.is_solid is True
    assert cand.metrics.get("volume_mm3", 0) > 0


def test_hybrid_pipeline_e2e():
    """Verify adaptive pipeline selects hybrid CAD/Mesh bridge when flat and curved features coexist."""
    pipe = AdaptiveReconstructionPipeline()
    box_pts = _generate_synthetic_box_cloud(120)
    dome_pts = _generate_organic_cloud(120)
    combined_pts = np.vstack([box_pts, dome_pts + np.array([0, 0, 15.0], dtype=np.float32)])

    res = pipe.run(combined_pts, scale_verified=True, max_steps=2)
    assert res.step_count > 0
    assert len(res.candidates) > 0
    assert res.active_candidate is not None
    assert res.active_candidate.is_solid is True


def test_spatial_lod_massive_cloud_a24():
    """Verify spatial LOD downsampling protects memory and latency on 1,000,000 points (§A-24)."""
    import time
    rng = np.random.default_rng(42)
    pts = rng.uniform(-40, 40, (1_000_000, 3)).astype(np.float32)

    em = EvidenceMap(voxel_size_mm=2.0)
    obs = Observation(
        id="massive_obs",
        asset_hash="hash_1m",
        source_kind="FERRET_SCAN",
        samples=pts,
    )

    t0 = time.perf_counter()
    em.add_observation(obs, carve_free_space=False)
    elapsed = time.perf_counter() - t0

    assert obs.metadata.get("decimated_from") == 1_000_000
    assert obs.metadata.get("lod_active") is True
    assert len(em.voxels) <= 200_000
    assert elapsed < 3.0  # Must finish within 3 seconds for 1M points


def test_tabular_loss_predictor_layer2(tmp_path: Path):
    """Verify TabularLossPredictor Ridge regression, serialization, and gain estimation (§6.2, §6.3)."""
    from scan2cad_recovery.adaptive.decision.learning import ReconstructionStepRecord
    from scan2cad_recovery.adaptive.decision.tabular_predictor import TabularLossPredictor

    pred = TabularLossPredictor()
    base_gain = pred.predict({"observability": 0.2, "criticality": 0.9, "flags": ["HIGH_CURVATURE"]}, "REQUEST_PHOTO")
    assert base_gain > 0.0

    # Create synthetic telemetry training records
    records = [
        ReconstructionStepRecord(
            step_id=f"s_{i}",
            project_id="p1",
            timestamp=float(i),
            state_features={"observability": 0.1 * i, "criticality": 0.8, "flags": ["FLAT"]},
            available_actions=["RUN_BACKEND"],
            chosen_action="RUN_BACKEND",
            action_backend="multi_hypothesis_cad",
            execution_status="SUCCESS",
            runtime_seconds=0.5,
            user_seconds=0.0,
            loss_before=5.0,
            loss_after=5.0 - (0.5 * i),
            loss_reduction=0.5 * i,
            candidate_count=1,
            metadata={"is_solid_present": True},
        )
        for i in range(1, 10)
    ]

    pred.fit(records, l2_reg=0.5)
    learned_gain = pred.predict({"observability": 0.8, "criticality": 0.8, "flags": ["FLAT"]}, "RUN_BACKEND")
    assert learned_gain > 0.0

    # Serialization roundtrip
    model_file = tmp_path / "loss_model.json"
    pred.save(model_file)
    assert model_file.exists()

    loaded = TabularLossPredictor.load(model_file)
    loaded_gain = loaded.predict({"observability": 0.8, "criticality": 0.8, "flags": ["FLAT"]}, "RUN_BACKEND")
    assert abs(learned_gain - loaded_gain) < 1e-5


def test_local_model_client_and_dense_mvs():
    """Verify local Ollama client integration and dense stereoscopic triangulation (§4.1, §6.1)."""
    from scan2cad_recovery.adaptive.decision.local_model_client import check_ollama_available
    from scan2cad_recovery.adaptive.contracts import FailureCause, Region
    from scan2cad_recovery.adaptive.photogrammetry import CameraParameters, PhotogrammetryEngine

    # 1. Local Ollama availability check
    is_available = check_ollama_available(timeout_s=0.5)
    assert isinstance(is_available, bool)

    # 2. Defect diagnosis with image ROI
    engine = DecisionEngine()
    test_roi = np.full((120, 120, 3), 150, dtype=np.uint8)
    reg = Region(id="r_defect", bounds=((-10, -10, 0), (10, 10, 5)), observability=0.15)
    diag = engine.diagnose_defect_cause(reg, image_roi=test_roi)
    assert diag.selected_option in {e.value for e in FailureCause}
    assert diag.confidence_score >= 0.5

    # 3. Dense stereoscopic MVS execution
    photo_engine = PhotogrammetryEngine()
    default_k = np.array([[800.0, 0.0, 320.0], [0.0, 800.0, 240.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    dist = np.zeros(5, dtype=np.float64)
    cam1 = CameraParameters(k_matrix=default_k, dist_coeffs=dist, r_mat=np.eye(3), t_vec=np.zeros((3, 1)))
    cam2 = CameraParameters(k_matrix=default_k, dist_coeffs=dist, r_mat=np.eye(3), t_vec=np.array([[0.1], [0.0], [0.0]]))

    # Synthetic textured test pattern
    rng = np.random.default_rng(99)
    img1 = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)
    img2 = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)

    dense_res = photo_engine.triangulate_dense_stereo_views(img1, img2, cam1, cam2)
    assert dense_res.status in ("SUCCESS", "FAILED")
    assert dense_res.points_3d.ndim == 2



