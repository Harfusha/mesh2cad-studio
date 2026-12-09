"""Validate evidence classes and provenance in the dataset registry."""
import json
import hashlib
import re
from pathlib import Path
import pytest
pytestmark = pytest.mark.unit


ROOT = Path(__file__).resolve().parents[1]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_dataset_registry_class_coverage_is_explicit_and_fail_closed() -> None:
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

    assert class_rows["community/reference"]["status"] == "REFERENCE_CATALOG_WITH_OPTIONAL_LOCAL_ARTIFACTS"
    assert set(class_rows["community/reference"]["dataset_ids"]) == {
        "redwood_3dscan",
        "3d_ard",
        "smithsonian_open_access_3d",
        "lsu_cloud_forest",
    }
    for dataset_id in ("redwood_3dscan", "3d_ard"):
        dataset = datasets[dataset_id]
        assert dataset["source_url"].startswith("https://")
        assert dataset["download_url"].startswith("https://")
        if dataset_id == "3d_ard":
            assert dataset["status"] == "LOCAL_ARTIFACTS_AVAILABLE_OPTIONAL"
            assert dataset["artifact_sha256"] is None
            assert "non-commercial" in dataset["license_status"].lower()
            manifest_rel = Path(dataset["local_artifact_manifest"])
            assert manifest_rel.is_relative_to(Path("tmp_data"))
            assert re.fullmatch(r"[0-9a-f]{64}", dataset["local_manifest_sha256"])
            report_rel = Path(dataset["local_e2e_report"])
            assert report_rel.is_relative_to(Path("tmp_data"))
            assert re.fullmatch(r"[0-9a-f]{64}", dataset["local_e2e_report_sha256"])
            optional_data_root = (ROOT / "tmp_data").resolve()
            manifest_path = (ROOT / manifest_rel).resolve()
            report_path = (ROOT / report_rel).resolve()
            assert manifest_path.is_relative_to(optional_data_root)
            assert report_path.is_relative_to(optional_data_root)
            manifest_exists = manifest_path.is_file()
            report_exists = report_path.is_file()
            assert manifest_exists == report_exists
            if manifest_exists:
                assert file_sha256(manifest_path) == dataset["local_manifest_sha256"]
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                assert len(manifest["pairs"]) == 4
                assert len(manifest["files"]) == 8
                assert len(manifest["derived_test_scans"]) == 4
                for artifact in [*manifest["files"], *manifest["derived_test_scans"]]:
                    local_path = (manifest_path.parent / artifact["local_path"]).resolve()
                    assert local_path.is_relative_to(manifest_path.parent.resolve())
                    assert local_path.is_file()
                    assert local_path.stat().st_size == artifact["bytes"]
                    assert file_sha256(local_path) == artifact["sha256"]
                assert file_sha256(report_path) == dataset["local_e2e_report_sha256"]
                report = json.loads(report_path.read_text(encoding="utf-8"))
                assert {case["asset"] for case in report["results"]} == set(manifest["pairs"])
                assert all(case["project_status"] == 201 for case in report["results"])
                assert all(case["upload_status"] == 201 for case in report["results"])
                assert all(case["surface"]["topology"] == "OPEN_SHELL" for case in report["results"])
                assert len(report["raw_source_upload_limits"]) == 4
                assert {case["code"] for case in report["raw_source_upload_limits"]} == {
                    "UNSUPPORTED_SCAN_TYPE",
                    "VERTEX_COUNT_LIMIT",
                }
        else:
            assert dataset["status"] == "CATALOGUED_REMOTE_NOT_DOWNLOADED"
            assert dataset["artifact_sha256"] is None
            assert "not downloaded or hash-verified" in dataset["license_status"]
    assert class_rows["real-measured-independent"]["status"] == "NOT_REGISTERED"
    assert class_rows["real-unmeasured"]["status"] == (
        "LOCAL_REAL_SCANS_WITH_PHYSICAL_SCALE_REFERENCE_CMM_AUDIT_NOT_RUN"
    )
    assert datasets["creality_ferret_multiscan_acceptance"]["status"] == (
        "AWAITING_REAL_SCANS"
    )
    assert datasets["creality_ferret_multiscan_acceptance"]["scan_files"] == []
    assert datasets["creality_ferret_multiscan_acceptance"]["pass"] is False

    for dataset_id in ("smithsonian_open_access_3d", "lsu_cloud_forest"):
        dataset = datasets[dataset_id]
        assert dataset["status"].startswith("LOCAL_")
        assert dataset["source_url"].startswith("https://")
        assert dataset["download_url"].startswith("https://")
        assert dataset["artifact_sha256"] is None
        manifest_path = ROOT / dataset["manifest_path"]
        assert manifest_path.is_file()
        assert file_sha256(manifest_path) == dataset["manifest_sha256"]

    organic_manifest = json.loads(
        (ROOT / datasets["lsu_cloud_forest"]["manifest_path"]).read_text(
            encoding="utf-8"
        )
    )
    assert len(organic_manifest["assets"]) == 5
    assert sum(len(asset["scans"]) for asset in organic_manifest["assets"]) == 15
    real_clouds = organic_manifest["real_point_cloud_captures"]["point_clouds"]
    assert len(real_clouds) == 9
    assert sum(scan["points"] for scan in real_clouds) == 9_177_439
    assert all(scan["ground_truth_reference_available"] is False for scan in real_clouds)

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
