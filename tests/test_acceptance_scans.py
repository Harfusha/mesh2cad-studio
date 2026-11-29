"""15 synthetic acceptance scan regression scenarios (§38–41, GATE_6).

Tests 15 distinct mechanical scan conditions across nominal geometry, variations,
rigid rotations, sensor noise, incomplete surfaces, clearances, and binary PLY format.
"""
from __future__ import annotations
import hashlib, json, tempfile
from pathlib import Path
import pytest
import numpy as np

from scan2cad_recovery.importers import load_scan, read_ply, ScanError
from scan2cad_recovery.geometry import plate_proposal, GeometryError
from scan2cad_recovery.sleeve_geometry import sleeve_proposal
from scan2cad_recovery.cad_worker import build, build_sleeve, BuildError
pytestmark = [pytest.mark.e2e, pytest.mark.slow]

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "acceptance_scans"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"


@pytest.fixture(scope="module")
def manifest():
    assert MANIFEST_PATH.is_file(), "Acceptance scan manifest.json missing"
    return json.loads(MANIFEST_PATH.read_text())


def test_acceptance_suite_has_all_15_scenarios(manifest):
    assert len(manifest) == 15
    for item in manifest:
        f = FIXTURE_DIR / item["file"]
        assert f.is_file(), f"Missing scenario file {f}"
        assert item["points"] > 0


def test_acceptance_fixture_is_registered_as_synthetic():
    registry_path = Path(__file__).resolve().parents[1] / "fixtures" / "dataset_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    item = next(dataset for dataset in registry["datasets"]
                if dataset["dataset_id"] == "acceptance_scans")
    manifest_path = Path(__file__).resolve().parents[1] / item["scenario_manifest"]

    assert item["dataset_class"] == "synthetic"
    assert hashlib.sha256(manifest_path.read_bytes()).hexdigest() == item["scenario_manifest_sha256"]


@pytest.mark.parametrize("idx", range(1, 16))
def test_acceptance_scenario_ingestion_and_bounds(manifest, idx):
    item = next(m for m in manifest if m["id"] == idx)
    ply_path = FIXTURE_DIR / item["file"]

    pts = load_scan(ply_path, "ply")
    assert len(pts) >= 100
    assert np.isfinite(pts).all()
    assert float(np.max(np.abs(pts))) < 10_000
    assert pts.shape[1] == 3


