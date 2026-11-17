"""Validate evidence classes and provenance in the dataset registry."""
import json
import hashlib
import re
from pathlib import Path
import pytest
pytestmark = pytest.mark.unit


ROOT = Path(__file__).resolve().parents[1]


def test_dataset_registry_class_coverage_is_explicit_and_fail_closed():
    registry = json.loads((ROOT / "fixtures" / "dataset_registry.json").read_text(encoding="utf-8"))
    class_rows = {row["dataset_class"]: row for row in registry["dataset_classes"]}
    datasets = {row["dataset_id"]: row for row in registry["datasets"]}

    assert set(class_rows) == {
        "synthetic",
        "community/reference",
        "real-unmeasured",
        "real-measured-independent",
    }
    for dataset_class, row in class_rows.items():
        registered = {
            dataset_id for dataset_id, dataset in datasets.items()
            if dataset["dataset_class"] == dataset_class
        }
        assert set(row["dataset_ids"]) == registered

    assert class_rows["community/reference"]["status"] == "CATALOGUED_REFERENCE_ONLY"
    assert set(class_rows["community/reference"]["dataset_ids"]) == {"redwood_3dscan", "3d_ard"}
    for dataset_id in ("redwood_3dscan", "3d_ard"):
        dataset = datasets[dataset_id]
        assert dataset["status"] == "CATALOGUED_REMOTE_NOT_DOWNLOADED"
        assert dataset["source_url"].startswith("https://")
        assert dataset["download_url"].startswith("https://")
        assert dataset["artifact_sha256"] is None
        assert "not downloaded or hash-verified" in dataset["license_status"]
    assert class_rows["real-measured-independent"]["status"] == "NOT_REGISTERED"
    assert class_rows["real-unmeasured"]["status"] == "AWAITING_REAL_SCANS"
    assert datasets["creality_ferret_multiscan_acceptance"]["scan_files"] == []
    assert datasets["creality_ferret_multiscan_acceptance"]["pass"] is False

    for dataset in datasets.values():
        assert dataset.get("provenance")
        assert dataset.get("license_status")
        for path_key, hash_key in (
            ("scenario_manifest", "scenario_manifest_sha256"),
            ("generator", "generator_sha256"),
            ("manifest_path", "manifest_sha256"),
        ):
            if path_key in dataset:
                assert re.fullmatch(r"[0-9a-f]{64}", dataset[hash_key])
                path = (ROOT / dataset[path_key]).resolve()
                assert path.is_relative_to(ROOT)
                assert hashlib.sha256(path.read_bytes()).hexdigest() == dataset[hash_key]

    manifest = json.loads((ROOT / "evidence" / "physical_scans" / "dataset_manifest.json").read_text(encoding="utf-8"))
    for scan in manifest["scan_files"]:
        path = (ROOT / scan["path"]).resolve()
        assert path.is_relative_to(ROOT)
        assert re.fullmatch(r"[0-9a-f]{64}", scan["sha256"])
        assert hashlib.sha256(path.read_bytes()).hexdigest() == scan["sha256"]
    for key in ("reference_report", "geometry_acceptance_report"):
        row = manifest[key]
        path = (ROOT / row["path"]).resolve()
        assert path.is_relative_to(ROOT)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
