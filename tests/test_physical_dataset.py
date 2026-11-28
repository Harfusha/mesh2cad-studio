"""Physical scan intake records provenance without asserting metrology acceptance."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scan2cad_recovery.physical_dataset import (
    import_real_scan,
    verify_real_scan_record,
)
from scan2cad_recovery.acceptance_validator import _measurement_value_field

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("dataset_class", "expected_field"),
    [
        ("synthetic", "synthetic_reference_value"),
        ("real-unmeasured", "reported_measurement"),
        ("real-measured-independent", "reported_measurement"),
    ],
)
def test_acceptance_comparison_labels_do_not_claim_cmm_provenance(
    dataset_class: str, expected_field: str
):
    assert _measurement_value_field(dataset_class) == expected_field


def test_stale_real_scan_acceptance_report_is_explicitly_not_run():
    report_path = (
        Path(__file__).resolve().parents[1]
        / "evidence"
        / "real_scan_acceptance_report.json"
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["status"] == "NOT_RUN"
    assert report["dataset_class"] == "synthetic"
    assert report["physical_evidence_status"] == "UNVERIFIED"
    assert report["cmm_status"] == "NOT_PERFORMED"
    assert report["all_accepted"] is False
    assert report["accepted_count"] == 0
    assert report["blocked_count"] == 15
    assert "superseded_report_sha256" in report
    assert all(item["accepted"] is False for item in report["results"])
    assert all("deviations" not in item for item in report["results"])

    supplemental = report["supplemental_real_scan_datasets"]
    assert len(supplemental) == 1
    farman = supplemental[0]
    manifest_path = (
        Path(__file__).resolve().parents[1]
        / "evidence"
        / "physical_scans"
        / "farman_ipol"
        / "dataset_manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert farman["dataset_id"] == manifest["dataset_id"]
    assert (
        farman["manifest_path"]
        == "evidence/physical_scans/farman_ipol/dataset_manifest.json"
    )
    receipt_relpath = farman["import_validation_receipt_path"]
    assert (
        receipt_relpath
        == "evidence/physical_scans/farman_ipol/import_validation_receipt.json"
    )
    receipt_path = Path(__file__).resolve().parents[1] / receipt_relpath
    receipt_bytes = receipt_path.read_bytes()
    assert (
        hashlib.sha256(receipt_bytes).hexdigest()
        == farman["import_validation_receipt_sha256"]
    )
    receipt = json.loads(receipt_bytes)
    assert receipt["receipt_type"] == "real_scan_import_validation"
    assert receipt["status"] == farman["import_validation_status"]
    assert receipt["sweep_count"] == 18
    assert receipt["point_count"] == 319220
    assert receipt["cmm"]["status"] == "NOT_SUPPLIED"
    assert receipt["cmm"]["acceptance_status"] == "NOT_RUN"
    assert "not a contact-probe CMM inspection" in receipt["cmm"]["note"]
    assert farman["dataset_class"] == "real-unmeasured"
    assert farman["sweep_count"] == manifest["acquisition"]["sweep_count"] == 18
    assert farman["point_count"] == manifest["acquisition"]["point_count"] == 319220
    assert farman["physical_scale_reference"] == manifest["physical_scale_reference"]
    assert farman["cmm_status"] == manifest["cmm"]["status"] == "NOT_SUPPLIED"
    assert farman["independent_object_level_contact_measurements"] is False
    assert farman["acceptance_status"] == manifest["acceptance"]["status"] == "NOT_RUN"
    assert "independent object-level contact-probe CMM report" in report["reason"]


def test_farman_real_scan_dataset_keeps_scale_and_cmm_limits_explicit():
    repo = Path(__file__).resolve().parents[1]
    dataset_path = repo / "evidence/physical_scans/farman_ipol/dataset_manifest.json"
    manifest_bytes = dataset_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    registry = json.loads(
        (repo / "fixtures/dataset_registry.json").read_text(encoding="utf-8")
    )
    registry_entry = next(
        item
        for item in registry["datasets"]
        if item.get("dataset_id") == "farman_brassempouy_ipol_2011"
    )
    archive_path = repo / manifest["source"]["archive_path"]
    archive_sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()

    assert manifest["dataset_class"] == "real-unmeasured"
    assert manifest["source"]["license"] == "CC BY 3.0; attribution required"
    assert (
        hashlib.sha256(manifest_bytes).hexdigest() == registry_entry["manifest_sha256"]
    )
    assert archive_sha256 == manifest["source"]["archive_sha256"]
    assert archive_sha256 == registry_entry["artifact_sha256"]
    upstream_license = (archive_path.parent / "README.txt").read_text(encoding="ascii")
    assert "CC-BY license:" in upstream_license
    assert "http://creativecommons.org/licenses/by/3.0/" in upstream_license
    assert manifest["acquisition"]["coordinates"] == "XYZ millimeters"
    assert manifest["acquisition"]["sweep_count"] == 18
    assert manifest["acquisition"]["point_count"] == 319220
    assert manifest["physical_scale_reference"]["reference_length_mm"] == 15.993
    assert manifest["physical_scale_reference"]["certificate_copy_supplied"] is False
    assert manifest["cmm"]["status"] == "NOT_SUPPLIED"
    assert manifest["cmm"]["independent_object_level_contact_measurements"] is False
    assert manifest["acceptance"] == {"status": "NOT_RUN", "passed": False}

    total_points = 0
    for item in manifest["records"]:
        record_path = repo / item["record_manifest_path"]
        integrity = verify_real_scan_record(record_path)
        assert integrity["integrity_status"] == "MATCH"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert record["dataset_class"] == "real-unmeasured"
        assert record["cmm"]["status"] == "NOT_SUPPLIED"
        assert record["acceptance"]["status"] == "NOT_RUN"
        assert record["files"]["scan"]["sha256"] == item["scan_sha256"]
        total_points += record["files"]["scan"]["point_count"]
    assert total_points == manifest["acquisition"]["point_count"]


def _write_test_ply(path: Path) -> None:
    path.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\n"
        b"end_header\n0 0 0\n1 0 0\n0 1 0\n"
    )


def test_import_preserves_source_and_records_physical_scale_without_claiming_cmm(
    tmp_path: Path,
):
    source = tmp_path / "capture.ply"
    _write_test_ply(source)
    reference = tmp_path / "reference.pdf"
    reference.write_bytes(b"unit-test traceable scale reference")
    original = source.read_bytes()

    result = import_real_scan(
        source,
        tmp_path / "dataset",
        scan_id="part_001",
        reference_length_mm=100.0,
        scan_reference_length_units=10.0,
        scale_uncertainty_mm=0.02,
        scale_reference_id="CAL-REF-2026-01",
        scale_reference_source=reference,
    )

    manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    copied_scan = Path(result["scan_path"])
    assert source.read_bytes() == original
    assert copied_scan.read_bytes() == original
    assert manifest["dataset_class"] == "real-unmeasured"
    assert manifest["scale"]["mm_per_source_unit"] == 10.0
    assert manifest["scale"]["uncertainty_mm"] == 0.02
    assert manifest["scale"]["reference_id"] == "CAL-REF-2026-01"
    assert manifest["files"]["scan"]["sha256"] == hashlib.sha256(original).hexdigest()
    assert manifest["files"]["scan"]["point_count"] == 3
    assert (
        manifest["files"]["scale_reference"]["sha256"]
        == hashlib.sha256(reference.read_bytes()).hexdigest()
    )
    assert manifest["cmm"]["status"] == "NOT_SUPPLIED"
    assert manifest["acceptance"]["status"] == "NOT_RUN"
    integrity = verify_real_scan_record(result["manifest_path"])
    assert integrity["integrity_status"] == "MATCH"
    copied_reference = (
        Path(result["manifest_path"]).parent
        / manifest["files"]["scale_reference"]["path"]
    )
    copied_reference.write_bytes(b"tampered evidence")
    tampered = verify_real_scan_record(result["manifest_path"])
    assert tampered["integrity_status"] == "BLOCKED_HASH_MISMATCH"


def test_import_preserves_raw_xyz_asc_with_physical_scale_without_cmm(tmp_path: Path):
    source = tmp_path / "capture.asc"
    source.write_text("0 0 0\n15.993 0 0\n0 2.5 4\n", encoding="ascii")
    reference = tmp_path / "scale-reference.pdf"
    reference.write_bytes(b"published calibrated sphere reference")

    result = import_real_scan(
        source,
        tmp_path / "dataset",
        scan_id="physical_asc_001",
        reference_length_mm=15.993,
        scan_reference_length_units=15.993,
        scale_uncertainty_mm=0.001,
        scale_reference_id="KREON-CALIBRATION-SPHERE",
        scale_reference_source=reference,
    )

    manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    assert Path(result["scan_path"]).read_bytes() == source.read_bytes()
    assert manifest["files"]["scan"]["point_count"] == 3
    assert manifest["scale"]["mm_per_source_unit"] == 1.0
    assert manifest["scale"]["uncertainty_mm"] == 0.001
    assert manifest["cmm"]["status"] == "NOT_SUPPLIED"
    assert manifest["acceptance"]["status"] == "NOT_RUN"


def test_import_can_archive_cmm_source_but_never_claims_authenticity_or_pass(
    tmp_path: Path,
):
    source = tmp_path / "capture.ply"
    _write_test_ply(source)
    reference = tmp_path / "reference.pdf"
    reference.write_bytes(b"scale reference")
    cmm = tmp_path / "inspection.csv"
    cmm.write_bytes(b"dimension,measured_mm\nlength,100.01\n")
    certificate = tmp_path / "calibration.pdf"
    certificate.write_bytes(b"unit-test certificate source")

    result = import_real_scan(
        source,
        tmp_path / "dataset",
        scan_id="part_002",
        reference_length_mm=100.0,
        scan_reference_length_units=10.0,
        scale_uncertainty_mm=0.02,
        scale_reference_id="CAL-REF-2026-02",
        scale_reference_source=reference,
        cmm_protocol_source=cmm,
        cmm_instrument_id="CMM-07",
        calibration_certificate_id="CERT-2026-44",
        calibration_certificate_source=certificate,
        cmm_measurements={"length": 100.01},
    )

    manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["dataset_class"] == "real-unmeasured"
    assert manifest["cmm"]["status"] == "SUPPLIED_UNAUTHENTICATED"
    assert manifest["cmm"]["instrument_id"] == "CMM-07"
    assert manifest["cmm"]["calibration_certificate_id"] == "CERT-2026-44"
    assert manifest["cmm"]["measured_parameters_mm"] == {"length": 100.01}
    assert (
        Path(result["manifest_path"]).parent / manifest["files"]["cmm_protocol"]["path"]
    ).is_file()
    assert manifest["acceptance"]["status"] == "NOT_RUN"
    assert manifest["acceptance"]["passed"] is False


def test_import_rejects_missing_scale_provenance_and_partial_cmm_records(
    tmp_path: Path,
):
    source = tmp_path / "capture.ply"
    _write_test_ply(source)
    reference = tmp_path / "reference.pdf"
    reference.write_bytes(b"scale reference")
    cmm = tmp_path / "inspection.csv"
    cmm.write_bytes(b"unit-test cmm bytes")
    certificate = tmp_path / "calibration.pdf"
    certificate.write_bytes(b"unit-test certificate")

    kwargs = dict(
        scan_id="part_003",
        reference_length_mm=100.0,
        scan_reference_length_units=10.0,
        scale_uncertainty_mm=0.02,
        scale_reference_id="REF-003",
        scale_reference_source=reference,
    )
    with pytest.raises(ValueError, match="SCALE_REFERENCE_ID_REQUIRED"):
        import_real_scan(
            source, tmp_path / "missing", **{**kwargs, "scale_reference_id": ""}
        )
    with pytest.raises(ValueError, match="INCOMPLETE_CMM_PROVENANCE"):
        import_real_scan(
            source,
            tmp_path / "partial",
            **kwargs,
            cmm_protocol_source=cmm,
        )
    with pytest.raises(ValueError, match="INVALID_CMM_MEASUREMENT"):
        import_real_scan(
            source,
            tmp_path / "invalid_measurement",
            **kwargs,
            cmm_protocol_source=cmm,
            cmm_instrument_id="CMM-07",
            calibration_certificate_id="CERT-003",
            calibration_certificate_source=certificate,
            cmm_measurements={"length": float("nan")},
        )
    assert not (tmp_path / "missing").exists()
    assert not (tmp_path / "partial").exists()
    assert not (tmp_path / "invalid_measurement").exists()


def test_import_rejects_synthetic_label_and_duplicate_ids(tmp_path: Path):
    source = tmp_path / "capture.ply"
    _write_test_ply(source)
    reference = tmp_path / "reference.pdf"
    reference.write_bytes(b"scale reference")
    kwargs = dict(
        scan_id="part_004",
        reference_length_mm=100.0,
        scan_reference_length_units=10.0,
        scale_uncertainty_mm=0.02,
        scale_reference_id="REF-004",
        scale_reference_source=reference,
    )

    with pytest.raises(ValueError, match="SYNTHETIC_IMPORT_FORBIDDEN"):
        import_real_scan(
            source, tmp_path / "synthetic", **kwargs, dataset_class="synthetic"
        )
    target = tmp_path / "dataset"
    import_real_scan(source, target, **kwargs)
    with pytest.raises(FileExistsError):
        import_real_scan(source, target, **kwargs)


def test_import_rejects_malformed_scan_and_removes_partial_record(tmp_path: Path):
    source = tmp_path / "capture.ply"
    source.write_bytes(b"not a PLY file")
    reference = tmp_path / "reference.pdf"
    reference.write_bytes(b"scale reference")
    target = tmp_path / "dataset"

    with pytest.raises(ValueError):
        import_real_scan(
            source,
            target,
            scan_id="bad_scan",
            reference_length_mm=100.0,
            scan_reference_length_units=10.0,
            scale_uncertainty_mm=0.02,
            scale_reference_id="REF-BAD",
            scale_reference_source=reference,
        )
    assert list(target.iterdir()) == []
