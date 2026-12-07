"""Geometry comparisons for acceptance datasets; no independent metrology provenance is verified here.

Reports classify their dataset source. Passing a geometric comparison alone is not physical acceptance.
"""

from __future__ import annotations
import csv
import json
import math
from pathlib import Path
from typing import Any
import numpy as np
from numpy.typing import NDArray

from .importers import load_scan, ScanError
from .geometry import plate_proposal
from .sleeve_geometry import sleeve_proposal
from .bracket_geometry import bracket_proposal


class AcceptanceValidationError(ValueError):
    pass


REQUIRED_PHYSICAL_SCENARIOS = 15

# Standard tolerance thresholds from Spec v10.0 §38.2
DEFAULT_TOLERANCES = {
    "pitch_mm": 0.05,
    "diameter_mm": 0.05,
    "thickness_mm": 0.08,
    "outer_radius_mm": 0.05,
    "bore_radius_mm": 0.05,
    "height_mm": 0.08,
    "arm_length_mm": 0.10,
    "width_mm": 0.10,
    "max_surface_rms_mm": 0.15,
}


def _measurement_value_field(dataset_class: str) -> str:
    """Name the source of comparison values without implying CMM provenance."""
    if dataset_class == "synthetic":
        return "synthetic_reference_value"
    return "reported_measurement"


def _independent_holdout_verified(
    *,
    dataset_class: str,
    accepted_count: int,
    required_count: int,
    stratified_holdout_evaluated: bool,
    mean_holdout_validation_residual_rms_mm: float | None,
) -> bool:
    """Require actual held-out residual evidence before claiming an independent holdout."""
    residual = mean_holdout_validation_residual_rms_mm
    return (
        dataset_class == "real-measured-independent"
        and accepted_count == required_count
        and stratified_holdout_evaluated is True
        and isinstance(residual, (int, float))
        and not isinstance(residual, bool)
        and math.isfinite(residual)
        and residual >= 0
    )


