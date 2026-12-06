"""Focused coverage for strict benchmark tier and category reporting."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from collections import Counter

import pytest
import numpy as np
import trimesh

import scripts.run_strict_large_benchmark as runner
from scripts.large_benchmark_dataset import verify_assets

pytestmark = pytest.mark.unit

ROOT_DIR = Path(__file__).resolve().parents[1]
LOCAL_ONLY_UNVERIFIED_ASSETS = {
    "planetary_large_ring.stl",
    "planetary_sun_gear.stl",
    "planetary_small_ring.stl",
    "stealthburner_main_body.stl",
    "stealthburner_motor_plate.stl",
    "stealthburner_guidler.stl",
    "fertility.off",
    "decimated_knight.off",
    "truck_assembly.obj",
    "triple_holes.off",
    "bumpy_cube.obj",
    "elephant_sculpture.obj",
}


def test_runner_evaluates_every_registered_tier_and_reports_organic_categories(
    tmp_path, monkeypatch
):
    tiers = [
        {"tier": name}
        for name in (
            "precision_industrial",
            "consumer_handheld",
            "severe_handheld_defects",
        )
    ]
    models = [
        {"filename": "gear.stl", "name": "Gear", "category": "mechanical", "defect_tiers": tiers},
        {"filename": "bunny.stl", "name": "Bunny", "category": "organic_scan", "defect_tiers": tiers},
    ]
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"models": models}), encoding="utf-8")
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "REPORT_PATH", report_path)

    calls = []

    def fake_evaluate(model, tier, tolerance_class):
        calls.append((model["name"], tier))
        return {
            "raw_strict_compliance_pct": 10.0,
            "cleaned_strict_compliance_pct": 20.0,
            "improvements": {"rms_reduction_pct": 30.0},
            "cleaned_bidirectional": {
                "excess_material": {"compliance_pct": 40.0},
                "missing_material": {"coverage_pct": 50.0},
            },
            "filename": model["filename"],
            "model_name": model["name"],
            "category": model["category"],
            "tier": tier,
        }

    monkeypatch.setattr(runner, "evaluate_single_model_cleaning", fake_evaluate)

    report = runner.run_strict_benchmark_suite(
        max_workers=2, run_cad_reconstruction=False
    )

    expected_tiers = {tier["tier"] for tier in tiers}
    assert len(calls) == len(models) * len(expected_tiers)
    assert {tier for _, tier in calls} == expected_tiers
    assert report["total_cleaning_cases"] == 6
    assert report["overall_by_tier"]["precision_industrial"]["model_count"] == 2
    assert report["overall_by_tier"]["consumer_handheld"]["model_count"] == 2
    assert report["overall_by_tier"]["severe_handheld_defects"]["model_count"] == 2
    assert report["category_breakdown_by_tier"]["precision_industrial"]["organic_scan"][
        "model_count"
    ] == 1
    assert report["local_only_unverified_assets"] == []
    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved_report["overall_by_tier"] == report["overall_by_tier"]


def test_benchmark_cli_fails_when_any_registered_case_errors(monkeypatch):
    monkeypatch.setattr(
        runner,
        "run_strict_benchmark_suite",
        lambda **_: {
            "requested_cleaning_cases": 3,
            "total_cleaning_cases": 2,
            "cleaning_case_errors": [{"filename": "missing.stl", "tier": "consumer_handheld"}],
        },
    )

    with pytest.raises(SystemExit) as exit_info:
        runner.main(["--skip-cad"])

    assert exit_info.value.code == 1


def test_benchmark_cli_succeeds_only_when_every_registered_case_completes(monkeypatch):
    expected = {
        "requested_cleaning_cases": 3,
        "total_cleaning_cases": 3,
        "cleaning_case_errors": [],
    }
    monkeypatch.setattr(runner, "run_strict_benchmark_suite", lambda **_: expected)

    assert runner.main(["--skip-cad"]) is expected


def test_benchmark_cli_fails_when_requested_cad_cases_do_not_complete(monkeypatch):
    report = {
        "requested_cleaning_cases": 3,
        "total_cleaning_cases": 3,
        "cleaning_case_errors": [],
        "requested_cad_models": 2,
        "cad_reconstruction_errors": [{"filename": "bunny.stl", "error": "STEP export failed"}],
        "cad_reconstruction_end_to_end": {"evaluated_models": 1},
    }
    monkeypatch.setattr(runner, "run_strict_benchmark_suite", lambda **_: report)

    with pytest.raises(SystemExit) as exit_info:
        runner.main(["--cad-samples", "2"])

    assert exit_info.value.code == 1


def test_runner_reports_cad_failures_and_requested_cad_count(tmp_path, monkeypatch):
    models = [
        {"filename": "bunny.stl", "name": "Bunny", "category": "organic_scan", "defect_tiers": []}
    ]
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"models": models}), encoding="utf-8")
    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "REPORT_PATH", tmp_path / "report.json")
    monkeypatch.setattr(
        runner,
        "evaluate_cad_reconstruction_pipeline",
        lambda *_args: {"filename": "bunny.stl", "error": "STEP export failed"},
    )

    report = runner.run_strict_benchmark_suite(
        max_workers=1, run_cad_reconstruction=True, cad_reconstruction_sample=1
    )

    assert report["requested_cad_models"] == 1
    assert report["cad_reconstruction_end_to_end"]["evaluated_models"] == 0
    assert report["cad_reconstruction_errors"] == [
        {"filename": "bunny.stl", "model_name": "Bunny", "error": "STEP export failed"}
    ]


def test_cad_stats_keep_open_surfaces_out_of_solid_compliance():
    stats = runner.summarize_cad_results(
        [
            {"category": "mechanical", "solid_count": 1, "strict_compliance_pct": 95.0},
            {"category": "organic_scan", "solid_count": 0, "strict_compliance_pct": 99.0},
            {"category": "mechanical", "solid_count": 1, "strict_compliance_pct": 90.0},
        ]
    )

    assert stats["evaluated_models"] == 3
    assert stats["valid_solids_produced"] == 2
    assert stats["models_with_valid_solids"] == 2
    assert stats["mean_cad_output_compliance_pct"] == 94.67
    assert stats["mean_cad_solid_compliance_pct"] == 92.5
    assert stats["category_breakdown"]["organic_scan"]["evaluated_models"] == 1
    assert stats["category_breakdown"]["organic_scan"]["models_with_valid_solids"] == 0
    assert stats["category_breakdown"]["organic_scan"]["mean_cad_output_compliance_pct"] == 99.0


def test_cad_sampling_respects_budget_and_spreads_models_across_categories():
    models = [
        {"filename": f"{category}-{index}.stl", "category": category}
        for category, count in (("mechanical", 4), ("organic_scan", 3), ("sculpture", 2))
        for index in range(count)
    ]

    selected = runner.select_cad_representatives(models, sample_budget=5)

    assert len(selected) == 5
    assert {model["category"] for model in selected} == {
        "mechanical",
        "organic_scan",
        "sculpture",
    }
    assert Counter(model["category"] for model in selected) == {
        "mechanical": 2,
        "organic_scan": 2,
        "sculpture": 1,
    }


def test_cad_sampling_never_exceeds_budget_when_budget_smaller_than_category_count():
    models = [
        {"filename": f"{category}.stl", "category": category}
        for category in ("mechanical", "organic_scan", "sculpture")
    ]

    selected = runner.select_cad_representatives(models, sample_budget=2)

    assert len(selected) == 2
    assert len({model["category"] for model in selected}) == 2


def test_cad_sampling_budget_is_applied_by_benchmark_runner(tmp_path, monkeypatch):
    categories = {
        "mechanical": [f"gear-{index}.stl" for index in range(4)],
        "organic_scan": [f"bunny-{index}.stl" for index in range(3)],
        "sculpture": [f"statue-{index}.stl" for index in range(2)],
    }
    models = [
        {"filename": filename, "name": filename, "category": category, "defect_tiers": []}
        for category, filenames in categories.items()
        for filename in filenames
    ]
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"models": models}), encoding="utf-8")
    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "REPORT_PATH", tmp_path / "report.json")
    selected_categories = []

    def fake_evaluate(model, _tolerance_class):
        selected_categories.append(model["category"])
        return {
            "filename": model["filename"],
            "category": model["category"],
            "solid_count": 0,
            "strict_compliance_pct": None,
        }

    monkeypatch.setattr(runner, "evaluate_cad_reconstruction_pipeline", fake_evaluate)

    report = runner.run_strict_benchmark_suite(
        max_workers=1, run_cad_reconstruction=True, cad_reconstruction_sample=5
    )

    assert report["cad_reconstruction_end_to_end"]["evaluated_models"] == 5
    assert Counter(selected_categories) == {
        "mechanical": 2,
        "organic_scan": 2,
        "sculpture": 1,
    }
    assert runner.summarize_cad_results(
        [{"solid_count": 0, "strict_compliance_pct": None}]
    )["compliance_evaluated_models"] == 0


def test_cad_output_without_mesh_is_retained_as_unmeasured(
    tmp_path, monkeypatch, caplog, capsys
):
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "filename": "missing-output.stl",
                        "name": "Missing output",
                        "category": "mechanical",
                        "defect_tiers": [{"tier": "consumer_handheld"}],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "REPORT_PATH", tmp_path / "report.json")
    monkeypatch.setattr(
        runner,
        "evaluate_single_model_cleaning",
        lambda model, tier, tolerance_class: {
            "raw_strict_compliance_pct": 0.0,
            "cleaned_strict_compliance_pct": 0.0,
            "improvements": {"rms_reduction_pct": 0.0},
            "cleaned_bidirectional": {
                "excess_material": {"compliance_pct": 0.0},
                "missing_material": {"coverage_pct": 0.0},
            },
            "filename": model["filename"],
            "model_name": model["name"],
            "category": model["category"],
            "tier": tier,
        },
    )
    monkeypatch.setattr(
        runner,
        "evaluate_cad_reconstruction_pipeline",
        lambda model, tolerance_class: {
            "filename": model["filename"],
            "solid_count": 0,
            "strict_compliance_pct": None,
        },
    )

    caplog.set_level("INFO")
    report = runner.run_strict_benchmark_suite(
        max_workers=1, run_cad_reconstruction=True, cad_reconstruction_sample=1
    )

    cad = report["cad_reconstruction_end_to_end"]
    assert cad["evaluated_models"] == 1
    assert cad["compliance_evaluated_models"] == 0
    assert cad["mean_cad_output_compliance_pct"] is None
    assert "Compliance: n/a" in caplog.text
    output = capsys.readouterr().out
    assert "Shoda všech CAD výstupů: n/a (n=0)" in output
    assert "Shoda CAD solidů: n/a (n=0)" in output
    assert runner.summarize_cad_results(
        [{"solid_count": 0, "strict_compliance_pct": 88.0}]
    )["mean_cad_solid_compliance_pct"] is None


@pytest.mark.large_benchmark
def test_repository_registry_runs_all_organic_scan_tiers(tmp_path, monkeypatch):
    registry_path = ROOT_DIR / "fixtures" / "strict_large_benchmark_registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    assert registry["categories_distribution"] == dict(
        sorted(Counter(model["category"] for model in registry["models"]).items())
    )
    organic_models = [
        model
        for model in registry["models"]
        if model.get("category", "").startswith("organic_")
    ]
    assert len(organic_models) >= 4
    scanned_organic_models = [
        model for model in organic_models
        if model.get("category") == "organic_scanned_reference"
    ]
    assert {model["filename"] for model in scanned_organic_models} == {
        "gso/gso_white_shark_mm.obj",
        "gso/gso_scanned_dog_mm.obj",
    }
    attribution_path = ROOT_DIR / "fixtures" / "large_scale_benchmark" / "gso" / "ATTRIBUTION.json"
    attribution = json.loads(attribution_path.read_text(encoding="utf-8"))
    assert attribution["license"] == "CC BY 4.0"
    assert "not raw captures" in attribution["scan_input_note"]
    attributed_models = {
        model["benchmark_reference"]: model for model in attribution["models"]
    }
    for model in scanned_organic_models:
        source_model = attributed_models[Path(model["filename"]).name]
        assert source_model["benchmark_units"] == "millimetres"
        assert source_model["source_mesh_sha256"]
        extent_mm = model["max_extent_mm"]
        noise_by_tier = {
            tier["tier"]: tier["noise_sigma_mm"] for tier in model["defect_tiers"]
        }
        assert noise_by_tier["precision_industrial"] / extent_mm == pytest.approx(0.0005)
        assert noise_by_tier["consumer_handheld"] / extent_mm == pytest.approx(0.005)
        assert noise_by_tier["severe_handheld_defects"] / extent_mm == pytest.approx(0.015)

    local_only_models = [
        model for model in registry["models"]
        if model["filename"] in LOCAL_ONLY_UNVERIFIED_ASSETS
    ]
    assert {model["filename"] for model in local_only_models} == LOCAL_ONLY_UNVERIFIED_ASSETS
    assert all(model["local_only"] is True for model in local_only_models)
    assert all(model["provenance_status"] == "UNVERIFIED" for model in local_only_models)
    assert all(model["license_status"] == "UNKNOWN_DO_NOT_REDISTRIBUTE" for model in local_only_models)

    for model in organic_models:
        assert len(model["defect_tiers"]) == 3

    organic_root = ROOT_DIR / "fixtures" / "large_scale_benchmark"
    asset_hashes = [
        (model["filename"], model["sha256"])
        for model in organic_models
    ]
    asset_hashes.extend(
        (str(Path("gso") / source_model["source_mesh"]), source_model["source_mesh_sha256"])
        for source_model in attribution["models"]
    )
    unavailable = verify_assets(organic_root, asset_hashes)
    if unavailable:
        pytest.skip("Large benchmark assets not materialized; fetch them with Git LFS")

    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "REPORT_PATH", tmp_path / "organic_report.json")

    def fake_evaluate(model, tier, tolerance_class):
        return {
            "raw_strict_compliance_pct": 10.0,
            "cleaned_strict_compliance_pct": 20.0,
            "improvements": {"rms_reduction_pct": 30.0},
            "cleaned_bidirectional": {
                "excess_material": {"compliance_pct": 40.0},
                "missing_material": {"coverage_pct": 50.0},
            },
            "filename": model["filename"],
            "model_name": model["name"],
            "category": model["category"],
            "tier": tier,
        }

    monkeypatch.setattr(runner, "evaluate_single_model_cleaning", fake_evaluate)
    report = runner.run_strict_benchmark_suite(
        max_workers=4, run_cad_reconstruction=False
    )

    assert report["requested_cleaning_cases"] == registry["total_testable_scan_cases"]
    assert report["total_cleaning_cases"] == registry["total_testable_scan_cases"]
    for tier_name in (
        "precision_industrial",
        "consumer_handheld",
        "severe_handheld_defects",
    ):
        by_category = report["category_breakdown_by_tier"][tier_name]
        assert by_category["organic_quad_benchmark"]["model_count"] == 2
        assert by_category["organic_sculpture_scan"]["model_count"] == 2


def test_cad_sample_budget_equal_to_registry_categories_covers_every_category():
    registry_path = ROOT_DIR / "fixtures" / "strict_large_benchmark_registry.json"
    models = json.loads(registry_path.read_text(encoding="utf-8"))["models"]
    categories = {str(model.get("category", "unknown")) for model in models}

    selected = runner.select_cad_representatives(models, sample_budget=len(categories))

    assert len(selected) == len(categories)
    assert {str(model.get("category", "unknown")) for model in selected} == categories
    assert any(model.get("category", "").startswith("organic_") for model in selected)


def test_empty_ground_truth_mesh_returns_a_case_error(tmp_path, monkeypatch):
    source = tmp_path / "empty.stl"
    source.write_bytes(b"empty mesh fixture")
    monkeypatch.setattr(runner, "BENCHMARK_DIR", tmp_path)
    monkeypatch.setattr(runner.trimesh, "load", lambda *_args, **_kwargs: trimesh.Trimesh())

    result = runner.evaluate_single_model_cleaning({"filename": source.name})

    assert result["filename"] == source.name
    assert result["error"] == "Mesh contains no finite 3D vertices"


@pytest.mark.large_benchmark
def test_repository_registers_open_access_organic_scan_suite():
    registry = json.loads(
        (ROOT_DIR / "fixtures" / "strict_large_benchmark_registry.json").read_text(
            encoding="utf-8"
        )
    )
    assert registry["organic_scan_manifest"] == "organic/SCAN_MANIFEST.json"

    organic_root = ROOT_DIR / "fixtures" / "large_scale_benchmark"
    manifest = json.loads(
        (organic_root / registry["organic_scan_manifest"]).read_text(encoding="utf-8")
    )
    organic_root = organic_root / "organic"
    assert len(manifest["assets"]) == 5
    assert sum(len(asset["scans"]) for asset in manifest["assets"]) == 15
    real_scans = manifest["real_point_cloud_captures"]["point_clouds"]
    assert len(real_scans) == 9
    assert sum(scan["points"] for scan in real_scans) > 9_000_000
    assert max(scan["points"] for scan in real_scans) > 5_000_000
    assert manifest["real_point_cloud_captures"]["license"] == "CC0 1.0"

    registered = [
        (scan["scan_path"], scan["scan_sha256"])
        for asset in manifest["assets"]
        for scan in asset["scans"]
    ] + [(scan["path"], scan["sha256"]) for scan in real_scans]
    unavailable = verify_assets(
        ROOT_DIR / "fixtures" / "large_scale_benchmark",
        [(str(Path("organic") / path), expected) for path, expected in registered],
    )
    if unavailable:
        pytest.skip("Large benchmark assets not materialized; fetch them with Git LFS")


def test_registered_input_only_organic_scan_reports_bounded_smoke_without_accuracy(
    tmp_path, monkeypatch
):
    mesh = trimesh.creation.icosphere(subdivisions=2)
    points, _ = trimesh.sample.sample_surface(mesh, 512, seed=42)
    scan_root = tmp_path / "organic"
    scan_root.mkdir()
    scan_path = scan_root / "plant_scan.ply"
    trimesh.points.PointCloud(points).export(scan_path)
    monkeypatch.setattr(runner, "BENCHMARK_DIR", tmp_path)

    result = runner.evaluate_registered_scan_case(
        {
            "case_id": "test-plant",
            "scan_path": scan_path.name,
            "sha256": hashlib.sha256(scan_path.read_bytes()).hexdigest(),
            "point_count": len(points),
            "max_evaluated_points": 128,
            "reference_model_available": False,
            "capture_method": "test fixture",
        }
    )

    assert result["status"] == "INPUT_ONLY_SUCCESS"
    assert result["source_point_count"] == 512
    assert result["evaluated_point_count"] == 128
    assert result["cleaned_point_count"] > 0
    assert result["strict_compliance_pct"] is None
    assert result["reference_model_available"] is False


def test_runner_executes_registered_organic_scan_cases(tmp_path, monkeypatch):
    organic_root = tmp_path / "organic"
    organic_root.mkdir()
    manifest = {
        "assets": [],
        "real_point_cloud_captures": {
            "point_clouds": [
                {
                    "path": "real_scans/fern.ply",
                    "sha256": "a" * 64,
                    "points": 512,
                    "reference_model_available": False,
                    "capture_method": "NeRF",
                }
            ]
        },
    }
    (organic_root / "SCAN_MANIFEST.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "models": [],
                "organic_scan_manifest": "organic/SCAN_MANIFEST.json",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "BENCHMARK_DIR", tmp_path)
    monkeypatch.setattr(runner, "REPORT_PATH", tmp_path / "report.json")
    seen = []

    def fake_evaluate(case, _tolerance_class):
        seen.append(case["case_id"])
        return {"case_id": case["case_id"], "status": "INPUT_ONLY_SUCCESS"}

    monkeypatch.setattr(runner, "evaluate_registered_scan_case", fake_evaluate)

    report = runner.run_strict_benchmark_suite(
        max_workers=1, run_cad_reconstruction=False
    )

    assert seen == ["real_scans/fern.ply"]
    assert report["organic_scan_benchmark"]["requested_cases"] == 1
    assert report["organic_scan_benchmark"]["completed_cases"] == 1
    assert report["organic_scan_benchmark"]["real_input_only_cases"] == 1
    assert report["organic_scan_benchmark"]["errors"] == []


def test_runner_sends_registered_organic_scan_to_cad_with_its_reference(
    tmp_path, monkeypatch
):
    organic_root = tmp_path / "organic"
    organic_root.mkdir()
    manifest = {
        "assets": [
            {
                "name": "fern",
                "reference_ply_mm": "models/fern_reference.ply",
                "reference_ply_sha256": "b" * 64,
                "scans": [
                    {
                        "tier": "consumer",
                        "scan_path": "scans/fern_consumer.ply",
                        "scan_sha256": "a" * 64,
                        "point_count": 512,
                    }
                ],
            }
        ],
        "real_point_cloud_captures": {
            "point_clouds": [
                {
                    "path": "real_scans/fern_capture.ply",
                    "sha256": "c" * 64,
                    "points": 256,
                    "capture_method": "terrestrial laser scan",
                }
            ]
        },
    }
    (organic_root / "SCAN_MANIFEST.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "models": [],
                "organic_scan_manifest": "organic/SCAN_MANIFEST.json",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "REGISTRY_PATH", registry_path)
    monkeypatch.setattr(runner, "BENCHMARK_DIR", tmp_path)
    monkeypatch.setattr(runner, "REPORT_PATH", tmp_path / "report.json")
    cad_inputs = []
    monkeypatch.setattr(
        runner,
        "evaluate_registered_scan_case",
        lambda case, _tolerance: {
            "case_id": case["case_id"],
            "status": (
                "PAIRED_SYNTHETIC_ACCURACY_EVALUATED"
                if case["reference_model_available"]
                else "INPUT_ONLY_SUCCESS"
            ),
            "reference_model_available": case["reference_model_available"],
        },
    )

    def fake_cad(case, _tolerance):
        cad_inputs.append(case)
        return {
            "filename": case["filename"],
        "reference_filename": case.get("reference_filename"),
        "reference_model_available": case["reference_model_available"],
            "status": "SUCCESS",
            "solid_count": 1,
        "strict_compliance_pct": 90.0 if case["reference_model_available"] else None,
        "accuracy_status": (
            "MEASURED"
            if case["reference_model_available"]
            else "NOT_EVALUATED_NO_GROUND_TRUTH"
        ),
        }

    monkeypatch.setattr(runner, "evaluate_cad_reconstruction_pipeline", fake_cad)

    report = runner.run_strict_benchmark_suite(
        max_workers=1,
        run_cad_reconstruction=True,
        cad_reconstruction_sample=0,
        organic_cad_sample=2,
    )

    assert len(cad_inputs) == 2
    assert cad_inputs[0]["filename"] == "organic/scans/fern_consumer.ply"
    assert cad_inputs[0]["reference_filename"] == "organic/models/fern_reference.ply"
    assert cad_inputs[1]["filename"] == "organic/real_scans/fern_capture.ply"
    assert cad_inputs[1]["reference_model_available"] is False
    assert "reference_filename" not in cad_inputs[1]
    assert report["organic_scan_benchmark"]["cad_requested_cases"] == 2
    assert report["organic_scan_benchmark"]["cad_completed_cases"] == 2
    assert report["organic_scan_benchmark"]["cad_real_input_only_cases"] == 1
    assert report["organic_scan_benchmark"]["cad_errors"] == []


def test_benchmark_cli_fails_when_registered_organic_case_is_missing(monkeypatch):
    report = {
        "requested_cleaning_cases": 3,
        "total_cleaning_cases": 3,
        "cleaning_case_errors": [],
        "organic_scan_benchmark": {
            "requested_cases": 1,
            "completed_cases": 0,
            "errors": [],
        },
    }
    monkeypatch.setattr(runner, "run_strict_benchmark_suite", lambda **_: report)

    with pytest.raises(SystemExit) as exit_info:
        runner.main(["--skip-cad"])

    assert exit_info.value.code == 1


def test_cad_scan_case_scores_against_registered_reference_mesh(tmp_path, monkeypatch):
    organic_root = tmp_path / "organic"
    scan_path = organic_root / "scans" / "plant_scan.ply"
    reference_path = organic_root / "models" / "plant_reference.ply"
    scan_path.parent.mkdir(parents=True)
    reference_path.parent.mkdir(parents=True)
    reference_mesh = trimesh.creation.icosphere(subdivisions=2)
    reference_mesh.export(reference_path)
    scan_points, _ = trimesh.sample.sample_surface(reference_mesh, 512, seed=7)
    trimesh.points.PointCloud(scan_points).export(scan_path)
    monkeypatch.setattr(runner, "BENCHMARK_DIR", tmp_path)
    seen_inputs = []

    def fake_reconstruct(input_path, output_dir, max_faces):
        seen_inputs.append(Path(input_path))
        output_dir = Path(output_dir)
        reference_mesh.export(output_dir / "model.stl")
        return {"solid_count": 1, "volume_mm3": 1.0, "reconstruction_strategy": "test"}

    monkeypatch.setattr(runner, "reconstruct_universal_cad", fake_reconstruct)

    result = runner.evaluate_cad_reconstruction_pipeline(
        {
            "filename": "organic/scans/plant_scan.ply",
            "reference_filename": "organic/models/plant_reference.ply",
            "name": "organic plant scan",
            "category": "organic_scanned_reference",
        }
    )

    assert seen_inputs == [scan_path]
    assert result["status"] == "SUCCESS"
    assert result["strict_compliance_pct"] == pytest.approx(100.0)
    assert result["reference_filename"] == "organic/models/plant_reference.ply"


def test_cad_scan_reconstruction_uses_deterministic_point_budget(tmp_path, monkeypatch):
    organic_root = tmp_path / "organic"
    scan_path = organic_root / "scans" / "plant_scan.ply"
    reference_path = organic_root / "models" / "plant_reference.ply"
    scan_path.parent.mkdir(parents=True)
    reference_path.parent.mkdir(parents=True)
    points = np.random.default_rng(13).normal(size=(512, 3))
    trimesh.points.PointCloud(points).export(scan_path)
    reference_mesh = trimesh.creation.icosphere(subdivisions=1)
    reference_mesh.export(reference_path)
    monkeypatch.setattr(runner, "BENCHMARK_DIR", tmp_path)
    observed = {}

    def fake_reconstruct(input_path, output_dir, max_faces):
        sampled = trimesh.load(input_path, process=False)
        observed["points"] = np.asarray(sampled.vertices)
        reference_mesh.export(Path(output_dir) / "model.stl")
        return {"solid_count": 1, "volume_mm3": 1.0}

    monkeypatch.setattr(runner, "reconstruct_universal_cad", fake_reconstruct)
    result = runner.evaluate_cad_reconstruction_pipeline(
        {
            "filename": "organic/scans/plant_scan.ply",
            "reference_filename": "organic/models/plant_reference.ply",
            "cad_input_point_budget": 128,
        }
    )

    assert len(observed["points"]) == 128
    assert result["input_point_count"] == 512
    assert result["cad_input_point_count"] == 128
    assert result["cad_input_subsampled"] is True


@pytest.mark.parametrize(
    "filename",
    ["organic/../../outside.ply", "organic\\..\\..\\outside.ply"],
)
def test_cad_scan_rejects_paths_that_escape_organic_dataset_root(
    tmp_path, monkeypatch, filename
):
    benchmark_dir = tmp_path / "benchmark"
    benchmark_dir.mkdir()
    outside_path = tmp_path / "outside.ply"
    trimesh.points.PointCloud(np.zeros((128, 3))).export(outside_path)
    monkeypatch.setattr(runner, "BENCHMARK_DIR", benchmark_dir)
    called = []
    monkeypatch.setattr(
        runner,
        "reconstruct_universal_cad",
        lambda *args, **kwargs: called.append(args),
    )

    result = runner.evaluate_cad_reconstruction_pipeline(
        {"filename": filename, "reference_model_available": False}
    )

    assert "error" in result
    assert "within its dataset" in result["error"].lower()
    assert called == []
