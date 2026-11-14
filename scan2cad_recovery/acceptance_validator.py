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
        scenarios.append({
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
        })

    template = {
        "schema_version": 1,
        "dataset_class": "real-unmeasured",
        "standard": "Master Spec v10.0 Section 38-41",
        "description": "Blank intake template; no physical measurement or metrology evidence is present.",
        "scenarios": scenarios,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(template, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return template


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

    scenarios = cmm_data.get("scenarios", [])
    if not isinstance(scenarios, list) or len(scenarios) != REQUIRED_PHYSICAL_SCENARIOS:
        raise AcceptanceValidationError(
            f"EXACTLY_{REQUIRED_PHYSICAL_SCENARIOS}_SCENARIOS_REQUIRED_FOUND_{len(scenarios)}"
        )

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
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "status": "BLOCKED_FILE_MISSING",
                "reason": f"Scan file {fname} not found on disk",
                "accepted": False,
            })
            rejected_count += 1
            continue

        scale_value = cmm_m.get("calibrated_scale_factor")
        if (dataset_class in {"real-unmeasured", "real-measured-independent"} and
                (isinstance(scale_value, bool) or not isinstance(scale_value, (int, float)) or
                 not math.isfinite(scale_value) or scale_value <= 0)):
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "status": "BLOCKED_SCALE_UNVERIFIED",
                "reason": "A positive, measured scale factor is required for physical evidence.",
                "accepted": False,
            })
            rejected_count += 1
            continue

        if dataset_class != "synthetic" and (not cert or cert.startswith("CAL-CERT-BLANK")):
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "status": "BLOCKED_CERTIFICATE_MISSING",
                "reason": "Missing verified metrological CMM calibration certificate",
                "accepted": False,
            })
            rejected_count += 1
            continue

        measured = (cmm_m.get("synthetic_reference_parameters", {})
                    if dataset_class == "synthetic"
                    else cmm_m.get("measured_parameters", {}))
        if not measured:
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "status": "BLOCKED_CMM_MEASUREMENTS_EMPTY",
                "reason": "CMM inspection sheet has no recorded dimensional measurements",
                "accepted": False,
            })
            rejected_count += 1
            continue

        # Load scan point cloud
        try:
            scale = float(cmm_m.get("calibrated_scale_factor", 1.0))
            pts = load_scan(scan_path, scan_path.suffix[1:].lower()) * scale
        except Exception as exc:
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "status": "SCAN_LOAD_ERROR",
                "reason": str(exc),
                "accepted": False,
            })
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
                        deviations[key] = {"measured_cmm": measured[key], "reconstructed": recon[key], "diff_mm": round(diff, 4), "pass": diff <= limit}
                        if diff > limit:
                            pass_scenario = False
            elif family == "ANGLE_BRACKET_L":
                proposal = bracket_proposal(pts)
                recon = proposal["parameters"]
                for key in ("arm_length_x", "arm_length_z", "width", "thickness", "hole_diameter"):
                    if key in measured:
                        diff = abs(float(recon[key]) - float(measured[key]))
                        limit = tol.get(f"{key}_mm", 0.10)
                        deviations[key] = {"measured_cmm": measured[key], "reconstructed": recon[key], "diff_mm": round(diff, 4), "pass": diff <= limit}
                        if diff > limit:
                            pass_scenario = False
            else:
                proposal = plate_proposal(pts)
                recon = proposal["parameters"]
                for key in ("length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y"):
                    if key in measured:
                        diff = abs(float(recon[key]) - float(measured[key]))
                        limit = tol.get("pitch_mm" if "pitch" in key else f"{key}_mm", 0.08)
                        deviations[key] = {"measured_cmm": measured[key], "reconstructed": recon[key], "diff_mm": round(diff, 4), "pass": diff <= limit}
                        if diff > limit:
                            pass_scenario = False
        except Exception as exc:
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "status": "RECONSTRUCTION_FAILED",
                "reason": str(exc),
                "accepted": False,
            })
            rejected_count += 1
            continue

        if pass_scenario:
            accepted_count += 1
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "family": family,
                "status": "ACCEPTED",
                "deviations": deviations,
                "accepted": True,
            })
        else:
            rejected_count += 1
            results.append({
                "scenario_id": sid,
                "filename": fname,
                "family": family,
                "status": "TOLERANCE_EXCEEDED",
                "deviations": deviations,
                "accepted": False,
            })

    report = {
        "schema_version": 1,
        "dataset_class": cmm_data.get("dataset_class", "unclassified"),
        "physical_evidence_status": "UNVERIFIED",
        "standard": "Master Spec v10.0 Section 38-41",
        "total_required": REQUIRED_PHYSICAL_SCENARIOS,
        "accepted_count": accepted_count,
        "geometry_pass_count": accepted_count,
        "real_scan_acceptance_count": 0,
        "rejected_count": rejected_count,
        "all_accepted": accepted_count == REQUIRED_PHYSICAL_SCENARIOS,
        "results": results,
    }
    return report
