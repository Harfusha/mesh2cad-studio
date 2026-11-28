"""Fail-closed regression tests for physical acceptance input gates."""

from __future__ import annotations

import json

import pytest

from scan2cad_recovery.acceptance_validator import (
    AcceptanceValidationError,
    validate_physical_acceptance_dataset,
)

pytestmark = pytest.mark.unit


def _write_report(tmp_path, *, dataset_class="real-unmeasured", measurements=None):
    scans_dir = tmp_path / "scans"
    scans_dir.mkdir()
    scenarios = []
    for scenario_id in range(1, 16):
        filename = f"scan_{scenario_id:02}.ply"
        (scans_dir / filename).write_bytes(b"")
        scenario_measurements = {
            "calibrated_scale_factor": 1.0,
            "calibration_certificate_id": "CERT-VALID",
            "measured_parameters": {"arm_length_x": 20.0},
        }
        scenario_measurements.update(measurements or {})
        scenarios.append(
            {
                "scenario_id": scenario_id,
                "filename": filename,
                "family": "ANGLE_BRACKET_L",
                "cmm_measurements": scenario_measurements,
            }
        )
    report_path = tmp_path / "cmm.json"
    report_path.write_text(
        json.dumps({"dataset_class": dataset_class, "scenarios": scenarios}),
        encoding="utf-8",
    )
    return scans_dir, report_path


def test_non_list_scenarios_fail_with_domain_error(tmp_path):
    scans_dir, report_path = _write_report(tmp_path)
    report_path.write_text(
        json.dumps({"dataset_class": "real-unmeasured", "scenarios": None}),
        encoding="utf-8",
    )

    with pytest.raises(AcceptanceValidationError, match="EXACTLY_15_SCENARIOS"):
        validate_physical_acceptance_dataset(scans_dir, report_path)


@pytest.mark.parametrize("payload", [None, [], "not-an-object"])
def test_non_object_cmm_report_fails_with_domain_error(tmp_path, payload):
    scans_dir, report_path = _write_report(tmp_path)
    report_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(AcceptanceValidationError, match="CMM_REPORT_ROOT_INVALID"):
        validate_physical_acceptance_dataset(scans_dir, report_path)


def test_non_object_scenario_fails_with_domain_error(tmp_path):
    scans_dir, report_path = _write_report(tmp_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["scenarios"][0] = None
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(AcceptanceValidationError, match="SCENARIO_ENTRY_INVALID"):
        validate_physical_acceptance_dataset(scans_dir, report_path)


def test_non_object_measurements_fail_with_domain_error(tmp_path):
    scans_dir, report_path = _write_report(tmp_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["scenarios"][0]["cmm_measurements"] = []
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(AcceptanceValidationError, match="SCENARIO_ENTRY_INVALID"):
        validate_physical_acceptance_dataset(scans_dir, report_path)


@pytest.mark.parametrize("scale", [None, True, float("nan"), float("inf"), 0.0, -1.0])
def test_physical_scan_scale_gate_rejects_invalid_values(tmp_path, scale):
    scans_dir, report_path = _write_report(
        tmp_path, measurements={"calibrated_scale_factor": scale}
    )

    report = validate_physical_acceptance_dataset(scans_dir, report_path)

    assert report["physical_evidence_status"] == "UNVERIFIED"
    assert report["accepted_count"] == 0
    assert report["all_accepted"] is False
    assert {item["status"] for item in report["results"]} == {
        "BLOCKED_SCALE_UNVERIFIED"
    }


@pytest.mark.parametrize("certificate", [None, "", "CAL-CERT-BLANK-01"])
def test_physical_scan_certificate_gate_rejects_missing_or_blank_values(
    tmp_path, certificate
):
    scans_dir, report_path = _write_report(
        tmp_path,
        dataset_class="real-measured-independent",
        measurements={"calibration_certificate_id": certificate},
    )

    report = validate_physical_acceptance_dataset(scans_dir, report_path)

    assert report["physical_evidence_status"] == "UNVERIFIED"
    assert report["real_scan_acceptance_count"] == 0
    assert {item["status"] for item in report["results"]} == {
        "BLOCKED_CERTIFICATE_MISSING"
    }


def test_missing_scan_file_is_blocked_and_never_accepted(tmp_path):
    scans_dir, report_path = _write_report(tmp_path)
    for scan_path in scans_dir.iterdir():
        scan_path.unlink()

    report = validate_physical_acceptance_dataset(scans_dir, report_path)

    assert report["accepted_count"] == 0
    assert report["rejected_count"] == 15
    assert report["physical_evidence_status"] == "UNVERIFIED"
    assert {item["status"] for item in report["results"]} == {"BLOCKED_FILE_MISSING"}


def test_synthetic_dataset_does_not_need_physical_scale_or_certificate(tmp_path):
    scans_dir, report_path = _write_report(
        tmp_path,
        dataset_class="synthetic",
        measurements={
            "calibrated_scale_factor": None,
            "calibration_certificate_id": None,
            "measured_parameters": {},
            "synthetic_reference_parameters": {},
        },
    )

    report = validate_physical_acceptance_dataset(scans_dir, report_path)

    assert report["dataset_class"] == "synthetic"
    assert report["physical_evidence_status"] == "UNVERIFIED"
    assert report["accepted_count"] == 0
    assert {item["status"] for item in report["results"]} == {
        "BLOCKED_CMM_MEASUREMENTS_EMPTY"
    }
