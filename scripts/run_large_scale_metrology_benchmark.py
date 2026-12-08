#!/usr/bin/env python3
"""Large-Scale Metrology Benchmark Runner (120+ CAD & Scan Models).

Executes parallelized dimensional metrology inspection across 120 diverse
CAD and real/simulated 3D scan models spanning:
- Prismatic, Cylindrical, Thin-Walled, Freeform, Assembly/Symmetric, and Defective parts
- Quality Tiers: Tier 1 (Metrology Laser), Tier 2 (Consumer Handheld), Tier 3 (Harsh/Noisy)
- Defect Types: Sensor noise, blind spot occlusion, asymmetric breakage, perforated holes, clutter

Evaluates strict bidirectional compliance (excess + missing material) against ISO 2768 standards.
Outputs structured JSON report to `reports/large_scale_metrology_report.json`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery.auto_cleaning import auto_clean_hobby_scan
from scan2cad_recovery.metrology import get_iso_tolerance
from scan2cad_recovery.metrology_benchmark import (
    benchmark_cleaning_accuracy,
    compute_bidirectional_metrology_analysis,
)
from scan2cad_recovery.symmetry_analysis import detect_bilateral_symmetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("large_benchmark_runner")

ROOT_DIR = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT_DIR / "fixtures" / "large_benchmark_registry.json"
DEFAULT_REPORT_PATH = ROOT_DIR / "reports" / "large_scale_metrology_report.json"


def evaluate_single_model(model_meta: dict[str, Any]) -> dict[str, Any]:
    """Evaluates a single benchmark model (cleaning + CAD snapping + metrology inspection)."""
    mid = model_meta["model_id"]
    name = model_meta["name"]
    category = model_meta["category"]
    tier = model_meta["quality_tier"]
    defect_type = model_meta["defect_type"]

    gt_rel = model_meta["ground_truth_path"]
    scan_rel = model_meta["scan_path"]
    gt_file = ROOT_DIR / gt_rel
    scan_file = ROOT_DIR / scan_rel

    if not gt_file.is_file() or not scan_file.is_file():
        raise FileNotFoundError(f"Missing file for {mid}: {gt_file} or {scan_file}")

    # 1. Load ground truth surface points
    gt_ply_rel = model_meta.get("ground_truth_ply_path")
    gt_ply_file = ROOT_DIR / gt_ply_rel if gt_ply_rel else None

    if gt_ply_file and gt_ply_file.is_file():
        loaded_ply = trimesh.load(str(gt_ply_file))
        vertices = getattr(loaded_ply, "vertices", None)
        if vertices is None:
            raise ValueError(f"Ground truth PLY has no vertex geometry: {gt_ply_file}")
        gt_pts = np.asarray(vertices, dtype=np.float64)
    else:
        loaded_gt = trimesh.load(str(gt_file), skip_materials=True)
        if isinstance(loaded_gt, trimesh.Scene):
            geoms: list[Any] = []
            for geometry in loaded_gt.geometry.values():
                vertices = getattr(geometry, "vertices", None)
                if vertices is not None and len(vertices) > 0:
                    geoms.append(geometry)
            if not geoms:
                raise ValueError(
                    f"Ground truth scene has no vertex geometry: {gt_file}"
                )
            gt_mesh = trimesh.util.concatenate(geoms)
        else:
            gt_mesh = loaded_gt

        faces = getattr(gt_mesh, "faces", None)
        if faces is not None and len(faces) > 0:
            sampled, _ = trimesh.sample.sample_surface(
                cast(trimesh.Trimesh, gt_mesh), 2000, seed=42
            )
            gt_pts = np.asarray(sampled, dtype=np.float64)
        else:
            vertices = getattr(gt_mesh, "vertices", None)
            if vertices is None:
                raise ValueError(f"Ground truth asset has no vertex geometry: {gt_file}")
            gt_pts = np.asarray(vertices, dtype=np.float64)
            if len(gt_pts) > 2000:
                idx = np.random.default_rng(42).choice(len(gt_pts), size=2000, replace=False)
                gt_pts = gt_pts[idx]

    # 2. Load raw scan points
    scan_mesh = trimesh.load(str(scan_file))
    scan_vertices = getattr(scan_mesh, "vertices", None)
    if scan_vertices is None:
        raise ValueError(f"Scan asset has no vertex geometry: {scan_file}")
    raw_pts = np.asarray(scan_vertices, dtype=np.float64)

    extents = gt_pts.max(axis=0) - gt_pts.min(axis=0)
    max_extent = float(np.max(extents))

    # Tolerance per ISO 2768
    iso_class = model_meta.get("iso_tolerance_class", "m")
    tolerance_mm = get_iso_tolerance(max_extent, tolerance_class=iso_class)

    # 3. Clean & Snap scan
    should_snap = category in ("mechanical_prismatic", "mechanical_cylindrical", "thin_walled_sheet")
    heal_sym = defect_type == "asymmetric_damage"
    close_h = defect_type == "perforated_holes"

    t0 = time.perf_counter()
    clean_res = auto_clean_hobby_scan(
        raw_pts,
        std_ratio=2.0,
        snap_primitives=should_snap,
        heal_symmetry=heal_sym,
        close_holes=close_h,
    )
    cleaned_pts = clean_res["points"]
    t_clean = time.perf_counter() - t0

    # 4. Strict Metrology Accuracy Benchmark
    bench = benchmark_cleaning_accuracy(
        raw_pts,
        cleaned_pts,
        gt_pts,
        tolerance_mm=tolerance_mm,
    )

    clean_bidi = bench["cleaned_bidirectional"]
    raw_bidi = bench["raw_bidirectional"]

    passed_iso = clean_bidi["strict_compliance_pct"] >= 90.0

    return {
        "model_id": mid,
        "name": name,
        "category": category,
        "quality_tier": tier,
        "defect_type": defect_type,
        "max_extent_mm": round(max_extent, 3),
        "tolerance_mm": round(tolerance_mm, 4),
        "iso_tolerance_class": iso_class,
        "raw_points_count": len(raw_pts),
        "cleaned_points_count": len(cleaned_pts),
        "outliers_removed": len(raw_pts) - len(cleaned_pts),
        "clean_duration_sec": round(t_clean, 4),
        "metrics": {
            "raw_rms_mm": round(bench["raw_metrics"]["rms_distance_mm"], 4),
            "cleaned_rms_mm": round(bench["cleaned_metrics"]["rms_distance_mm"], 4),
            "rms_reduction_pct": round(bench["improvements"]["rms_reduction_pct"], 2),
            "raw_strict_compliance_pct": round(raw_bidi["strict_compliance_pct"], 2),
            "cleaned_strict_compliance_pct": round(clean_bidi["strict_compliance_pct"], 2),
            "strict_compliance_gain_pct": round(bench["improvements"]["strict_compliance_gain_pct"], 2),
            "excess_compliance_pct": round(clean_bidi["excess_material"]["compliance_pct"], 2),
            "missing_coverage_pct": round(clean_bidi["missing_material"]["coverage_pct"], 2),
            "cleaned_hausdorff_mm": round(bench["cleaned_metrics"]["max_distance_mm"], 4),
            "cleaned_chamfer_mm": round(bench["cleaned_chamfer_mm"], 4),
            "primitives_snapped": clean_res["primitive_snap_metrics"].get("snapped_points", 0),
            "symmetry_healed_points": clean_res["symmetry_metrics"].get("healed_points", 0),
        },
        "passed_iso": passed_iso,
    }


def run_benchmark_suite(
    registry_path: Path = REGISTRY_PATH,
    output_path: Path = DEFAULT_REPORT_PATH,
    limit: int | None = None,
    category_filter: str | None = None,
    tier_filter: str | None = None,
    workers: int = 4,
) -> dict[str, Any]:
    if not registry_path.is_file():
        raise FileNotFoundError(f"Registry not found: {registry_path}")

    with open(registry_path, encoding="utf-8") as registry_file:
        reg_data = json.load(registry_file)

    models = reg_data["models"]
    if category_filter:
        models = [m for m in models if m["category"] == category_filter]
    if tier_filter:
        models = [m for m in models if m["quality_tier"] == tier_filter]
    if limit is not None and limit > 0:
        models = models[:limit]

    logger.info("Executing benchmark for %d models across %d worker processes...", len(models), workers)

    t_start = time.perf_counter()
    results: list[dict[str, Any]] = []

    if workers > 1 and len(models) > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(evaluate_single_model, m) for m in models]
            for i, future in enumerate(concurrent.futures.as_completed(futures), 1):
                try:
                    res = future.result()
                    results.append(res)
                    if i % 10 == 0 or i == len(models):
                        logger.info("Progress: %d / %d completed", i, len(models))
                except Exception as exc:
                    logger.error("Error evaluating model: %s", exc)
    else:
        for i, m in enumerate(models, 1):
            try:
                res = evaluate_single_model(m)
                results.append(res)
                if i % 10 == 0 or i == len(models):
                    logger.info("Progress: %d / %d completed", i, len(models))
            except Exception as exc:
                logger.error("Error evaluating model %s: %s", m["model_id"], exc)

    total_time = time.perf_counter() - t_start
    results.sort(key=lambda r: r["model_id"])

    # Aggregations
    total_evaluated = len(results)
    if total_evaluated == 0:
        logger.warning("No models evaluated.")
        return {}

    avg_raw_compliance = float(np.mean([r["metrics"]["raw_strict_compliance_pct"] for r in results]))
    avg_cleaned_compliance = float(np.mean([r["metrics"]["cleaned_strict_compliance_pct"] for r in results]))
    avg_rms_reduction = float(np.mean([r["metrics"]["rms_reduction_pct"] for r in results]))
    avg_excess_compliance = float(np.mean([r["metrics"]["excess_compliance_pct"] for r in results]))
    avg_missing_coverage = float(np.mean([r["metrics"]["missing_coverage_pct"] for r in results]))
    total_passed_iso = sum(1 for r in results if r["passed_iso"])

    # Category breakdown
    category_stats: dict[str, dict[str, Any]] = {}
    for r in results:
        cat = r["category"]
        if cat not in category_stats:
            category_stats[cat] = {
                "count": 0,
                "passed_iso": 0,
                "raw_compliance_pcts": [],
                "cleaned_compliance_pcts": [],
                "rms_reduction_pcts": [],
            }
        category_stats[cat]["count"] += 1
        if r["passed_iso"]:
            category_stats[cat]["passed_iso"] += 1
        category_stats[cat]["raw_compliance_pcts"].append(r["metrics"]["raw_strict_compliance_pct"])
        category_stats[cat]["cleaned_compliance_pcts"].append(r["metrics"]["cleaned_strict_compliance_pct"])
        category_stats[cat]["rms_reduction_pcts"].append(r["metrics"]["rms_reduction_pct"])

    cat_summary = {}
    for cat, data in category_stats.items():
        cat_summary[cat] = {
            "count": data["count"],
            "passed_iso_count": data["passed_iso"],
            "pass_rate_pct": round(data["passed_iso"] / data["count"] * 100.0, 1),
            "avg_raw_compliance_pct": round(float(np.mean(data["raw_compliance_pcts"])), 2),
            "avg_cleaned_compliance_pct": round(float(np.mean(data["cleaned_compliance_pcts"])), 2),
            "avg_rms_reduction_pct": round(float(np.mean(data["rms_reduction_pcts"])), 2),
        }

    # Tier breakdown
    tier_stats: dict[str, dict[str, Any]] = {}
    for r in results:
        tier = r["quality_tier"]
        if tier not in tier_stats:
            tier_stats[tier] = {
                "count": 0,
                "passed_iso": 0,
                "cleaned_compliance_pcts": [],
                "rms_reduction_pcts": [],
            }
        tier_stats[tier]["count"] += 1
        if r["passed_iso"]:
            tier_stats[tier]["passed_iso"] += 1
        tier_stats[tier]["cleaned_compliance_pcts"].append(r["metrics"]["cleaned_strict_compliance_pct"])
        tier_stats[tier]["rms_reduction_pcts"].append(r["metrics"]["rms_reduction_pct"])

    tier_summary = {}
    for tier, data in tier_stats.items():
        tier_summary[tier] = {
            "count": data["count"],
            "passed_iso_count": data["passed_iso"],
            "pass_rate_pct": round(data["passed_iso"] / data["count"] * 100.0, 1),
            "avg_cleaned_compliance_pct": round(float(np.mean(data["cleaned_compliance_pcts"])), 2),
            "avg_rms_reduction_pct": round(float(np.mean(data["rms_reduction_pcts"])), 2),
        }

    report = {
        "benchmark_name": "Scan2CAD Large-Scale Metrology Benchmark",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_models_evaluated": total_evaluated,
        "total_execution_time_sec": round(total_time, 2),
        "overall_summary": {
            "avg_raw_strict_compliance_pct": round(avg_raw_compliance, 2),
            "avg_cleaned_strict_compliance_pct": round(avg_cleaned_compliance, 2),
            "compliance_gain_pct": round(avg_cleaned_compliance - avg_raw_compliance, 2),
            "avg_rms_noise_reduction_pct": round(avg_rms_reduction, 2),
            "avg_excess_material_compliance_pct": round(avg_excess_compliance, 2),
            "avg_missing_geometry_coverage_pct": round(avg_missing_coverage, 2),
            "passed_iso_2768_count": total_passed_iso,
            "passed_iso_2768_rate_pct": round(total_passed_iso / total_evaluated * 100.0, 1),
        },
        "by_category": cat_summary,
        "by_quality_tier": tier_summary,
        "detailed_results": results,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Saved large-scale metrology report to: %s", output_path)

    # Print markdown table
    print("\n" + "=" * 80)
    print(" SCAN2CAD LARGE-SCALE METROLOGY BENCHMARK REPORT (120 MODELS)")
    print("=" * 80)
    print(f"Total Evaluated: {total_evaluated} models in {total_time:.2f} s")
    print(f"Overall Cleaned Strict Compliance: {avg_cleaned_compliance:.1f} % (Gain: +{avg_cleaned_compliance - avg_raw_compliance:.1f} %)")
    print(f"Overall Noise Reduction:          {avg_rms_reduction:.1f} %")
    print(f"Models Meeting ISO 2768 (>90%):    {total_passed_iso} / {total_evaluated} ({total_passed_iso / total_evaluated * 100.0:.1f} %)")
    print("\nBreakdown by Category:")
    print(f"{'Category':<28} | {'Count':<5} | {'Cleaned %':<9} | {'Gain %':<8} | {'Noise Red %':<11} | {'Pass Rate':<9}")
    print("-" * 80)
    for cat, s in cat_summary.items():
        print(f"{cat:<28} | {s['count']:<5} | {s['avg_cleaned_compliance_pct']:<9.1f} | +{s['avg_cleaned_compliance_pct'] - s['avg_raw_compliance_pct']:<7.1f} | {s['avg_rms_reduction_pct']:<11.1f} | {s['pass_rate_pct']:.1f} %")

    print("\nBreakdown by Quality Tier:")
    print(f"{'Quality Tier':<30} | {'Count':<5} | {'Cleaned %':<9} | {'Noise Red %':<11} | {'Pass Rate':<9}")
    print("-" * 75)
    for tier, s in tier_summary.items():
        print(f"{tier:<30} | {s['count']:<5} | {s['avg_cleaned_compliance_pct']:<9.1f} | {s['avg_rms_reduction_pct']:<11.1f} | {s['pass_rate_pct']:.1f} %")
    print("=" * 80 + "\n")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run large-scale metrology benchmark.")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of models evaluated")
    parser.add_argument("--category", type=str, default=None, help="Filter by geometry category")
    parser.add_argument("--tier", type=str, default=None, help="Filter by quality tier")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4), help="Number of worker processes")
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH, help="Path for JSON report")
    args = parser.parse_args()

    run_benchmark_suite(
        limit=args.limit,
        category_filter=args.category,
        tier_filter=args.tier,
        workers=args.workers,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()