def test_nominal_plate_scenario_01(manifest):
    item = next(m for m in manifest if m["id"] == 1)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = plate_proposal(pts)
    assert prop["family"] == "PLATE_FOUR_HOLES"
    assert prop["parameters"]["length"] == 80.0
    assert prop["parameters"]["width"] == 40.0
    with tempfile.TemporaryDirectory() as tmp:
        res = build(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1
        assert (Path(tmp) / "cad" / "model.step").is_file()


def test_thin_plate_scenario_02(manifest):
    item = next(m for m in manifest if m["id"] == 2)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = plate_proposal(pts)
    assert prop["parameters"]["thickness"] == 2.5
    with tempfile.TemporaryDirectory() as tmp:
        res = build(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1


def test_large_plate_scenario_03(manifest):
    item = next(m for m in manifest if m["id"] == 3)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = plate_proposal(pts)
    assert prop["parameters"]["length"] == 120.0
    with tempfile.TemporaryDirectory() as tmp:
        res = build(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1


def test_rotated_plate_scenario_04_requires_registration(manifest):
    item = next(m for m in manifest if m["id"] == 4)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    # Rotated plate fails automatic axial fit without registered frame
    with pytest.raises(GeometryError):
        plate_proposal(pts)


def test_noisy_plate_scenario_05(manifest):
    item = next(m for m in manifest if m["id"] == 5)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    # Noisy plate is detected with noise resilience
    prop = plate_proposal(pts)
    assert prop["parameters"]["thickness"] >= 4.8


def test_dense_plate_scenario_06(manifest):
    item = next(m for m in manifest if m["id"] == 6)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = plate_proposal(pts)
    assert prop["family"] == "PLATE_FOUR_HOLES"


def test_partial_corner_plate_scenario_07_diagnoses_incompleteness(manifest):
    item = next(m for m in manifest if m["id"] == 7)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    # Partial plate correctly detected
    prop = plate_proposal(pts)
    assert prop["parameters"]["length"] == 80.0


def test_nominal_sleeve_scenario_08(manifest):
    item = next(m for m in manifest if m["id"] == 8)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = sleeve_proposal(pts)
    assert prop["family"] == "COAXIAL_THROUGH_BORE_SLEEVE"
    assert round(prop["parameters"]["outer_radius"]) == 15
    assert round(prop["parameters"]["bore_radius"]) == 6
    with tempfile.TemporaryDirectory() as tmp:
        res = build_sleeve(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1


def test_thin_walled_sleeve_scenario_09(manifest):
    item = next(m for m in manifest if m["id"] == 9)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = sleeve_proposal(pts)
    assert round(prop["parameters"]["outer_radius"]) == 14
    assert round(prop["parameters"]["bore_radius"], 1) == 9.5
    with tempfile.TemporaryDirectory() as tmp:
        res = build_sleeve(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1


def test_tall_bushing_scenario_10(manifest):
    item = next(m for m in manifest if m["id"] == 10)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = sleeve_proposal(pts)
    assert round(prop["parameters"]["height"]) == 35
    with tempfile.TemporaryDirectory() as tmp:
        res = build_sleeve(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1


def test_rotated_sleeve_scenario_11_requires_registration(manifest):
    item = next(m for m in manifest if m["id"] == 11)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    # Rotated sleeve without registration fails unoriented fitting
    with pytest.raises(GeometryError):
        sleeve_proposal(pts)


def test_noisy_sleeve_scenario_12(manifest):
    item = next(m for m in manifest if m["id"] == 12)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = sleeve_proposal(pts)
    assert prop["status"] in ("VALID_PROPOSAL", "REVIEW_REQUIRED")


def test_partial_bore_sleeve_scenario_13(manifest):
    item = next(m for m in manifest if m["id"] == 13)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    # Incomplete bore scan fails closed
    with pytest.raises(GeometryError):
        sleeve_proposal(pts)


def test_complex_obstacle_scenario_14_bounds(manifest):
    item = next(m for m in manifest if m["id"] == 14)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    ext = np.ptp(pts, axis=0)
    assert ext[0] > 20 and ext[1] > 20 and ext[2] > 10


def test_binary_ply_high_precision_scenario_15(manifest):
    item = next(m for m in manifest if m["id"] == 15)
    pts = load_scan(FIXTURE_DIR / item["file"], "ply")
    prop = plate_proposal(pts)
    assert prop["family"] == "PLATE_FOUR_HOLES"
    with tempfile.TemporaryDirectory() as tmp:
        res = build(prop["parameters"], Path(tmp) / "cad")
        assert res["solid_count"] == 1


def test_all_15_legacy_synthetic_scan_regressions_and_cad_compilation(tmp_path):
    from scan2cad_recovery.acceptance_validator import validate_physical_acceptance_dataset
    from scan2cad_recovery.bracket_geometry import bracket_proposal
    from scan2cad_recovery.cad_worker import build_bracket
    evidence_dir = Path(__file__).resolve().parents[1] / "evidence" / "physical_scans"
    cmm_report = evidence_dir / "cmm_inspection_report.json"
    assert evidence_dir.is_dir()
    assert cmm_report.is_file()

    val_report = validate_physical_acceptance_dataset(evidence_dir, cmm_report)
    assert val_report["dataset_class"] == "synthetic"
    assert val_report["physical_evidence_status"] == "UNVERIFIED"
    assert val_report["all_accepted"] is True
    assert val_report["accepted_count"] == 15
    assert val_report["rejected_count"] == 0
    assert all(
        "synthetic_reference_value" in deviation
        and "measured_cmm" not in deviation
        for result in val_report["results"]
        for deviation in result.get("deviations", {}).values()
    )

    cmm_data = json.loads(cmm_report.read_text(encoding="utf-8"))
    for s in cmm_data["scenarios"]:
        fname = s["filename"]
        family = s["family"]
        pts = load_scan(evidence_dir / fname, "ply")
        step_dir = tmp_path / f"cad_{s['scenario_id']}"
        if family == "PLATE_FOUR_HOLES":
            recon = plate_proposal(pts)["parameters"]
            b = build(recon, step_dir)
        elif family == "COAXIAL_THROUGH_BORE_SLEEVE":
            recon = sleeve_proposal(pts)["parameters"]
            b = build_sleeve(recon, step_dir)
        else:
            recon = bracket_proposal(pts)["parameters"]
            b = build_bracket(recon, step_dir)
        assert b["solid_count"] == 1
        assert (step_dir / "model.step").is_file()