def generate_cmm_template(output_path: Path) -> dict[str, Any]:
    """Generate blank CMM inspection data schema for all 15 required physical parts (§38–41)."""
    scenarios = []
    families = [
        ("PLATE_FOUR_HOLES", "Nominal 4-hole plate"),
        ("PLATE_FOUR_HOLES", "Thin plate"),
        ("PLATE_FOUR_HOLES", "Large plate"),
        ("PLATE_FOUR_HOLES", "Plate with machined bevel"),
        ("PLATE_FOUR_HOLES", "High-roughness milled plate"),
        ("PLATE_FOUR_HOLES", "Asymmetric pitch plate"),
        ("PLATE_FOUR_HOLES", "Countersunk plate"),
        ("COAXIAL_THROUGH_BORE_SLEEVE", "Nominal sleeve"),
        ("COAXIAL_THROUGH_BORE_SLEEVE", "Thin-walled sleeve"),
        ("COAXIAL_THROUGH_BORE_SLEEVE", "Tall bushing"),
        ("COAXIAL_THROUGH_BORE_SLEEVE", "Flanged sleeve"),
        ("COAXIAL_THROUGH_BORE_SLEEVE", "Stepped bore sleeve"),
        ("ANGLE_BRACKET_L", "Nominal 90 deg bracket"),
        ("ANGLE_BRACKET_L", "Heavy duty bracket"),
        ("ANGLE_BRACKET_L", "Asymmetric arm bracket"),
    ]

    for idx, (fam, desc) in enumerate(families, start=1):
        scenarios.append(
            {
                "scenario_id": idx,
                "filename": f"physical_scan_{idx:02d}.ply",
                "family": fam,
                "description": desc,
                "cmm_measurements": {
                    "calibrated_scale_factor": None,
                    "inspection_instrument": None,
                    "calibration_certificate_id": None,
                    "nominal_parameters": {},
                    "measured_parameters": {},
                    "tolerances": DEFAULT_TOLERANCES,
                },
            }
        )

    template = {
        "schema_version": 1,
        "dataset_class": "real-unmeasured",
        "standard": "Master Spec v10.0 Section 38-41",
        "description": "Blank intake template; no physical measurement or metrology evidence is present.",
        "scenarios": scenarios,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(template, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return template


def _compute_scenario_metrics(
    pts: NDArray[np.float64],
    family: str,
    recon: dict[str, Any],
    proposal: dict[str, Any],
    deviations: dict[str, Any],
) -> dict[str, float | bool | str | None]:
    """Compute in-sample scan/CAD proxies without pretending independent validation.

    The reconstruction was fitted on the entire scan upstream. Withholding
    points only *after fitting* is not a legitimate out-of-sample holdout.
    """
    n_pts = len(pts)
    if n_pts >= 20:
        step = 5  # 20% stratified holdout split
        holdout_mask = np.zeros(n_pts, dtype=bool)
        holdout_mask[::step] = True
        train_pts = pts[~holdout_mask]
        holdout_pts = pts[holdout_mask]
    else:
        train_pts = pts
        holdout_pts = pts

    # Frozen reference extrema are derived once from the fitting subset.
    # Holdout observations must never redefine their own comparison surface.
    reference_min = train_pts.min(axis=0)
    reference_max = train_pts.max(axis=0)

    def _eval_pts_dist(p: NDArray[np.float64]) -> NDArray[np.float64]:
        if not len(p):
            return np.array([0.0], dtype=np.float64)
        if family == "COAXIAL_THROUGH_BORE_SLEEVE":
            r_out = float(recon.get("outer_radius", 0.0))
            r_bore = float(recon.get("bore_radius", 0.0))
            h = float(recon.get("height", 0.0))
            r = np.sqrt(p[:, 0] ** 2 + p[:, 1] ** 2)
            d_cyl = np.minimum(np.abs(r - r_out), np.abs(r - r_bore))
            lo_z = float(reference_min[2])
            d_caps = np.minimum(np.abs(p[:, 2] - lo_z), np.abs(p[:, 2] - (lo_z + h)))
            return np.asarray(np.minimum(d_cyl, d_caps), dtype=np.float64)
        elif family == "ANGLE_BRACKET_L":
            d_x = np.abs(p[:, 0])
            d_y = np.abs(p[:, 1])
            d_z = np.abs(p[:, 2])
            return np.asarray(np.minimum(d_x, np.minimum(d_y, d_z)), dtype=np.float64)
        else:  # PLATE_FOUR_HOLES
            lo = reference_min
            hi = reference_max
            d_z = np.minimum(np.abs(p[:, 2] - lo[2]), np.abs(p[:, 2] - hi[2]))
            d_x = np.minimum(np.abs(p[:, 0] - lo[0]), np.abs(p[:, 0] - hi[0]))
            d_y = np.minimum(np.abs(p[:, 1] - lo[1]), np.abs(p[:, 1] - hi[1]))
            d_box = np.minimum(d_z, np.minimum(d_x, d_y))
            hd = float(recon.get("hole_diameter", 5.0))
            hr = hd / 2.0
            px = float(recon.get("pitch_x", 50.0)) / 2.0
            py = float(recon.get("pitch_y", 24.0)) / 2.0
            for cx, cy in ((-px, -py), (px, -py), (-px, py), (px, py)):
                d_hole = np.abs(np.sqrt((p[:, 0] - cx) ** 2 + (p[:, 1] - cy) ** 2) - hr)
                d_box = np.minimum(d_box, d_hole)
            return np.asarray(d_box, dtype=np.float64)

    train_dists = _eval_pts_dist(train_pts)
    train_rms = float(np.sqrt(np.mean(train_dists**2))) if len(train_dists) else 0.0
    p95 = float(np.percentile(train_dists, 95)) if len(train_dists) else 0.0
    p99 = float(np.percentile(train_dists, 99)) if len(train_dists) else 0.0
    worst_region = float(np.max(train_dists)) if len(train_dists) else 0.0

    sampled_dists = _eval_pts_dist(holdout_pts)
    sampled_rms = (
        float(np.sqrt(np.mean(sampled_dists**2))) if len(sampled_dists) else 0.0
    )

    # Topological accuracy and hole preservation (§S2C-423)
    holes_preserved = True
    if family == "PLATE_FOUR_HOLES":
        circles = proposal.get("quality", {}).get("hole_circles", [])
        holes_preserved = len(circles) == 4
        topological_accuracy = 1.0 if holes_preserved else round(len(circles) / 4.0, 4)
    elif family == "COAXIAL_THROUGH_BORE_SLEEVE":
        topological_accuracy = (
            1.0
            if (recon.get("outer_radius", 0.0) > recon.get("bore_radius", 0.0) > 0.0)
            else 0.0
        )
    elif family == "ANGLE_BRACKET_L":
        topological_accuracy = (
            1.0
            if (
                recon.get("arm_length_x", 0.0) > 0.0
                and recon.get("arm_length_z", 0.0) > 0.0
            )
            else 0.0
        )
    else:
        topological_accuracy = 1.0

    diffs = [
        v["diff_mm"]
        for v in deviations.values()
        if isinstance(v, dict) and "diff_mm" in v
    ]
    mean_diff = float(np.mean(diffs)) if diffs else 0.0
    fit_conf = float(
        np.clip(1.0 - (mean_diff / 0.15) * 0.5 - min(0.5, sampled_rms), 0.1, 1.0)
    )

    return {
        "train_fit_residual_rms_mm": round(train_rms, 6),
        "holdout_validation_residual_rms_mm": None,
        "subsampled_residual_rms_mm": round(sampled_rms, 6),
        "validation_mode": "IN_SAMPLE_SUBSAMPLED",
        "independent_holdout_verified": False,
        "p95_residual_mm": round(p95, 4),
        "p99_residual_mm": round(p99, 4),
        "worst_region_residual_mm": round(worst_region, 4),
        "holes_preserved": holes_preserved,
        "topological_accuracy": round(topological_accuracy, 4),
        "topology_evidence_kind": "PARAMETER_AND_DETECTOR_PROXY_ONLY",
        "topology_verified_on_exported_brep": False,
        "fit_confidence": round(fit_conf, 4),
    }


def validate_physical_acceptance_dataset(
    scans_dir: Path,
    cmm_report_path: Path,
    tolerances: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compare 15 scans against supplied references; this function does not authenticate metrology.

    Evaluates:
    1. Presence of physical scan point cloud files.
    2. CMM measurement completeness and calibration certificate.
    3. Reconstructed geometry parameters vs CMM ground truth.
    4. Deviation limits compliance.
    """
    if not scans_dir.is_dir():
        raise AcceptanceValidationError(f"SCANS_DIRECTORY_NOT_FOUND: {scans_dir}")
    if not cmm_report_path.is_file():
        raise AcceptanceValidationError(f"CMM_REPORT_NOT_FOUND: {cmm_report_path}")

    try:
        cmm_data = json.loads(cmm_report_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AcceptanceValidationError(f"INVALID_CMM_REPORT_JSON: {exc}") from exc

    if not isinstance(cmm_data, dict):
        raise AcceptanceValidationError("CMM_REPORT_ROOT_INVALID: expected an object")

    scenarios = cmm_data.get("scenarios", [])
    if not isinstance(scenarios, list) or len(scenarios) != REQUIRED_PHYSICAL_SCENARIOS:
        raise AcceptanceValidationError(
            f"EXACTLY_{REQUIRED_PHYSICAL_SCENARIOS}_SCENARIOS_REQUIRED_FOUND_"
            f"{len(scenarios) if isinstance(scenarios, list) else 'INVALID_TYPE'}"
        )
    if any(
        not isinstance(item, dict)
        or not isinstance(item.get("filename"), str)
        or not isinstance(item.get("cmm_measurements", {}), dict)
        for item in scenarios
    ):
        raise AcceptanceValidationError("SCENARIO_ENTRY_INVALID: expected object fields")

    tol = tolerances or DEFAULT_TOLERANCES
    results = []
    accepted_count = 0
    rejected_count = 0

    for item in scenarios:
        sid = item.get("scenario_id")
        fname = item.get("filename")
        family = item.get("family")
        cmm_m = item.get("cmm_measurements", {})
        cert = cmm_m.get("calibration_certificate_id")
        dataset_class = cmm_data.get("dataset_class", "unclassified")

        scan_path = scans_dir / fname
        if not scan_path.is_file():
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "status": "BLOCKED_FILE_MISSING",
                    "reason": f"Scan file {fname} not found on disk",
                    "accepted": False,
                }
            )
            rejected_count += 1
            continue

        scale_value = cmm_m.get("calibrated_scale_factor")
        if dataset_class in {"real-unmeasured", "real-measured-independent"} and (
            isinstance(scale_value, bool)
            or not isinstance(scale_value, (int, float))
            or not math.isfinite(scale_value)
            or scale_value <= 0
        ):
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "status": "BLOCKED_SCALE_UNVERIFIED",
                    "reason": "A positive, measured scale factor is required for physical evidence.",
                    "accepted": False,
                }
            )
            rejected_count += 1
            continue

        if dataset_class != "synthetic" and (
            not cert or cert.startswith("CAL-CERT-BLANK")
        ):
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "status": "BLOCKED_CERTIFICATE_MISSING",
                    "reason": "Missing verified metrological CMM calibration certificate",
                    "accepted": False,
                }
            )
            rejected_count += 1
            continue

        measured = (
            cmm_m.get("synthetic_reference_parameters", {})
            if dataset_class == "synthetic"
            else cmm_m.get("measured_parameters", {})
        )
        measurement_value_field = _measurement_value_field(dataset_class)
        if not measured:
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "status": "BLOCKED_CMM_MEASUREMENTS_EMPTY",
                    "reason": "CMM inspection sheet has no recorded dimensional measurements",
                    "accepted": False,
                }
            )
            rejected_count += 1
            continue

        # Load scan point cloud
        try:
            scale = float(cmm_m.get("calibrated_scale_factor", 1.0))
            pts = load_scan(scan_path, scan_path.suffix[1:].lower()) * scale
        except Exception as exc:
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "status": "SCAN_LOAD_ERROR",
                    "reason": str(exc),
                    "accepted": False,
                }
            )
            rejected_count += 1
            continue

        # Geometric reconstruction and deviation analysis
        deviations = {}
        pass_scenario = True

        try:
            if family == "COAXIAL_THROUGH_BORE_SLEEVE":
                proposal = sleeve_proposal(pts)
                recon = proposal["parameters"]
                for key in ("outer_radius", "bore_radius", "height"):
                    if key in measured:
                        diff = abs(float(recon[key]) - float(measured[key]))
                        limit = tol.get(f"{key}_mm", 0.08)
                        deviations[key] = {
                            measurement_value_field: measured[key],
                            "reconstructed": recon[key],
                            "diff_mm": round(diff, 4),
                            "pass": diff <= limit,
                        }
                        if diff > limit:
                            pass_scenario = False
            elif family == "ANGLE_BRACKET_L":
                proposal = bracket_proposal(pts)
                recon = proposal["parameters"]
                for key in (
                    "arm_length_x",
                    "arm_length_z",
                    "width",
                    "thickness",
                    "hole_diameter",
                ):
                    if key in measured:
                        diff = abs(float(recon[key]) - float(measured[key]))
                        limit = tol.get(f"{key}_mm", 0.10)
                        deviations[key] = {
                            measurement_value_field: measured[key],
                            "reconstructed": recon[key],
                            "diff_mm": round(diff, 4),
                            "pass": diff <= limit,
                        }
                        if diff > limit:
                            pass_scenario = False
            else:
                proposal = dict(plate_proposal(pts))
                recon = dict(proposal["parameters"])
                for key in (
                    "length",
                    "width",
                    "thickness",
                    "hole_diameter",
                    "pitch_x",
                    "pitch_y",
                ):
                    if key in measured:
                        diff = abs(float(recon[key]) - float(measured[key]))
                        limit = tol.get(
                            "pitch_mm" if "pitch" in key else f"{key}_mm", 0.08
                        )
                        deviations[key] = {
                            measurement_value_field: measured[key],
                            "reconstructed": recon[key],
                            "diff_mm": round(diff, 4),
                            "pass": diff <= limit,
                        }
                        if diff > limit:
                            pass_scenario = False
        except Exception as exc:
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "status": "RECONSTRUCTION_FAILED",
                    "reason": str(exc),
                    "accepted": False,
                }
            )
            rejected_count += 1
            continue

        metrics = _compute_scenario_metrics(pts, family, recon, proposal, deviations)
        if pass_scenario:
            accepted_count += 1
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "family": family,
                    "status": "ACCEPTED",
                    "deviations": deviations,
                    **metrics,
                    "accepted": True,
                }
            )
        else:
            rejected_count += 1
            results.append(
                {
                    "scenario_id": sid,
                    "filename": fname,
                    "family": family,
                    "status": "TOLERANCE_EXCEEDED",
                    "deviations": deviations,
                    **metrics,
                    "accepted": False,
                }
            )

    valid_metrics = [r for r in results if "train_fit_residual_rms_mm" in r]
    mean_train_rms = (
        float(np.mean([r["train_fit_residual_rms_mm"] for r in valid_metrics]))
        if valid_metrics
        else 0.0
    )
    mean_sampled_rms = (
        float(np.mean([r["subsampled_residual_rms_mm"] for r in valid_metrics]))
        if valid_metrics
        else 0.0
    )
    mean_topo = (
        float(np.mean([r["topological_accuracy"] for r in valid_metrics]))
        if valid_metrics
        else 0.0
    )
    mean_conf = (
        float(np.mean([r["fit_confidence"] for r in valid_metrics]))
        if valid_metrics
        else 0.0
    )

    dataset_class = cmm_data.get("dataset_class", "unclassified")
    is_real_independent = dataset_class == "real-measured-independent"
    real_scan_count = accepted_count if is_real_independent else 0
    stratified_holdout_evaluated = False
    mean_holdout_rms: float | None = None
    phys_status = (
        "ACCEPTED"
        if (is_real_independent and accepted_count == REQUIRED_PHYSICAL_SCENARIOS)
        else "UNVERIFIED"
    )
    independent_holdout_verified = _independent_holdout_verified(
        dataset_class=dataset_class,
        accepted_count=accepted_count,
        required_count=REQUIRED_PHYSICAL_SCENARIOS,
        stratified_holdout_evaluated=stratified_holdout_evaluated,
        mean_holdout_validation_residual_rms_mm=mean_holdout_rms,
    )

    report = {
        "schema_version": 1,
        "dataset_class": dataset_class,
        "physical_evidence_status": phys_status,
        "standard": "Master Spec v10.0 Section 38-41",
        "total_required": REQUIRED_PHYSICAL_SCENARIOS,
        "accepted_count": accepted_count,
        "geometry_pass_count": accepted_count,
        "real_scan_acceptance_count": real_scan_count,
        "rejected_count": rejected_count,
        "all_accepted": accepted_count == REQUIRED_PHYSICAL_SCENARIOS,
        "mean_train_fit_residual_rms_mm": round(mean_train_rms, 6),
        "mean_holdout_validation_residual_rms_mm": mean_holdout_rms,
        "mean_subsampled_residual_rms_mm": round(mean_sampled_rms, 6),
        "independent_holdout_verified": independent_holdout_verified,
        "topological_accuracy": round(mean_topo, 4),
        "fit_confidence": round(mean_conf, 4),
        "stratified_holdout_evaluated": stratified_holdout_evaluated,
        "validation_methodology_note": "Models were fitted to the full source scan. Post-fit subsampling is in-sample evaluation, not independent holdout.",
        "results": results,
    }
    return report
