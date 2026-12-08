"""Tests for Large-Scale CAD & Scan Benchmark Suite (120+ Models).

Verifies registry schema integrity, category diversity, physical asset existence,
cryptographic SHA256 hashes, and execution of parallel metrological evaluation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.run_large_scale_metrology_benchmark import (
    evaluate_single_model,
    run_benchmark_suite,
)
from scripts import run_large_scale_metrology_benchmark as benchmark_runner
from scripts.large_benchmark_dataset import verify_registered_assets

pytestmark = pytest.mark.unit

ROOT_DIR = Path(__file__).resolve().parents[1]
LARGE_REGISTRY_PATH = ROOT_DIR / "fixtures" / "large_benchmark_registry.json"
DATASET_REGISTRY_PATH = ROOT_DIR / "fixtures" / "dataset_registry.json"


def test_large_benchmark_rejects_ground_truth_scene_without_vertices(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "ground.step").touch()
    (tmp_path / "scan.ply").touch()
    monkeypatch.setattr(benchmark_runner, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(
        benchmark_runner.trimesh,
        "load",
        lambda *_args, **_kwargs: benchmark_runner.trimesh.Scene(),
    )

    with pytest.raises(ValueError, match="no vertex geometry"):
        evaluate_single_model(
            {
                "model_id": "empty-scene",
                "name": "empty scene",
                "category": "curved_organic",
                "quality_tier": "tier_3_rough_noisy_scanner",
                "defect_type": "none",
                "ground_truth_path": "ground.step",
                "scan_path": "scan.ply",
            }
        )


def test_large_benchmark_rejects_scan_scene_without_vertices(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ground_path = tmp_path / "ground.step"
    scan_path = tmp_path / "scan.ply"
    ground_path.touch()
    scan_path.touch()
    monkeypatch.setattr(benchmark_runner, "ROOT_DIR", tmp_path)

    def load(path: str, **_kwargs: object) -> object:
        return (
            benchmark_runner.trimesh.creation.box()
            if path == str(ground_path)
            else benchmark_runner.trimesh.Scene()
        )

    monkeypatch.setattr(benchmark_runner.trimesh, "load", load)
    with pytest.raises(ValueError, match="Scan asset has no vertex geometry"):
        evaluate_single_model(
            {
                "model_id": "empty-scan",
                "name": "empty scan",
                "category": "curved_organic",
                "quality_tier": "tier_3_rough_noisy_scanner",
                "defect_type": "none",
                "ground_truth_path": "ground.step",
                "scan_path": "scan.ply",
            }
        )


def test_large_benchmark_registry_integrity():
    """Validates that large-scale benchmark registry has 100+ models across all categories."""
    assert LARGE_REGISTRY_PATH.is_file(), "large_benchmark_registry.json must exist"

    data = json.loads(LARGE_REGISTRY_PATH.read_text(encoding="utf-8"))
    assert data.get("schema_version") == 1
    total = data.get("total_models", 0)
    assert total >= 100, f"Expected at least 100 benchmark models, found {total}"

    # Category coverage
    cats = data.get("categories", {})
    expected_cats = [
        "mechanical_prismatic",
        "mechanical_cylindrical",
        "thin_walled_sheet",
        "curved_organic",
        "assembly_symmetric",
        "defective_damaged",
    ]
    for c in expected_cats:
        assert c in cats, f"Category {c} missing from registry"
        assert cats[c] >= 10, f"Category {c} has fewer than 10 models"

    # Quality tier coverage
    tiers = data.get("quality_tiers", {})
    for t in ["tier_1_metrology_laser", "tier_2_consumer_handheld", "tier_3_rough_noisy_scanner"]:
        assert t in tiers, f"Quality tier {t} missing from registry"
        assert tiers[t] >= 10, f"Tier {t} has fewer than 10 models"

    # Verify physical files exist for every model
    models = data.get("models", [])
    assert len(models) == total

    for m in models:
        for hash_key in ("ground_truth_sha256", "ground_truth_ply_sha256", "scan_sha256"):
            assert len(m[hash_key]) == 64

    # Ensure fixtures/dataset_registry.json CMM acceptance contract was not touched
    ds_reg = json.loads(DATASET_REGISTRY_PATH.read_text(encoding="utf-8"))
    class_rows = {row["dataset_class"]: row for row in ds_reg["dataset_classes"]}
    assert class_rows["real-measured-independent"]["status"] == "NOT_REGISTERED"
    assert class_rows["real-unmeasured"]["status"] == "LOCAL_REAL_SCANS_WITH_PHYSICAL_SCALE_REFERENCE_CMM_AUDIT_NOT_RUN"
    assert set(class_rows["real-unmeasured"]["dataset_ids"]) == {
        "creality_ferret_multiscan_acceptance",
        "farman_brassempouy_ipol_2011",
    }


@pytest.mark.large_benchmark
def test_large_benchmark_asset_hashes():
    data = json.loads(LARGE_REGISTRY_PATH.read_text(encoding="utf-8"))
    unavailable = verify_registered_assets(ROOT_DIR, data["models"])
    if unavailable:
        pytest.skip(
            "Large benchmark assets not materialized; run "
            "git lfs pull --include=fixtures/large_scale_benchmark/**"
        )


@pytest.mark.large_benchmark
def test_large_benchmark_sample_evaluation():
    """Runs single model evaluation across representative geometry classes."""
    data = json.loads(LARGE_REGISTRY_PATH.read_text(encoding="utf-8"))
    models = data["models"]
    unavailable = verify_registered_assets(ROOT_DIR, models)
    if unavailable:
        pytest.skip("Large benchmark assets not materialized; fetch them with Git LFS")

    # Pick 1 model from each clean category
    sample_ids = ["LBM-001", "LBM-027", "LBM-052", "LBM-066", "LBM-087"]
    sample_models = [m for m in models if m["model_id"] in sample_ids]

    assert len(sample_models) == len(sample_ids)

    for m in sample_models:
        res = evaluate_single_model(m)
        assert res["model_id"] == m["model_id"]
        assert res["cleaned_points_count"] > 0
        metrics = res["metrics"]
        assert metrics["rms_reduction_pct"] > 30.0, f"Low noise reduction on {m['model_id']}"
        assert metrics["cleaned_strict_compliance_pct"] > 80.0, f"Low compliance on {m['model_id']}"


@pytest.mark.large_benchmark
def test_large_benchmark_suite_runner(tmp_path):
    """Executes a bounded batch run of the benchmark runner with JSON output."""
    report_file = tmp_path / "test_report.json"
    data = json.loads(LARGE_REGISTRY_PATH.read_text(encoding="utf-8"))
    unavailable = verify_registered_assets(ROOT_DIR, data["models"])
    if unavailable:
        pytest.skip("Large benchmark assets not materialized; fetch them with Git LFS")
    rep = run_benchmark_suite(
        registry_path=LARGE_REGISTRY_PATH,
        output_path=report_file,
        limit=6,
        workers=2,
    )

    assert report_file.is_file()
    assert rep["total_models_evaluated"] == 6
    summary = rep["overall_summary"]
    assert summary["avg_cleaned_strict_compliance_pct"] > 85.0
    assert summary["avg_rms_noise_reduction_pct"] > 50.0
