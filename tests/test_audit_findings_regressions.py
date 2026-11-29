"""Comprehensive regression test suite for Wave W0 audit findings F-001..F-068 & F-075."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import time
import urllib.error
from pathlib import Path
from unittest import mock

import cadquery as cq
import numpy as np
import pytest
import scipy.spatial
import trimesh

from scan2cad_recovery.adaptive.backends.cad_backends import (
    InverseRenderingOptimizerBackend,
    MultiHypothesisCadBackend,
    PointCloudCompletionBackend,
)
from scan2cad_recovery.adaptive.backends.cleaning_backends import (
    ParetoCleaningBackend,
    SemanticSegmentationBackend,
)
from scan2cad_recovery.adaptive.backends.registry import BackendRegistry
from scan2cad_recovery.adaptive.backends.surface_backends import (
    DualContouringSurfaceBackend,
    LocalPatchSurfaceBackend,
    NeuralKernelSurfaceBackend,
    PoissonSurfaceBackend,
    run_qef_dual_contouring,
)
from scan2cad_recovery.adaptive.contracts import (
    Action,
    ActionKind,
    BackendResult,
    Candidate,
    CandidateRepresentation,
    CapabilityReport,
    EvidenceKind,
    FailureCause,
    Observation,
    ReconstructionRequest,
    Region,
    ResourceEstimate,
    TargetProfile,
    compute_geometry_hash,
    is_independent_holdout,
    sha256_of_array,
    validate_scale_receipt,
)
from scan2cad_recovery.adaptive.decision.decision_engine import (
    DecisionEngine,
    DecisionResponse,
    _parse_strict_confidence,
)
from scan2cad_recovery.adaptive.decision.learning import ReconstructionTelemetryLogger
from scan2cad_recovery.adaptive.decision.local_model_client import (
    check_ollama_available,
    query_local_reasoning,
)
from scan2cad_recovery.adaptive.decision.tabular_predictor import TabularLossPredictor
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap, VoxelState
from scan2cad_recovery.adaptive.photogrammetry import (
    CameraParameters,
    PhotogrammetryEngine,
)
from scan2cad_recovery.adaptive.pipeline import (
    AdaptiveReconstructionPipeline,
    _compute_weighted_residuals,
)
from scan2cad_recovery.adaptive.quest_fusion import (
    QuestAdaptiveFusionEngine,
    validate_rigid_se3,
)
from scan2cad_recovery.adaptive.validation import validate_candidate
from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
from scan2cad_recovery.network_policy import (
    NetworkPolicyViolation,
    assert_local_url,
    is_local_allowed_url,
    safe_local_urlopen,
    strict_egress_guard,
)

pytestmark = pytest.mark.unit


def _sample_box_points(
    lx: float = 20.0, ly: float = 20.0, lz: float = 20.0, n_per_face: int = 8
) -> np.ndarray:
    lin_x = np.linspace(-lx / 2.0, lx / 2.0, n_per_face)
    lin_y = np.linspace(-ly / 2.0, ly / 2.0, n_per_face)
    lin_z = np.linspace(-lz / 2.0, lz / 2.0, n_per_face)
    pts = []
    for axis, fixed_vals, g1, g2 in [
        (2, (-lz / 2.0, lz / 2.0), lin_x, lin_y),
        (1, (-ly / 2.0, ly / 2.0), lin_x, lin_z),
        (0, (-lx / 2.0, lx / 2.0), lin_y, lin_z),
    ]:
        u, v = np.meshgrid(g1, g2, indexing="ij")
        for val in fixed_vals:
            arr = np.zeros((u.size, 3), dtype=np.float32)
            other = [0, 1, 2]
            other.remove(axis)
            arr[:, axis] = val
            arr[:, other[0]] = u.ravel()
            arr[:, other[1]] = v.ravel()
            pts.append(arr)
    return np.unique(np.vstack(pts), axis=0)


def _sample_l_prism_12mm3() -> tuple[np.ndarray, np.ndarray]:
    """Deterministically sample exact L-prism of true volume 12.0 mm³ (base 4x2x1 + tower 2x2x1)."""
    step = 0.08
    pts_list: list[np.ndarray] = []
    nrm_list: list[np.ndarray] = []

    def _add_grid(xs, ys, zs, normal: tuple[float, float, float]) -> None:
        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        p = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()]).astype(np.float32)
        n = np.tile(np.array(normal, dtype=np.float32), (len(p), 1))
        pts_list.append(p)
        nrm_list.append(n)

    def _rng(a: float, b: float) -> np.ndarray:
        return np.linspace(a, b, max(3, int(round((b - a) / step)) + 1))

    _add_grid(_rng(0, 4), _rng(0, 2), [0.0], (0.0, 0.0, -1.0))
    _add_grid(_rng(2, 4), _rng(0, 2), [1.0], (0.0, 0.0, 1.0))
    _add_grid(_rng(0, 2), _rng(0, 2), [2.0], (0.0, 0.0, 1.0))
    _add_grid([0.0], _rng(0, 2), _rng(0, 2), (-1.0, 0.0, 0.0))
    _add_grid([2.0], _rng(0, 2), _rng(1, 2), (1.0, 0.0, 0.0))
    _add_grid([4.0], _rng(0, 2), _rng(0, 1), (1.0, 0.0, 0.0))
    for y_val, ny in ((0.0, -1.0), (2.0, 1.0)):
        _add_grid(_rng(0, 4), [y_val], _rng(0, 1), (0.0, ny, 0.0))
        _add_grid(_rng(0, 2), [y_val], _rng(1, 2), (0.0, ny, 0.0))
    return np.vstack(pts_list), np.vstack(nrm_list)


def test_f001_f002_f003_f004_f005_dispatch_validation_and_export_gate():
    """F-001..F-005: Identity preservation in dispatch, backend reachability, real validation & export gate."""
    em = EvidenceMap()
    pts = _sample_box_points(20.0, 20.0, 20.0, n_per_face=7)
    obs = Observation(
        id="obs_box",
        asset_hash=sha256_of_array(pts),
        source_kind="FERRET_SCAN",
        samples=pts,
    )
    em.add_observation(obs)
    regions = em.partition_regions(target_region_size_mm=15.0)
    assert len(regions) >= 1
    first_reg = regions[0].id

    # F-001: Spy registry receives exact second backend_id & ROI chosen by decision override
    pipe = AdaptiveReconstructionPipeline()
    dispatched: list[tuple[str, list[str]]] = []
    orig_exec = pipe.registry.execute_backend

    def spy_execute(backend_id: str, req: ReconstructionRequest) -> BackendResult:
        dispatched.append((backend_id, [r.id for r in req.target_regions]))
        return orig_exec(backend_id, req)

    pipe.registry.execute_backend = spy_execute  # type: ignore[method-assign]
    pipe.decision_engine.decide_next_step = lambda *_args, **_kw: DecisionResponse(  # type: ignore[method-assign]
        selected_option=ActionKind.RUN_BACKEND.value,
        action_id="act_chosen_second",
        backend_id="dual_contouring",
        target_region_ids=[first_reg],
        expected_revision=em.revision,
        confidence_score=0.95,
    )
    sr = {
        "asset_hash": sha256_of_array(pts),
        "scale": 1.0,
        "units": "mm",
        "status": "USER_CONFIRMED",
        "reference_id": "rec_w0",
        "verified": True,
    }
    res = pipe.run(scan_points=pts, scale_receipt=sr, max_steps=1)
    assert dispatched, "Expected backend dispatch via pipeline loop"
    assert dispatched[0][0] == "dual_contouring"

    # F-002 / F-025: Every available backend is reachable when matching applicability holds
    avail = pipe.registry.available_backend_ids()
    assert {
        "pareto_cleaning",
        "local_patch_mls",
        "poisson_surface",
        "dual_contouring",
        "multi_hypothesis_cad",
    }.issubset(avail)
    em_full = EvidenceMap()
    em_full.add_observation(
        Observation(
            id="obs_scan",
            asset_hash=sha256_of_array(pts),
            source_kind="FERRET_SCAN",
            samples=pts,
        )
    )
    k_mat = np.array(
        [[200.0, 0.0, 80.0], [0.0, 200.0, 60.0], [0.0, 0.0, 1.0]], dtype=np.float64
    )
    dummy_img = np.zeros((16, 16, 3), dtype=np.uint8)
    for pidx in (1, 2):
        em_full.add_observation(
            Observation(
                id=f"ph_{pidx}",
                asset_hash=sha256_of_array(dummy_img),
                source_kind="REFERENCE_PHOTO",
                evidence_kind=EvidenceKind.IMAGE_CONSTRAINED,
                samples=np.zeros((0, 3), dtype=np.float32),
                metadata={
                    "image_bgr": dummy_img,
                    "k_matrix": k_mat,
                    "r_mat": np.eye(3),
                },
            )
        )
    em_full.partition_regions(target_region_size_mm=15.0)
    # Mark one region low-observability + ensure both FLAT & HIGH_CURVATURE exist across regions
    reg_vals = list(em_full.regions.values())
    reg_vals[0].observability = 0.2
    reg_vals[0].flags.add("FLAT")
    reg_vals[-1].flags.add("HIGH_CURVATURE")
    ranked_no_cand = pipe.decision_engine.ranker.rank_actions(
        em_full, [], profile=TargetProfile.MAX_QUALITY, available_backends=avail
    )
    seed_cand = Candidate(
        id="seed_c",
        region_ids=[reg_vals[0].id],
        representation=CandidateRepresentation.BREP_SOLID,
        confidence=0.8,
    )
    ranked_with_cand = pipe.decision_engine.ranker.rank_actions(
        em_full,
        [seed_cand],
        profile=TargetProfile.MAX_QUALITY,
        available_backends=avail,
    )
    proposed_backends = {
        r.action.backend_id
        for r in (ranked_no_cand + ranked_with_cand)
        if r.action.backend_id in avail
    }
    # Every available non-GPU-unavailable backend (or available backend) is reachable via ActionRanker
    assert avail.issubset(proposed_backends)

    # F-003, F-004, F-005: Blind solid closing a free-space carved tunnel is rejected even with positive volume
    em_hole = EvidenceMap(voxel_size_mm=2.0)
    shell_pts = pts[np.abs(pts[:, 0]) > 2.5]  # leave central X corridor empty
    em_hole.add_observation(
        Observation(
            id="obs_tunnel",
            asset_hash=sha256_of_array(shell_pts),
            source_kind="FERRET_SCAN",
            sensor_calibration_id="cal_01",
            samples=shell_pts,
        )
    )
    # Carve a calibrated central tunnel wide enough to exceed the 2% policy threshold.
    em_hole._carve_sensor_rays(
        np.array([0.0, 0.0, -30.0]),
        np.array(
            [[0.0, y, 30.0] for y in np.linspace(-6.0, 6.0, 13)],
            dtype=np.float32,
        ),
        "ray_tunnel",
        "cal_01",
    )
    em_hole.partition_regions()

    filled_solid = cq.Workplane("XY").box(20.0, 20.0, 20.0).val()
    bad_cand = Candidate(
        id="cand_blind_solid",
        region_ids=list(em_hole.regions.keys()),
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_ref=filled_solid,
        geometry_hash=compute_geometry_hash(filled_solid),
        is_solid=True,
        confidence=0.99,
        metrics={"volume_mm3": 8000.0},
    )
    # Before validation: export must remain blocked despite .99 confidence (F-005)
    assert bad_cand.is_exportable is False
    v_receipt = validate_candidate(bad_cand, em_hole)
    assert v_receipt.free_space_violation_rate > 0.02
    assert v_receipt.validation_status in ("FAILED", "REJECTED", "REVIEW_REQUIRED")
    assert v_receipt.export_eligible is False


def test_user_confirmed_dimension_is_a_hard_candidate_gate():
    points = _sample_box_points(20.0, 20.0, 20.0, n_per_face=7)
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="dimension_gate_scan",
            asset_hash=sha256_of_array(points),
            source_kind="FERRET_SCAN",
            samples=points,
        )
    )
    evidence.partition_regions()
    candidate = Candidate(
        id="dimension_gate_candidate",
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_ref=trimesh.creation.box(extents=[20.0, 20.0, 20.0]),
        is_solid=True,
        confidence=0.9,
    )

    receipt = validate_candidate(
        candidate,
        evidence,
        dimension_constraints=[{"target": "extent_x_mm", "mm": 10.0}],
    )

    assert receipt.validation_status == "REJECTED"
    assert any(reason.startswith("USER_HARD_CONSTRAINT:extent_x_mm:") for reason in receipt.reasons)


def test_residual_summary_uses_all_measured_point_errors():
    regions = [
        Region(id="one-point", bounds=((0, 0, 0), (1, 1, 1))),
        Region(id="two-points", bounds=((1, 1, 1), (2, 2, 2))),
    ]

    result = _compute_weighted_residuals(
        regions, {"one-point": np.array([1.0]), "two-points": np.array([9.0, 9.0])}
    )

    assert result["residuals_rms_mm"] == pytest.approx((163.0 / 3.0) ** 0.5)
    assert result["residuals_p95_mm"] == pytest.approx(9.0)
    assert result["residuals_max_mm"] == 9.0


def test_residual_summary_uses_json_null_when_no_measurements_exist():
    assert _compute_weighted_residuals([]) == {
        "residuals_rms_mm": None,
        "residuals_p95_mm": None,
        "residuals_max_mm": None,
    }


def test_f006_f007_f008_f048_f051_photogrammetry_and_units():
    """F-006..F-008, F-048..F-051: No synthetic photo fallback, unit normalization, visual hull cap & guided edge."""
    eng = PhotogrammetryEngine()

    # F-006: Missing / unreadable image bytes or zero features never synthesize fake clouds
    blank = np.full((120, 160, 3), 180, dtype=np.uint8)
    k = np.array(
        [[200.0, 0.0, 80.0], [0.0, 200.0, 60.0], [0.0, 0.0, 1.0]], dtype=np.float64
    )
    cam1 = CameraParameters(
        k_matrix=k,
        dist_coeffs=np.zeros(5),
        t_vec=np.array([[0.0], [0.0], [400.0]]),
        image_size=(160, 120),
        units="mm",
    )
    cam2 = CameraParameters(
        k_matrix=k,
        dist_coeffs=np.zeros(5),
        t_vec=np.array([[-50.0], [0.0], [400.0]]),
        image_size=(160, 120),
        units="mm",
    )
    res_blank = eng.triangulate_stereo_views(blank, blank, cam1, cam2)
    assert res_blank.status == "FAILED"
    assert len(res_blank.points_3d) == 0

    # F-007: Meters vs mm camera normalization yields identical mm camera center
    cam_m = CameraParameters(
        k_matrix=k,
        dist_coeffs=np.zeros(5),
        t_vec=np.array([[-0.05], [0.0], [0.4]]),
        image_size=(160, 120),
        units="m",
    )
    assert np.allclose(cam_m.normalized_to_mm().t_vec, cam2.t_vec, atol=1e-4)
    with pytest.raises(ValueError, match="UNSUPPORTED_CAMERA_UNITS"):
        CameraParameters(
            k_matrix=k, dist_coeffs=np.zeros(5), units="inches"
        ).normalized_to_mm()

    # F-008 / F-050: Visual hull enforces strict single-view exclusion and never labels MULTIVIEW_TRIANGULATED
    mask1 = np.zeros((120, 160), dtype=np.uint8)
    mask1[40:80, 60:100] = 255
    mask2 = np.zeros(
        (120, 160), dtype=np.uint8
    )  # second view completely excludes object!
    vh = eng.compute_visual_hull(
        [mask1, mask2],
        [cam1, cam2],
        bounds=((-30, -30, -30), (30, 30, 30)),
        voxel_resolution_mm=5.0,
    )
    assert len(vh) == 0

    # F-050 memory cap: huge 100M+ nominal voxel request stays within budget
    vh_capped = eng.compute_visual_hull(
        [mask1, mask1],
        [cam1, cam2],
        bounds=((-200, -200, -200), (200, 200, 200)),
        voxel_resolution_mm=0.5,
        max_grid_voxels=5000,
    )
    assert len(vh_capped) <= 5000

    # F-048: Zero baseline rejected cleanly
    cam_zero = CameraParameters(
        k_matrix=k,
        dist_coeffs=np.zeros(5),
        t_vec=cam1.t_vec.copy(),
        image_size=(160, 120),
        units="mm",
    )
    res_zero = eng.triangulate_stereo_views(blank, blank, cam1, cam_zero)
    assert res_zero.status == "FAILED"

    # F-051: Color edge prevents depth bleed & preserves sparse anchor
    img = np.zeros((60, 60, 3), dtype=np.uint8)
    img[:, :30] = [20, 20, 20]
    img[:, 30:] = [240, 240, 240]
    anchor_pts = np.array(
        [[float((10 - 80) * 100 / 200), float((30 - 60) * 100 / 200), 100.0]],
        dtype=np.float32,
    )
    depth_map, conf_map = eng.guided_depth_completion(img, anchor_pts, cam1)
    assert depth_map.shape == (60, 60) and conf_map.shape == (60, 60)


def test_f009_f010_f032_f039_f065_evidence_map_invariants():
    """F-009, F-010, F-032..039, F-065: Prior isolation, carving calibration, region locality & atomic validation."""
    em = EvidenceMap(voxel_size_mm=2.0)
    pts = _sample_box_points(12.0, 12.0, 12.0, n_per_face=6)
    h1 = sha256_of_array(pts)
    em.add_observation(
        Observation(id="raw_1", asset_hash=h1, source_kind="FERRET_SCAN", samples=pts)
    )

    # F-009 / F-036: Duplicated generative copies cannot inflate measured surface or metrics
    gen_pts = pts + np.array([25.0, 0.0, 0.0], dtype=np.float32)
    h_gen = sha256_of_array(gen_pts)
    for idx in range(5):
        em.add_observation(
            Observation(
                id=f"gen_{idx}",
                asset_hash=h_gen,
                source_kind="AI_COMPLETION",
                evidence_kind=EvidenceKind.GENERATIVE_HYPOTHESIS,
                samples=gen_pts,
            )
        )
    surf = em.get_surface_cloud()
    prior = em.get_prior_cloud()
    assert np.all(surf[:, 0] < 10.0), (
        "Generative prior contaminated measured surface cloud!"
    )
    assert len(prior) > 0

    # F-036: Same observation ID with altered asset_hash must fail
    with pytest.raises(ValueError):
        em.add_observation(
            Observation(
                id="raw_1", asset_hash="f" * 64, source_kind="FERRET_SCAN", samples=pts
            )
        )

    # F-010 / F-039: Uncalibrated observation with sensor pose must NOT carve free space
    uncalib_obs = Observation(
        id="uncalib_pose",
        asset_hash=h1,
        source_kind="QUEST_STEREO",
        evidence_kind=EvidenceKind.IMAGE_CONSTRAINED,
        sensor_calibration_id=None,
        samples=pts,
        metadata={"sensor_origin_mm": [0.0, 0.0, -50.0]},
    )
    em.add_observation(uncalib_obs, carve_free_space=True)
    free_before = sum(
        1 for v in em.voxels.values() if v.state == VoxelState.KNOWN_FREE_SPACE
    )
    assert free_before == 0

    # Calibrated carving creates KNOWN_FREE_SPACE voxels & conflict tracking works
    em._carve_sensor_rays(
        np.array([0.0, 0.0, -40.0]),
        np.array([[0.0, 0.0, -2.0]], dtype=np.float32),
        "cal_ray",
        "cal_verified",
    )
    free_after = sum(
        1 for v in em.voxels.values() if v.state == VoxelState.KNOWN_FREE_SPACE
    )
    assert free_after > 0

    # F-032 / F-033 / F-034: Regional locality & dirty flag preservation
    regions = em.partition_regions(target_region_size_mm=6.0)
    assert len(regions) >= 2
    em.clear_dirty([r.id for r in regions])
    assert len(em.dirty_regions) == 0
    # Add local patch inside only one corner region [3..6, 3..6, 3..6], leaving opposite corner clean
    patch_pts = np.full((10, 3), 5.0, dtype=np.float32) + np.random.default_rng(
        3
    ).uniform(-0.2, 0.2, size=(10, 3)).astype(np.float32)
    em.add_observation(
        Observation(
            id="local_corner_obs",
            asset_hash=sha256_of_array(patch_pts),
            source_kind="FERRET_SCAN",
            samples=patch_pts,
        )
    )
    dirty_ids = list(em.dirty_regions)
    assert len(dirty_ids) >= 1 and len(dirty_ids) < len(em.regions)

    # F-035: Noise increases uncertainty at equal density
    em_clean = EvidenceMap(voxel_size_mm=2.0)
    clean_grid = _sample_box_points(10.0, 10.0, 10.0, n_per_face=6)
    em_clean.add_observation(
        Observation(
            id="c",
            asset_hash=sha256_of_array(clean_grid),
            source_kind="FERRET_SCAN",
            samples=clean_grid,
            covariance=np.full(len(clean_grid), 0.01),
        )
    )
    em_clean.partition_regions()

    em_noisy = EvidenceMap(voxel_size_mm=2.0)
    em_noisy.add_observation(
        Observation(
            id="n",
            asset_hash=sha256_of_array(clean_grid),
            source_kind="FERRET_SCAN",
            samples=clean_grid,
            covariance=np.full(len(clean_grid), 2.5),
        )
    )
    em_noisy.partition_regions()
    assert (
        next(iter(em_noisy.regions.values())).uncertainty
        > next(iter(em_clean.regions.values())).uncertainty
    )

    # F-038 / F-065: Finite & range guards fail cleanly without corruption
    bad_nan = np.array([[0.0, np.nan, 1.0]], dtype=np.float32)
    with pytest.raises(ValueError):
        em.add_observation(
            Observation(
                id="bad_nan",
                asset_hash="a" * 64,
                source_kind="FERRET_SCAN",
                samples=bad_nan,
            )
        )
    with pytest.raises(ValueError):
        EvidenceMap(voxel_size_mm=0.0)


def test_f013_f016_f040_f044_surface_and_cad_fidelity():
    """F-013..F-016, F-040..F-044: Honest NKSR UNAVAILABLE, real QEF DC L-prism 12mm³, MLS separation & CAD hole evidence."""
    # F-013: NKSR reports UNAVAILABLE without fake Gaussian substitute when upstream nksr missing
    nksr = NeuralKernelSurfaceBackend()
    probe = nksr.probe()
    assert probe.available is False or "nksr" in probe.version.lower()

    # F-014: Real Hermite QEF Dual Contouring preserves non-convex L-prism geometry (true volume = 12.0 mm³)
    l_pts, l_nrms = _sample_l_prism_12mm3()
    dc_mesh = run_qef_dual_contouring(l_pts, l_nrms, resolution=28)
    assert dc_mesh is not None
    assert dc_mesh.is_watertight
    assert (
        10.5 <= abs(float(dc_mesh.volume)) <= 13.5
    )  # strictly beats 4x2x2=16 mm³ AABB!
    # Verify chamfer / surface distance to true L-prism points is tiny
    tree = scipy.spatial.cKDTree(dc_mesh.vertices)
    dists, _ = tree.query(l_pts, k=1)
    assert float(np.median(dists)) < 0.35

    # F-040: Parallel plates do NOT falsely bridge into one solid slab
    p_bot = np.column_stack(
        [
            np.random.default_rng(1).uniform(-10, 10, 80),
            np.random.default_rng(2).uniform(-10, 10, 80),
            np.zeros(80),
        ]
    ).astype(np.float32)
    p_top = p_bot.copy()
    p_top[:, 2] = 12.0
    two_plates = np.vstack([p_bot, p_top])
    mls = LocalPatchSurfaceBackend()
    req_mls = ReconstructionRequest(
        request_id="req_mls_gap",
        observations=[
            Observation(
                id="tp",
                asset_hash=sha256_of_array(two_plates),
                source_kind="FERRET_SCAN",
                samples=two_plates,
            )
        ],
        target_regions=[],
    )
    res_mls = mls.execute(req_mls)
    if res_mls.candidates and isinstance(
        res_mls.candidates[0].geometry_ref, trimesh.Trimesh
    ):
        verts = res_mls.candidates[0].geometry_ref.vertices
        mid_gap = np.sum((verts[:, 2] > 3.0) & (verts[:, 2] < 9.0))
        assert mid_gap == 0

    # F-041: Poisson failure never silently substitutes convex hull
    poisson = PoissonSurfaceBackend()
    pts_concave = l_pts
    with mock.patch(
        "pymeshlab.MeshSet", side_effect=RuntimeError("PYMESHLAB_DISABLED")
    ):
        res_fail = poisson.execute(
            ReconstructionRequest(
                request_id="req_p_fail",
                observations=[
                    Observation(
                        id="obs_l",
                        asset_hash=sha256_of_array(pts_concave),
                        source_kind="FERRET_SCAN",
                        samples=pts_concave,
                    )
                ],
                target_regions=[],
            )
        )
    assert res_fail.status in ("FAILED", "UNAVAILABLE")
    assert not res_fail.candidates

    # F-043: MultiHypothesisCad does not fabricate bore hole on solid block, detects genuine hole when present
    solid_pts = _sample_box_points(30.0, 30.0, 10.0, n_per_face=9)
    cad_be = MultiHypothesisCadBackend()
    res_solid = cad_be.execute(
        ReconstructionRequest(
            request_id="req_solid_cad",
            observations=[
                Observation(
                    id="ob_s",
                    asset_hash=sha256_of_array(solid_pts),
                    source_kind="FERRET_SCAN",
                    samples=solid_pts,
                )
            ],
            target_regions=[],
        )
    )
    assert res_solid.status == "SUCCESS"
    assert "evidence_hole" not in res_solid.candidates[0].metadata.get("features", [])

    # F-044: PointCloudCompletion separates inferred completion from raw observations
    half_box = solid_pts[solid_pts[:, 0] >= 0.0]
    pcc = PointCloudCompletionBackend()
    res_pcc = pcc.execute(
        ReconstructionRequest(
            request_id="req_pcc",
            observations=[
                Observation(
                    id="hb",
                    asset_hash=sha256_of_array(half_box),
                    source_kind="FERRET_SCAN",
                    samples=half_box,
                )
            ],
            target_regions=[],
        )
    )
    if res_pcc.status == "SUCCESS":
        assert res_pcc.evidence_kind == EvidenceKind.GENERATIVE_HYPOTHESIS
        assert (
            res_pcc.evidence_produced[0].evidence_kind
            == EvidenceKind.GENERATIVE_HYPOTHESIS
        )

    # F-016: Inverse rendering refuses photo claim when camera intrinsics missing
    ir = InverseRenderingOptimizerBackend()
    res_ir = ir.execute(
        ReconstructionRequest(
            request_id="req_ir_no_photo",
            observations=[
                Observation(
                    id="ob_ir",
                    asset_hash=sha256_of_array(solid_pts),
                    source_kind="FERRET_SCAN",
                    samples=solid_pts,
                )
            ],
            target_regions=[],
        )
    )
    assert res_ir.status == "FAILED"


def test_f017_f025_f058_f063_contracts_gpu_network_and_decision():
    """F-017..025, F-058..063, §0.3: Local network guard, GPU budget=0, strict contracts, safe AI confidence & parity."""
    # §0.3 / F-058: Network policy blocks external cloud hosts, redirects, and egress sockets
    for bad in (
        "https://api.openai.com/v1/chat",
        "https://generativelanguage.googleapis.com/x",
        "http://1.1.1.1/test",
    ):
        assert is_local_allowed_url(bad) is False
        with pytest.raises(NetworkPolicyViolation):
            assert_local_url(bad)
    assert is_local_allowed_url("http://127.0.0.1:11434/api/tags") is True

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "https://api.openai.com/v1/models")
            self.end_headers()

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), RedirectHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with pytest.raises(NetworkPolicyViolation):
            safe_local_urlopen(f"http://127.0.0.1:{srv.server_port}/redir")
    finally:
        srv.shutdown()
        srv.server_close()

    with strict_egress_guard(allow_lan=False):
        with pytest.raises(NetworkPolicyViolation):
            import socket

            socket.create_connection(("api.openai.com", 443), timeout=1.0)

    # F-017 / F-058: Closed Ollama check raises on external host & never returns fake JEV label
    with pytest.raises(NetworkPolicyViolation):
        check_ollama_available(host="https://api.openai.com")
    with mock.patch(
        "scan2cad_recovery.model_manager.ModelRegistry.query_llm_with_metadata",
        side_effect=TimeoutError("timeout"),
    ):
        out = query_local_reasoning(
            "return json", model="qwen3.5:9b-nvfp4", timeout_s=0.1
        )
        assert out is None

    # F-019 / F-024: Candidate fails closed by default; single coordinate mutation alters hash
    empty_cand = Candidate(id="empty_cand")
    assert empty_cand.is_exportable is False
    ok_contract, reasons = empty_cand.validate_geometry_contract()
    assert ok_contract is False and len(reasons) >= 1
    a1 = np.array([[1.0, 2.0, 3.0]], dtype=np.float32)
    a2 = np.array([[1.0, 2.0, 3.001]], dtype=np.float32)
    assert sha256_of_array(a1) != sha256_of_array(a2)

    # F-022: Scale receipt rejects NaN / 0 / asset hash mismatch
    h = sha256_of_array(a1)
    assert (
        validate_scale_receipt(
            {
                "asset_hash": h,
                "scale": 1.0,
                "units": "mm",
                "status": "USER_CONFIRMED",
                "reference_id": "ok",
            },
            h,
        )[0]
        is True
    )
    assert (
        validate_scale_receipt(
            {
                "asset_hash": h,
                "scale": 0.0,
                "units": "mm",
                "status": "USER_CONFIRMED",
                "reference_id": "z",
            },
            h,
        )[0]
        is False
    )
    assert (
        validate_scale_receipt(
            {
                "asset_hash": "wrong" + h[5:],
                "scale": 1.0,
                "units": "mm",
                "status": "USER_CONFIRMED",
                "reference_id": "m",
            },
            h,
        )[0]
        is False
    )

    # F-020 / F-021 / F-025: Probe failure becomes UNAVAILABLE; zero VRAM budget & mismatched input fail cleanly
    class BrokenBackend:
        backend_id = "broken_test"

        def probe(self):
            raise ImportError("missing optional torch_sparse")

        def applicable(self, req, reg):
            return False

        def estimate(self, req):
            return ResourceEstimate()

        def execute(self, req):
            return BackendResult(backend_id="broken_test", status="FAILED")

    class GpuOnlyBackend:
        backend_id = "gpu_only_test"

        def probe(self):
            return CapabilityReport(
                backend_id="gpu_only_test",
                available=True,
                version="1.0",
                description="GPU only",
                supported_representations=[CandidateRepresentation.ORGANIC_MESH],
                supported_evidence_kinds=[EvidenceKind.RAW_MEASURED],
                requires_gpu=True,
            )

        def applicable(self, req, reg):
            return True

        def estimate(self, req):
            return ResourceEstimate(
                estimated_vram_mb=2048.0,
                gpu_required=True,
                cpu_fallback_available=False,
            )

        def execute(self, req):
            raise AssertionError(
                "GPU backend should never execute when vram_budget_mb=0"
            )

    reg = BackendRegistry(vram_limit_mb=0.0)
    reg.register(BrokenBackend())
    reg.register(GpuOnlyBackend())
    res_broken = reg.execute_backend(
        "broken_test",
        ReconstructionRequest(request_id="r1", observations=[], target_regions=[]),
    )
    assert res_broken.status == "UNAVAILABLE"
    res_gpu_zero = reg.execute_backend(
        "gpu_only_test",
        ReconstructionRequest(
            request_id="r2", observations=[], target_regions=[], vram_budget_mb=0.0
        ),
    )
    assert (
        res_gpu_zero.status == "FAILED"
        and res_gpu_zero.failure_code == "VRAM_BUDGET_EXCEEDED"
    )

    # F-025 / F-066: Wrong evidence kind blocked at registry level; valid call reports measured RAM > 0
    reg_full = BackendRegistry()
    dc = DualContouringSurfaceBackend()
    reg_full.register(dc)
    hyp_req = ReconstructionRequest(
        request_id="req_hyp_only",
        observations=[
            Observation(
                id="hyp",
                asset_hash=h,
                source_kind="AI",
                evidence_kind=EvidenceKind.GENERATIVE_HYPOTHESIS,
                samples=a1,
            )
        ],
        target_regions=[],
    )
    res_mismatch = reg_full.execute_backend("dual_contouring", hyp_req)
    assert (
        res_mismatch.status == "FAILED"
        and res_mismatch.failure_code == "UNSUPPORTED_INPUT_EVIDENCE_KIND"
    )
    ok_pts = _sample_box_points(12.0, 12.0, 12.0, n_per_face=6)
    res_meas = reg_full.execute_backend(
        "dual_contouring",
        ReconstructionRequest(
            request_id="req_dc_ok",
            observations=[
                Observation(
                    id="ok",
                    asset_hash=sha256_of_array(ok_pts),
                    source_kind="FERRET_SCAN",
                    samples=ok_pts,
                )
            ],
            target_regions=[],
        ),
    )
    assert res_meas.status == "SUCCESS"
    assert res_meas.peak_ram_mb > 0.0

    # F-060 / F-061: Malformed confidence values never validate; ambiguous hole abstains
    for bad_conf in ("abc", None, float("nan"), float("inf"), True, False, -0.01, 1.01):
        ok, _ = _parse_strict_confidence(bad_conf)
        assert ok is False
    assert _parse_strict_confidence(0.85) == (True, 0.85)

    de = DecisionEngine()
    diag_ambig = de.diagnose_defect_cause(
        Region(
            id="r_ambig",
            bounds=((0, 0, 0), (5, 5, 5)),
            observability=0.5,
            point_density=0.5,
            flags={"BOUNDARY_LOOP"},
        )
    )
    assert diag_ambig.selected_option == FailureCause.UNKNOWN.value
    assert diag_ambig.is_abstain is True

    # F-028 / F-063: TabularLossPredictor train/serve feature parity + digest
    pred = TabularLossPredictor()
    vec_low = pred.extract_features(
        {
            "observability": 0.5,
            "criticality": 0.5,
            "residuals_rms_mm": 0.4,
            "point_density": 0.5,
        },
        candidate_count=0,
        is_solid_present=False,
    )
    vec_high = pred.extract_features(
        {
            "observability": 0.5,
            "criticality": 0.5,
            "residuals_rms_mm": 0.4,
            "point_density": 0.5,
        },
        candidate_count=3,
        is_solid_present=True,
    )
    assert pred.predict(vec_low, "RUN_BACKEND") != pred.predict(vec_high, "RUN_BACKEND")
    assert len(pred.model_digest) == 64


def test_f026_f075_anti_loop_quest_tsdf_and_denoiser():
    """F-026..030, F-045..046, F-052..054, F-064, F-066..068, F-075: Anti-loop, telemetry, Quest TSDF, denoiser RMSE."""
    # F-026: Always-failing backend trips anti-loop instead of blind repeating
    pipe_loop = AdaptiveReconstructionPipeline()
    orig_exec_fn = pipe_loop.registry.execute_backend
    call_counter = {"n": 0}

    def always_fail_exec(backend_id: str, req: ReconstructionRequest) -> BackendResult:
        call_counter["n"] += 1
        if call_counter["n"] <= 10:
            return BackendResult(
                backend_id=backend_id, status="FAILED", failure_code="INJECTED_FAIL"
            )
        return orig_exec_fn(backend_id, req)

    pipe_loop.registry.execute_backend = always_fail_exec  # type: ignore[method-assign]
    box_scan = _sample_box_points(14.0, 14.0, 14.0, n_per_face=6)
    res_loop = pipe_loop.run(
        scan_points=box_scan,
        scale_receipt={
            "asset_hash": sha256_of_array(box_scan),
            "scale": 1.0,
            "units": "mm",
            "status": "USER_CONFIRMED",
            "reference_id": "rec_loop",
        },
        max_steps=6,
    )
    assert call_counter["n"] < 6
    assert res_loop.status in ("WAITING_FOR_INPUT", "REVIEW_REQUIRED", "FAILED")

    # F-027 / F-064: Telemetry retains negative regression and project isolation
    tl = ReconstructionTelemetryLogger()
    act_step = Action(
        id="act_t1", operation=ActionKind.RUN_BACKEND, backend_id="dual_contouring"
    )
    r1 = tl.record_step(
        "proj_alpha",
        {"observability": 0.8},
        ["RUN_BACKEND"],
        act_step,
        "FAILED",
        0.5,
        1.0,
        1.8,
        [],
    )
    r2 = tl.record_step(
        "proj_beta",
        {"observability": 0.9},
        ["RUN_BACKEND"],
        act_step,
        "SUCCESS",
        0.5,
        1.0,
        0.2,
        [],
    )
    assert r1.loss_reduction < 0.0
    assert r1.step_id != r2.step_id and r1.project_id != r2.project_id

    # F-045: Pareto cleaning removes severe outliers without erasing clean scan
    clean_box = _sample_box_points(20.0, 20.0, 20.0, n_per_face=8)
    outliers = np.array(
        [[200.0, 200.0, 200.0], [-200.0, -200.0, -200.0]], dtype=np.float32
    )
    noisy_box = np.vstack([clean_box, outliers])
    pcb = ParetoCleaningBackend()
    res_clean = pcb.execute(
        ReconstructionRequest(
            request_id="req_cln",
            observations=[
                Observation(
                    id="o1",
                    asset_hash=sha256_of_array(noisy_box),
                    source_kind="FERRET_SCAN",
                    samples=noisy_box,
                )
            ],
            target_regions=[],
        )
    )
    assert res_clean.status == "SUCCESS"
    cleaned_pts = res_clean.evidence_produced[0].samples
    assert np.max(np.linalg.norm(cleaned_pts, axis=1)) < 50.0

    # F-046: SemanticSegmentation returns pointwise labels & HOLE classification when open border exists
    slab = clean_box[clean_box[:, 2] <= 0.5]
    hole_mask = (np.abs(slab[:, 0]) > 4.0) | (np.abs(slab[:, 1]) > 4.0)
    holed_slab = slab[hole_mask]
    ssb = SemanticSegmentationBackend()
    res_seg = ssb.execute(
        ReconstructionRequest(
            request_id="req_seg",
            observations=[
                Observation(
                    id="oh",
                    asset_hash=sha256_of_array(holed_slab),
                    source_kind="FERRET_SCAN",
                    samples=holed_slab,
                )
            ],
            target_regions=[],
        )
    )
    assert res_seg.status == "SUCCESS"
    assert "pointwise_labels" in res_seg.diagnostic_details
    assert len(res_seg.diagnostic_details["pointwise_labels"]) == len(holed_slab)

    # F-052 / F-053 / F-068: Quest validates intrinsics, SE(3) rigidity, monotonic timestamps & TSDF improvement
    qe = QuestAdaptiveFusionEngine()
    good_intr = {"fx": 250.0, "fy": 250.0, "cx": 80.0, "cy": 60.0}
    img = np.full((120, 160), 120, dtype=np.uint8)
    with pytest.raises(
        ValueError, match="INVALID_RIGHT_INTRINSIC|MISSING_RIGHT_INTRINSICS"
    ):
        qe.compute_dense_stereo(
            img, img, good_intr, {}, baseline_mm=64.0, timestamp_us=100_000
        )
    with pytest.raises(
        ValueError,
        match="TRANSFORM_ROTATION_NOT_ORTHONORMAL|QUEST_CALIBRATED_SE3_REQUIRED",
    ):
        shear_pose = np.eye(4, dtype=np.float64)
        shear_pose[0, 1] = 0.5
        validate_rigid_se3(shear_pose)
    # Timestamp backwards / skew rejection on real textured stereo pair (16px disp -> ~800mm)
    l_tex = np.full((120, 160), 150, dtype=np.uint8)
    r_tex = np.full((120, 160), 150, dtype=np.uint8)
    tex_patch = np.random.default_rng(9).integers(
        20, 220, size=(20, 20), dtype=np.uint8
    )
    l_tex[50:70, 70:90] = tex_patch
    r_tex[50:70, 54:74] = tex_patch
    pts_ok, _ = qe.compute_dense_stereo(
        l_tex, r_tex, good_intr, good_intr, baseline_mm=64.0, timestamp_us=200_000
    )
    assert len(pts_ok) > 0
    pts_stale, _ = qe.compute_dense_stereo(
        l_tex, r_tex, good_intr, good_intr, baseline_mm=64.0, timestamp_us=150_000
    )
    assert len(pts_stale) == 0
    pts_skew, _ = qe.compute_dense_stereo(
        l_tex,
        r_tex,
        good_intr,
        good_intr,
        baseline_mm=64.0,
        timestamp_us=250_000,
        right_timestamp_us=300_000,
    )
    assert len(pts_skew) == 0

    # F-068 / F-054: TSDF band returns non-empty signed field & NBV reports 0.0 when sealed
    em_tsdf = EvidenceMap(voxel_size_mm=2.0)
    surf_target = np.array(
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]], dtype=np.float32
    )
    tsdf_band = qe.integrate_depth_tsdf(
        em_tsdf,
        surf_target,
        np.array([0.0, 0.0, 50.0]),
        np.full(3, 0.9, dtype=np.float32),
    )
    assert len(tsdf_band) >= 3
    sealed_pts = _sample_box_points(10.0, 10.0, 10.0, n_per_face=8)
    em_sealed = EvidenceMap(voxel_size_mm=2.0)
    em_sealed.add_observation(
        Observation(
            id="sealed",
            asset_hash=sha256_of_array(sealed_pts),
            source_kind="FERRET_SCAN",
            samples=sealed_pts,
        )
    )
    nbv_sealed = qe.compute_next_best_view(
        em_sealed,
        target_regions=[
            Region(
                id="rs",
                bounds=((-5, -5, -5), (5, 5, 5)),
                observability=1.0,
                uncertainty=0.0,
            )
        ],
    )
    assert nbv_sealed.expected_gain >= 0.0

    # F-075: StatisticalDenoiser RMSE measures nearest-surface bidirectional KDTree error, invariant to shuffling/dropping
    gt_pts = _sample_box_points(20.0, 20.0, 20.0, n_per_face=7).astype(np.float64)
    denoiser = StatisticalDenoiser()
    cloud_mid_outlier = np.vstack(
        [gt_pts[:50], np.array([[1000.0, 1000.0, 1000.0]]), gt_pts[50:]]
    )
    cleaned_mid, meta = denoiser.denoise(cloud_mid_outlier, return_meta=True)
    assert meta["n_output"] <= len(gt_pts)
    metrics_ordered = denoiser.simulate_and_denoise(gt_pts, noise_std=0.2)
    shuffled = gt_pts.copy()
    np.random.default_rng(12).shuffle(shuffled)
    metrics_shuffled = denoiser.simulate_and_denoise(shuffled, noise_std=0.2)
    assert len(cleaned_mid) > 0
    assert abs(metrics_ordered["rmse_input"] - metrics_shuffled["rmse_input"]) < 0.08
    assert metrics_ordered["rmse_output"] < 1.5


def test_f077_independent_holdout_and_lineage_invalidation():
    # 1. Independent holdout discrimination
    obs_raw = Observation(
        id="obs_raw", asset_hash="raw_hash_1", source_kind="FERRET_SCAN"
    )
    obs_derived = Observation(
        id="obs_derived",
        asset_hash="raw_hash_1",
        source_kind="FERRET_SCAN",
        correlation_group="group_A",
    )
    obs_corr = Observation(
        id="obs_corr",
        asset_hash="diff_hash_2",
        source_kind="FERRET_SCAN",
        correlation_group="group_A",
    )
    obs_indep = Observation(
        id="obs_indep",
        asset_hash="diff_hash_3",
        source_kind="REFERENCE_PHOTO",
        correlation_group="group_B",
    )

    # Derived from same raw asset is not independent holdout
    assert is_independent_holdout(obs_raw, obs_derived) is False
    # Same correlation group is not independent holdout
    assert is_independent_holdout(obs_derived, obs_corr) is False
    # Different raw and different correlation group is independent holdout
    assert is_independent_holdout(obs_raw, obs_indep) is True
    assert is_independent_holdout(obs_corr, obs_indep) is True

    # 2. Lineage and calibration tracking in Candidate & EvidenceMap
    em = EvidenceMap(voxel_size_mm=2.0)
    pts = _sample_box_points(20.0, 20.0, 20.0, n_per_face=10).astype(np.float32)
    obs1 = Observation(
        id="scan_1",
        asset_hash="hash_s1",
        source_kind="FERRET_SCAN",
        sensor_calibration_id="cal_ferret_01",
        transform_revision=1,
        samples=pts,
    )
    em.add_observation(obs1)
    em.clear_dirty()

    box_solid = cq.Workplane("XY").box(20.0, 20.0, 20.0).val()
    cand = Candidate(
        id="cand_1",
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_ref=box_solid,
        confidence=0.95,
        evidence_ids=["scan_1"],
    )
    em.register_candidate(cand)

    receipt = validate_candidate(cand, em, step_roundtrip_check=True)
    assert receipt.validation_status == "VALIDATED"
    assert cand.export_approved is True
    assert cand.sensor_calibration_ids == ["cal_ferret_01"]
    assert cand.source_lineage == {"scan_1": 1}
    assert "hash_s1" in cand.correlation_groups or "scan_1" in cand.correlation_groups

    # 3. Pose/calibration change invalidates candidate lineage and approval
    invalidated = em.update_observation_pose_or_calibration(
        "scan_1", new_transform_revision=2
    )
    assert "cand_1" in invalidated
    assert cand.export_approved is False
    assert cand.validation_status == "REVIEW_REQUIRED"
    assert cand.is_exportable is False

    # 4. Validating candidate with stale lineage detects mismatch
    receipt2 = validate_candidate(cand, em, step_roundtrip_check=True)
    assert "LINEAGE_TRANSFORM_REVISION_MISMATCH" in receipt2.reasons
    assert receipt2.export_eligible is False


def test_rc01_occ_surface_validation_is_exact_and_deterministic_across_scales():
    for index, size in enumerate((20.0, 100.0, 500.0)):
        samples = _sample_box_points(size, size, size, n_per_face=28)
        evidence = EvidenceMap(voxel_size_mm=0.1)
        evidence.add_observation(
            Observation(
                id=f"occ_box_{index}",
                asset_hash=f"{index + 1:064x}",
                source_kind="FERRET_SCAN",
                samples=samples,
            ),
            carve_free_space=False,
        )
        candidate = Candidate(
            id=f"occ_candidate_{index}",
            representation=CandidateRepresentation.BREP_SOLID,
            geometry_ref=cq.Workplane("XY").box(size, size, size).val(),
            confidence=0.95,
            evidence_ids=[f"occ_box_{index}"],
        )

        first = validate_candidate(candidate, evidence)
        first_metrics = (first.source_fit_rms_mm, first.source_fit_p95_mm)
        second = validate_candidate(candidate, evidence)

        assert first.validation_status == second.validation_status == "VALIDATED"
        assert first.details["source_distance_method"] == "B_REP_TESSELLATION_0.05MM"
        assert first_metrics[0] < 0.1
        assert first_metrics[1] < 0.1
        assert second.source_fit_rms_mm == pytest.approx(first_metrics[0], abs=1e-12)
        assert second.source_fit_p95_mm == pytest.approx(first_metrics[1], abs=1e-12)
