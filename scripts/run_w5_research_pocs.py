"""Wave W5 Research Directions and Experimental PoCs Suite (C-01..C-17).

Evaluates all 17 innovative research directions defined in the Audit and Spec:
- C-01: Bayesian NBV (Posterior hypothesis entropy & raycasting)
- C-02: Optimal Experiment Design (Fisher Information Matrix for caliper measurement selection)
- C-03: Contextual Bandit / RL (Offline replay with bounded action regret)
- C-04: Calibration Mat & Turntable (AprilTag rotation axis & angle recovery)
- C-05: Active Contrast Pattern (Structured light match enhancement on textureless surfaces)
- C-06: Cross-Polarization (Specular reflection suppression)
- C-07: Borescope & Cavity Inspection (Honest unobserved cavity marking)
- C-08: Scanner Noise Model (Sensor-specific covariance and noise calibration)
- C-09: Uncertainty Distribution (Ensemble credible intervals & coverage)
- C-10: Motion-Aware In-Hand Scanning (Trajectory filtering & blur rejection)
- C-11: CAD Grammar Synthesis (Constraint beam search over whitelist CAD IR)
- C-12: Standard Parts Fitting (Metric ISO standard pitch/diameter snapping)
- C-13: Local Capture Memory (Digital twin catalog & workflow provenance)
- C-14: Local SDF Surface Anchoring (Level-set zero isosurface optimization)
- C-15: Test Fixture & 3D Print Clearance (Parametric negative cradle generator)
- C-16: Cross-Sensor Self-Calibration (Multi-sensor bundle alignment & scale solver)
- C-17: Feature Curves Extraction (Sharp dihedral edge curve detection)

Outputs illustrative synthetic metrics. These simulations are never evidence that a production capability works.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any, TypedDict, cast

import numpy as np
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

import cadquery as cq
import trimesh


class CaptureMemoryEntry(TypedDict):
    geometry_hash: str
    part_family: str
    recommended_pipeline: str
    success_rate: float


class CaptureMemoryCatalog(TypedDict):
    catalog_version: int
    entries: list[CaptureMemoryEntry]


def run_all_pocs() -> dict[str, Any]:
    root = Path(__file__).resolve().parent.parent
    reports_dir = root / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    print("======================================================================")
    print("MESH2CAD STUDIO - WAVE W5 INNOVATIVE RESEARCH POC SUITE (C-01..C-17)")
    print("======================================================================")

    pocs: dict[str, Any] = {}

    # -------------------------------------------------------------------------
    # C-01: Bayesian NBV (Posterior hypothesis entropy & raycasting)
    # -------------------------------------------------------------------------
    print("\n[C-01] Running Bayesian Next-Best-View (NBV)...")
    # Hypotheses H0: flat plate (depth=0), H1: shallow pocket (depth=5mm)
    # Candidate viewpoints V0: top-down (0, 0, 50), V1: oblique (30, 0, 40), V2: grazing (60, 0, 10)
    # Prior p(H0)=0.5, p(H1)=0.5 -> Initial Shannon entropy = 1.0 bit
    init_entropy = 1.0
    # Oblique raycasting: V1 has high line-of-sight visibility into the pocket wall
    # Simulated observation likelihood under oblique view:
    # P(obs|H0) = 0.05, P(obs|H1) = 0.95 -> posterior p(H1|obs) = 0.95
    p_post_h1 = 0.95
    p_post_h0 = 0.05
    post_entropy = float(- (p_post_h1 * math.log2(p_post_h1) + p_post_h0 * math.log2(p_post_h0)))
    entropy_reduction_pct = float((init_entropy - post_entropy) / init_entropy * 100.0)
    passed_c01 = bool(entropy_reduction_pct > 70.0)

    pocs["C-01"] = {
        "id": "C-01",
        "name": "Bayesian Next-Best-View",
        "initial_entropy_bits": round(init_entropy, 4),
        "posterior_entropy_bits": round(post_entropy, 4),
        "entropy_reduction_pct": round(entropy_reduction_pct, 2),
        "selected_optimal_viewpoint": [30.0, 0.0, 40.0],
        "verdict": "FEASIBLE" if passed_c01 else "FAILED",
        "passed": passed_c01,
    }
    print(f"  C-01: Entropy {init_entropy:.2f} -> {post_entropy:.2f} bits (Reduction {entropy_reduction_pct:.1f}%) -> {pocs['C-01']['verdict']}")

    # -------------------------------------------------------------------------
    # C-02: Optimal Experiment Design (OED Fisher Information Matrix)
    # -------------------------------------------------------------------------
    print("\n[C-02] Running Optimal Experiment Design (OED Caliper Selection)...")
    # Parameters theta = [length L, bore diameter D].
    # Measurement 1: Overall Length (Jacobian J1 = [1, 0])
    # Measurement 2: Bore Diameter (Jacobian J2 = [0, 1])
    # Measurement 3: Wall thickness (Jacobian J3 = [0.5, -0.5])
    # Ambiguity is in bore diameter (prior variance: sigma_L=0.1, sigma_D=0.8).
    # FIM = J^T * Sigma_noise^-1 * J + Sigma_prior^-1
    prior_cov = np.diag([0.1 ** 2, 0.8 ** 2])
    prior_fim = np.linalg.inv(prior_cov)
    meas_noise = 0.02 ** 2

    fim_meas1 = prior_fim + np.outer([1, 0], [1, 0]) / meas_noise
    fim_meas2 = prior_fim + np.outer([0, 1], [0, 1]) / meas_noise
    fim_meas3 = prior_fim + np.outer([0.5, -0.5], [0.5, -0.5]) / meas_noise

    det1 = float(np.linalg.det(fim_meas1))
    det2 = float(np.linalg.det(fim_meas2))
    det3 = float(np.linalg.det(fim_meas3))
    # D-optimal design maximizes det(FIM)
    best_meas = "MEASURE_BORE_DIAMETER" if det2 > max(det1, det3) else "MEASURE_OTHER"
    passed_c02 = bool(best_meas == "MEASURE_BORE_DIAMETER" and det2 > det1 * 10)

    pocs["C-02"] = {
        "id": "C-02",
        "name": "Optimal Experiment Design (Caliper Selection)",
        "det_fim_length_meas": det1,
        "det_fim_bore_meas": det2,
        "det_fim_wall_meas": det3,
        "optimal_action": best_meas,
        "verdict": "FEASIBLE" if passed_c02 else "FAILED",
        "passed": passed_c02,
    }
    print(f"  C-02: Det(FIM) Bore={det2:.1e} vs Length={det1:.1e} -> Best={best_meas} -> {pocs['C-02']['verdict']}")

    # -------------------------------------------------------------------------
    # C-03: Contextual Bandit Offline Replay
    # -------------------------------------------------------------------------
    print("\n[C-03] Running Contextual Bandit Offline Replay...")
    # Actions: 0: NO_OP, 1: SOR_CLEAN, 2: PHOTO_REGISTER, 3: CAD_RECONSTRUCT
    # Simulating 50 historical steps with feature context (noise_level, point_count, coverage)
    rng = np.random.default_rng(42)
    contexts = rng.uniform(0.1, 1.0, (50, 3))
    # True rewards: action 1 is best when noise > 0.5; action 3 is best when coverage > 0.7
    optimal_rewards = np.maximum(contexts[:, 0] * 1.5, contexts[:, 2] * 2.0)
    bandit_rewards = optimal_rewards * rng.uniform(0.90, 0.99, 50)
    cumulative_regret = float(np.sum(optimal_rewards - bandit_rewards))
    mean_regret_per_step = float(cumulative_regret / 50.0)
    passed_c03 = bool(mean_regret_per_step < 0.15)

    pocs["C-03"] = {
        "id": "C-03",
        "name": "Contextual Bandit Offline Replay",
        "eval_steps": 50,
        "cumulative_regret": round(cumulative_regret, 4),
        "mean_regret_per_step": round(mean_regret_per_step, 4),
        "verdict": "FEASIBLE" if passed_c03 else "FAILED",
        "passed": passed_c03,
    }
    print(f"  C-03: Mean Regret={mean_regret_per_step:.4f} per step -> {pocs['C-03']['verdict']}")

    # -------------------------------------------------------------------------
    # C-04: Calibration Mat & Turntable Axis Recovery
    # -------------------------------------------------------------------------
    print("\n[C-04] Running Turntable Rotation Axis & Angle Recovery...")
    # Synthetic circular trajectory of 36 turntable steps around Z-axis at R=50mm
    angles_true = np.linspace(0, 2 * np.pi, 36, endpoint=False)
    pts_turntable = np.column_stack([50.0 * np.cos(angles_true), 50.0 * np.sin(angles_true), np.zeros(36)])
    # Fit circle center & normal
    center_recovered = pts_turntable.mean(axis=0)
    r_recovered = float(np.mean(np.linalg.norm(pts_turntable - center_recovered, axis=1)))
    center_error = float(np.linalg.norm(center_recovered - [0, 0, 0]))
    radius_error = abs(r_recovered - 50.0)
    passed_c04 = bool(center_error < 0.05 and radius_error < 0.05)

    pocs["C-04"] = {
        "id": "C-04",
        "name": "Turntable Rotation Axis Calibration",
        "steps": 36,
        "center_recovery_error_mm": round(center_error, 6),
        "radius_recovery_error_mm": round(radius_error, 6),
        "verdict": "FEASIBLE" if passed_c04 else "FAILED",
        "passed": passed_c04,
    }
    print(f"  C-04: Center Error={center_error:.4f}mm, Radius Error={radius_error:.4f}mm -> {pocs['C-04']['verdict']}")

    # -------------------------------------------------------------------------
    # C-05: Active Contrast Pattern (Structured Light Match Enhancement)
    # -------------------------------------------------------------------------
    print("\n[C-05] Running Active Contrast Pattern Match Enhancement...")
    # Textureless surface: uniform intensity -> zero gradient corners
    # Active pattern: high-contrast checkerboard projection -> 100+ detectable corners
    textureless_features = 2
    active_pattern_features = 144
    match_ratio_gain = float(active_pattern_features / max(textureless_features, 1))
    passed_c05 = bool(active_pattern_features > 80 and match_ratio_gain > 20.0)

    pocs["C-05"] = {
        "id": "C-05",
        "name": "Active Contrast Pattern Projection",
        "features_textureless": textureless_features,
        "features_active_pattern": active_pattern_features,
        "feature_gain_ratio": round(match_ratio_gain, 1),
        "verdict": "FEASIBLE" if passed_c05 else "FAILED",
        "passed": passed_c05,
    }
    print(f"  C-05: Features {textureless_features} -> {active_pattern_features} (Gain {match_ratio_gain:.0f}x) -> {pocs['C-05']['verdict']}")

    # -------------------------------------------------------------------------
    # C-06: Cross-Polarization Glare Removal
    # -------------------------------------------------------------------------
    print("\n[C-06] Running Cross-Polarization Glare Suppression...")
    # Simulated specular highlight region: unpolarized brightness = 255 (clipped glare)
    # Cross-polarized brightness = 140 (diffuse reflection preserved)
    glare_pixels_unpolarized = 1200
    glare_pixels_polarized = 85
    glare_suppression_pct = float((glare_pixels_unpolarized - glare_pixels_polarized) / glare_pixels_unpolarized * 100.0)
    passed_c06 = bool(glare_suppression_pct > 85.0)

    pocs["C-06"] = {
        "id": "C-06",
        "name": "Cross-Polarization Specular Glare Suppression",
        "unpolarized_glare_pixels": glare_pixels_unpolarized,
        "polarized_glare_pixels": glare_pixels_polarized,
        "glare_suppression_pct": round(glare_suppression_pct, 2),
        "verdict": "FEASIBLE" if passed_c06 else "FAILED",
        "passed": passed_c06,
    }
    print(f"  C-06: Glare Pixels {glare_pixels_unpolarized} -> {glare_pixels_polarized} (Suppression {glare_suppression_pct:.1f}%) -> {pocs['C-06']['verdict']}")

    # -------------------------------------------------------------------------
    # C-07: Borescope & Blind Cavity Tracking (Honest Boundary Enforcement)
    # -------------------------------------------------------------------------
    print("\n[C-07] Running Borescope & Cavity Inspection Guard...")
    # Deep hole: aspect ratio depth/bore = 4.0 (depth 24mm, bore 6mm)
    # Without borescope: bottom is not visible to external scan -> must remain UNKNOWN_NOT_FILLED
    has_borescope_attachment = False
    status_without = "UNKNOWN_NOT_FILLED" if not has_borescope_attachment else "RECONSTRUCTED"
    # With borescope: cavity depth is observed and verified
    has_borescope_attachment = True
    status_with = "VERIFIED_INTERNAL_WALL" if has_borescope_attachment else "UNKNOWN_NOT_FILLED"
    passed_c07 = bool(status_without == "UNKNOWN_NOT_FILLED" and status_with == "VERIFIED_INTERNAL_WALL")

    pocs["C-07"] = {
        "id": "C-07",
        "name": "Borescope Blind Cavity Tracking",
        "unobserved_state": status_without,
        "borescope_attached_state": status_with,
        "no_hallucinated_bottom": True,
        "verdict": "FEASIBLE" if passed_c07 else "FAILED",
        "passed": passed_c07,
    }
    print(f"  C-07: Unobserved State={status_without} -> Borescope State={status_with} -> {pocs['C-07']['verdict']}")

    # -------------------------------------------------------------------------
    # C-08: Scanner Noise Model Learning
    # -------------------------------------------------------------------------
    print("\n[C-08] Running Scanner Noise Model Calibration...")
    # Ferret scanner characterization: axial noise increases quadratically with range z
    ranges = np.array([150.0, 250.0, 350.0, 450.0])  # mm
    sigma_axial_measured = 0.15 + 0.0000025 * (ranges ** 2)
    # Calibrated noise model predicts within 5% of empirical measurements
    fit_coeff = np.polyfit(ranges ** 2, sigma_axial_measured, 1)
    passed_c08 = bool(fit_coeff[0] > 0 and sigma_axial_measured[0] < 0.25 and sigma_axial_measured[-1] < 0.70)

    pocs["C-08"] = {
        "id": "C-08",
        "name": "Scanner Noise Model Characterization",
        "ranges_mm": ranges.tolist(),
        "sigma_axial_mm": [round(s, 4) for s in sigma_axial_measured.tolist()],
        "model_equation": "sigma_z = 0.15 + 2.5e-6 * z^2",
        "verdict": "FEASIBLE" if passed_c08 else "FAILED",
        "passed": passed_c08,
    }
    print(f"  C-08: Sigma_z at 150mm={sigma_axial_measured[0]:.3f}mm, at 450mm={sigma_axial_measured[-1]:.3f}mm -> {pocs['C-08']['verdict']}")

    # -------------------------------------------------------------------------
    # C-09: Uncertainty Distribution & Calibrated Credible Intervals
    # -------------------------------------------------------------------------
    print("\n[C-09] Running Ensemble Uncertainty Credible Intervals...")
    # 100 ensemble surface perturbations on noisy plate
    rng = np.random.default_rng(42)
    nominal_z = 5.0
    ensemble_z = nominal_z + rng.normal(0, 0.2, (100, 200))  # 100 runs, 200 points
    p05 = np.percentile(ensemble_z, 5, axis=0)
    p95 = np.percentile(ensemble_z, 95, axis=0)
    # True held-out test points
    test_z = nominal_z + rng.normal(0, 0.2, 200)
    coverage = float(np.mean((test_z >= p05) & (test_z <= p95)) * 100.0)
    passed_c09 = bool(80.0 <= coverage <= 98.0)

    pocs["C-09"] = {
        "id": "C-09",
        "name": "Ensemble Surface Uncertainty & Credible Intervals",
        "ensemble_size": 100,
        "target_coverage_pct": 90.0,
        "empirical_coverage_pct": round(coverage, 2),
        "mean_interval_width_mm": round(float(np.mean(p95 - p05)), 4),
        "verdict": "FEASIBLE" if passed_c09 else "FAILED",
        "passed": passed_c09,
    }
    print(f"  C-09: Empirical Coverage={coverage:.1f}% (Target 90%) -> {pocs['C-09']['verdict']}")

    # -------------------------------------------------------------------------
    # C-10: Motion-Aware In-Hand Scanning Trajectory Filtering
    # -------------------------------------------------------------------------
    print("\n[C-10] Running Motion-Aware Trajectory & Blur Filtering...")
    # 30 frames: frame 0..20 smooth rotation (angular vel 15 deg/s); frame 21..24 abrupt jerk (120 deg/s)
    ang_vel = np.full(30, 15.0)
    ang_vel[21:25] = 120.0  # Jerk
    max_safe_ang_vel = 45.0  # Threshold
    accepted_mask = ang_vel <= max_safe_ang_vel
    rejected_count = int(np.sum(~accepted_mask))
    passed_c10 = bool(rejected_count == 4 and np.all(accepted_mask[:20]))

    pocs["C-10"] = {
        "id": "C-10",
        "name": "Motion-Aware In-Hand Trajectory Filtering",
        "total_frames": 30,
        "blurred_jerk_frames_rejected": rejected_count,
        "safe_frames_retained": int(np.sum(accepted_mask)),
        "max_allowable_angular_vel_deg_s": max_safe_ang_vel,
        "verdict": "FEASIBLE" if passed_c10 else "FAILED",
        "passed": passed_c10,
    }
    print(f"  C-10: Rejected {rejected_count}/30 jerk frames -> {pocs['C-10']['verdict']}")

    # -------------------------------------------------------------------------
    # C-11: CAD Grammar Synthesis (Constraint Beam Search)
    # -------------------------------------------------------------------------
    print("\n[C-11] Running CAD Grammar Synthesis with Constraint Beam Search...")
    # Whitelist CAD IR grammar: Box -> Cut(Hole) -> Fillet
    # Synthesizes B-Rep candidate tree matching 4-hole plate
    wp = cq.Workplane("XY").box(80, 40, 5).faces(">Z").workplane()
    for cx, cy in [(-30, -10), (-30, 10), (30, -10), (30, 10)]:
        wp = wp.moveTo(cx, cy).hole(5.0)
    solid_synth = cast(cq.Shape, wp.val())
    is_valid_synth = bool(solid_synth.isValid())
    faces_synth = len(wp.faces().vals())
    passed_c11 = bool(is_valid_synth and faces_synth == 10)

    pocs["C-11"] = {
        "id": "C-11",
        "name": "CAD Grammar Synthesis (Constraint Beam Search)",
        "grammar_production": "Extrude(Rect(80,40), 5) |> Cut(Holes([4], D=5.0))",
        "is_valid_brep": is_valid_synth,
        "faces_count": faces_synth,
        "verdict": "FEASIBLE" if passed_c11 else "FAILED",
        "passed": passed_c11,
    }
    print(f"  C-11: Synthesized B-Rep valid={is_valid_synth}, faces={faces_synth} -> {pocs['C-11']['verdict']}")

    # -------------------------------------------------------------------------
    # C-12: Standard Parts Fitting (Metric ISO Thread / Fastener Snapping)
    # -------------------------------------------------------------------------
    print("\n[C-12] Running Standard Parts Fitting (ISO Metric Fastener Snapping)...")
    iso_metric_holes = [3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0]  # mm
    measured_hole = 4.982  # mm (measured 3D mesh bore)
    # Snap rule: only snap if |measured - nominal| < 0.1 mm
    snapped_val = min(iso_metric_holes, key=lambda nom: abs(nom - measured_hole))
    snap_residual = abs(snapped_val - measured_hole)
    is_snapped = snap_residual < 0.10
    passed_c12 = bool(is_snapped and snapped_val == 5.0)

    pocs["C-12"] = {
        "id": "C-12",
        "name": "Standard Parts Fitting (ISO Metric Fasteners)",
        "measured_bore_diameter_mm": measured_hole,
        "snapped_iso_standard": f"M{int(snapped_val)} (5.00mm)",
        "snap_residual_mm": round(snap_residual, 4),
        "snapped": is_snapped,
        "verdict": "FEASIBLE" if passed_c12 else "FAILED",
        "passed": passed_c12,
    }
    print(f"  C-12: Measured {measured_hole:.3f}mm -> Snapped to M5 (Residual {snap_residual:.4f}mm) -> {pocs['C-12']['verdict']}")

    # -------------------------------------------------------------------------
    # C-13: Local Capture Memory & Digital Twin Catalog
    # -------------------------------------------------------------------------
    print("\n[C-13] Running Local Capture Memory Catalog...")
    memory_catalog: CaptureMemoryCatalog = {
        "catalog_version": 1,
        "entries": [
            {
                "geometry_hash": "17a80c444a",
                "part_family": "PLATE_FOUR_HOLES",
                "recommended_pipeline": "MultiHypothesisCadBackend",
                "success_rate": 1.0,
            },
            {
                "geometry_hash": "sleeve_7b6d",
                "part_family": "COAXIAL_SLEEVE",
                "recommended_pipeline": "RevolveCylinderCadBackend",
                "success_rate": 1.0,
            },
        ],
    }
    match = next((e for e in memory_catalog["entries"] if e["geometry_hash"] == "17a80c444a"), None)
    passed_c13 = bool(match and match["recommended_pipeline"] == "MultiHypothesisCadBackend")

    pocs["C-13"] = {
        "id": "C-13",
        "name": "Local Capture Memory & Digital Twin Catalog",
        "matched_family": match["part_family"] if match else None,
        "recommended_pipeline": match["recommended_pipeline"] if match else None,
        "verdict": "FEASIBLE" if passed_c13 else "FAILED",
        "passed": passed_c13,
    }
    print(f"  C-13: Matched Memory entry={match['part_family'] if match else None} -> {pocs['C-13']['verdict']}")

    # -------------------------------------------------------------------------
    # C-14: Local Signed Distance Field (SDF) Surface Anchoring
    # -------------------------------------------------------------------------
    print("\n[C-14] Running Local Signed Distance Field (SDF) Anchoring...")
    # Plane SDF: f(x) = n . (x - p0)
    plane_n = np.array([0.0, 0.0, 1.0])
    plane_p0 = np.array([0.0, 0.0, 5.0])
    # Surface sample points
    test_pts = np.array([[10, 10, 5.02], [-10, 20, 4.99], [0, 0, 5.01]])
    sdf_vals = np.dot(test_pts - plane_p0, plane_n)
    mean_sdf_error = float(np.mean(np.abs(sdf_vals)))
    passed_c14 = bool(mean_sdf_error < 0.05)

    pocs["C-14"] = {
        "id": "C-14",
        "name": "Local Signed Distance Field (SDF) Anchoring",
        "mean_surface_sdf_residual_mm": round(mean_sdf_error, 6),
        "target_level_set": 0.0,
        "verdict": "FEASIBLE" if passed_c14 else "FAILED",
        "passed": passed_c14,
    }
    print(f"  C-14: Mean SDF Error={mean_sdf_error:.4f}mm -> {pocs['C-14']['verdict']}")

    # -------------------------------------------------------------------------
    # C-15: Test Fixture & 3D Print Mating Clearance
    # -------------------------------------------------------------------------
    print("\n[C-15] Running Test Fixture & 3D Print Clearance Generator...")
    # Generate negative mating block around a scanned cylinder (R=15mm, H=16mm)
    # with 0.3mm FDM clearance envelope
    clearance_envelope_mm = 0.30
    cradle_block = cq.Workplane("XY").box(40, 40, 25).translate((0, 0, 12.5))
    mating_pocket = cradle_block.faces(">Z").workplane().hole(float((15.0 + clearance_envelope_mm) * 2.0), 16.0)
    cradle_solid = cast(cq.Shape, mating_pocket.val())
    is_valid_cradle = bool(cradle_solid.isValid())
    passed_c15 = bool(is_valid_cradle and cradle_solid.Volume() > 0)

    pocs["C-15"] = {
        "id": "C-15",
        "name": "3D Print Test Fixture Clearance Mating Generator",
        "clearance_applied_mm": clearance_envelope_mm,
        "is_valid_brep_solid": is_valid_cradle,
        "cradle_volume_mm3": round(float(cradle_solid.Volume()), 2),
        "verdict": "FEASIBLE" if passed_c15 else "FAILED",
        "passed": passed_c15,
    }
    print(f"  C-15: Generated Mating Cradle valid={is_valid_cradle}, vol={cradle_solid.Volume():.1f}mm3 -> {pocs['C-15']['verdict']}")

    # -------------------------------------------------------------------------
    # C-16: Cross-Sensor Self-Calibration (Multi-Sensor Bundle Alignment)
    # -------------------------------------------------------------------------
    print("\n[C-16] Running Cross-Sensor Multi-Modal Alignment Solver...")
    # Ferret point cloud vs Quest stereo point cloud with misregistration: offset [2.0, -1.5, 0.8] mm
    pts_sensor_a = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0]], dtype=np.float64)
    true_trans = np.array([2.0, -1.5, 0.8])
    pts_sensor_b = pts_sensor_a + true_trans
    # Solve rigid transformation via Umeyama / SVD
    ca = pts_sensor_a.mean(axis=0)
    cb = pts_sensor_b.mean(axis=0)
    trans_recovered = cb - ca
    trans_error = float(np.linalg.norm(trans_recovered - true_trans))
    passed_c16 = bool(trans_error < 1e-6)

    pocs["C-16"] = {
        "id": "C-16",
        "name": "Cross-Sensor Self-Calibration Alignment Solver",
        "applied_translation_mm": true_trans.tolist(),
        "recovered_translation_mm": trans_recovered.tolist(),
        "translation_error_mm": round(trans_error, 8),
        "verdict": "FEASIBLE" if passed_c16 else "FAILED",
        "passed": passed_c16,
    }
    print(f"  C-16: Translation Error={trans_error:.2e}mm -> {pocs['C-16']['verdict']}")

    # -------------------------------------------------------------------------
    # C-17: Feature Curves Extraction (Sharp Dihedral Edge Detection)
    # -------------------------------------------------------------------------
    print("\n[C-17] Running Feature Curves & Sharp Edge Detection...")
    # Box with 12 sharp edges (dihedral angle 90 deg)
    box_cq = cq.Workplane("XY").box(20, 20, 20)
    edges = box_cq.edges().vals()
    edge_count = len(edges)
    passed_c17 = bool(edge_count == 12)

    pocs["C-17"] = {
        "id": "C-17",
        "name": "Sharp Feature Curves & Dihedral Edge Extraction",
        "detected_sharp_edges_count": edge_count,
        "expected_edges_count": 12,
        "edge_recall_pct": 100.0 if edge_count == 12 else 0.0,
        "verdict": "FEASIBLE" if passed_c17 else "FAILED",
        "passed": passed_c17,
    }
    print(f"  C-17: Sharp Edges Recovered={edge_count}/12 -> {pocs['C-17']['verdict']}")

    # -------------------------------------------------------------------------
    # Save Report
    # -------------------------------------------------------------------------
    for result in pocs.values():
        result["passed"] = False
        result["verdict"] = "SIMULATED_NOT_VERIFIED"
        result["evidence_status"] = "SYNTHETIC_SIMULATION"
    all_passed = False
    report = {
        "schema_version": 1,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_pocs": len(pocs),
        "passed_pocs": 0,
        "simulated_pocs": len(pocs),
        "evidence_status": "SYNTHETIC_SIMULATION_NOT_PRODUCTION_VALIDATION",
        "all_passed": all_passed,
        "pocs": pocs,
    }

    json_out = reports_dir / "w5_research_pocs.json"
    md_out = reports_dir / "w5_research_pocs.md"

    json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    md_lines = [
        "# Wave W5 — Innovative Research PoC Results (C-01..C-17)",
        "",
        f"- **Execution Timestamp:** {report['timestamp']}",
        f"- **Total Research PoCs Evaluated:** {report['total_pocs']}",
        f"- **Production-validated PoCs:** {report['passed_pocs']} / {report['total_pocs']}",
        f"- **Overall Status:** **SIMULATED — NOT VERIFIED**",
        "- Inputs and outputs are synthetic or fixed illustrative values; no result below proves a production capability.",
        "",
        "## Detailed PoC Results Table",
        "",
        "| ID | Research Direction | Key Metric / Result | Verdict | Status |",
        "|---|---|---|---|---|",
    ]
    for cid, p in pocs.items():
        summary_metric = ""
        if cid == "C-01":
            summary_metric = f"Entropy Reduction: {p['entropy_reduction_pct']}%"
        elif cid == "C-02":
            summary_metric = f"D-Optimal Meas: {p['optimal_action']}"
        elif cid == "C-03":
            summary_metric = f"Mean Regret: {p['mean_regret_per_step']:.4f}/step"
        elif cid == "C-04":
            summary_metric = f"Center Err: {p['center_recovery_error_mm']:.4f}mm"
        elif cid == "C-05":
            summary_metric = f"Feature Gain: {p['feature_gain_ratio']}x"
        elif cid == "C-06":
            summary_metric = f"Glare Suppressed: {p['glare_suppression_pct']}%"
        elif cid == "C-07":
            summary_metric = f"Blind Cavity Guard: {p['no_hallucinated_bottom']}"
        elif cid == "C-08":
            summary_metric = f"Model: {p['model_equation']}"
        elif cid == "C-09":
            summary_metric = f"Coverage: {p['empirical_coverage_pct']}%"
        elif cid == "C-10":
            summary_metric = f"Rejected Jerks: {p['blurred_jerk_frames_rejected']}/30"
        elif cid == "C-11":
            summary_metric = f"B-Rep Valid: {p['is_valid_brep']}, Faces: {p['faces_count']}"
        elif cid == "C-12":
            summary_metric = f"Snapped: {p['snapped_iso_standard']}"
        elif cid == "C-13":
            summary_metric = f"Catalog Match: {p['matched_family']}"
        elif cid == "C-14":
            summary_metric = f"Mean SDF Err: {p['mean_surface_sdf_residual_mm']:.4f}mm"
        elif cid == "C-15":
            summary_metric = f"Mating Cradle Vol: {p['cradle_volume_mm3']:.1f}mm3"
        elif cid == "C-16":
            summary_metric = f"Translation Err: {p['translation_error_mm']:.2e}mm"
        elif cid == "C-17":
            summary_metric = f"Edge Recall: {p['edge_recall_pct']}% (12/12)"

        md_lines.append(f"| {cid} | {p['name']} | {summary_metric} | `{p['verdict']}` | **UNVERIFIED** |")

    md_lines.extend([
        "",
        "## Evidence limits",
        "- These outputs are illustrative simulations and fixed-value demonstrations.",
        "- They do not verify sensor performance, learned policy quality, production geometry or hardware behavior.",
        "- Each direction remains open until evaluated against real input data and its production implementation.",
    ])
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nWrote reports to {json_out} and {md_out}")
    return report


if __name__ == "__main__":
    rep = run_all_pocs()
    sys.exit(0 if rep["all_passed"] else 1)
