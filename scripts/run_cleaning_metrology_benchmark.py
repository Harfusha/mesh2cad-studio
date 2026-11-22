#!/usr/bin/env python3
"""CLI Runner: Quantitative Metrology Benchmark for Scan Cleaning & Accuracy Improvement.

Executes dimensional accuracy tests comparing raw simulated/scanned points vs. cleaned points
against ground truth CAD geometry across open benchmark parts.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery.auto_cleaning import auto_clean_hobby_scan
from scan2cad_recovery.metrology_benchmark import (
    benchmark_cleaning_accuracy,
    inject_synthetic_scanning_defects,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans"

BENCHMARK_TARGETS = [
    {
        "filename": "20mm-xyz-cube.stl",
        "name": "Calibration Cube (20mm)",
        "noise_sigma_mm": 0.15,
        "outlier_ratio": 0.08,
    },
    {
        "filename": "conrod.stl",
        "name": "Engine Connecting Rod",
        "noise_sigma_mm": 0.20,
        "outlier_ratio": 0.06,
    },
    {
        "filename": "tube.obj",
        "name": "Concentric Tube",
        "noise_sigma_mm": 0.10,
        "outlier_ratio": 0.05,
    },
    {
        "filename": "fandisk.ply",
        "name": "CAD Fandisk",
        "noise_sigma_mm": 0.25,
        "outlier_ratio": 0.07,
    },
    {
        "filename": "screwdriver.ply",
        "name": "Screwdriver Tool",
        "noise_sigma_mm": 0.20,
        "outlier_ratio": 0.05,
    },
]


def run_benchmark(fixtures_dir: Path = FIXTURES_DIR) -> list[dict]:
    results = []
    for target in BENCHMARK_TARGETS:
        p = fixtures_dir / target["filename"]
        if not p.is_file():
            continue

        mesh = trimesh.load(str(p), force="mesh")
        gt_pts = np.asarray(mesh.vertices, dtype=np.float64)
        if len(gt_pts) > 2000:
            # Subsample for fast benchmark
            idx = np.random.default_rng(42).choice(len(gt_pts), size=2000, replace=False)
            gt_pts = gt_pts[idx]

        # Inject realistic scanning defects (sensor noise + floating dust)
        raw_pts, _ = inject_synthetic_scanning_defects(
            gt_pts,
            noise_sigma_mm=target["noise_sigma_mm"],
            outlier_ratio=target["outlier_ratio"],
        )

        # Run automated cleaning
        clean_res = auto_clean_hobby_scan(raw_pts, std_ratio=2.0)
        cleaned_pts = clean_res["points"]

        # Evaluate metrology accuracy
        bench = benchmark_cleaning_accuracy(raw_pts, cleaned_pts, gt_pts)
        bench["target_name"] = target["name"]
        bench["filename"] = target["filename"]
        bench["original_points"] = len(gt_pts)
        bench["raw_points"] = len(raw_pts)
        bench["cleaned_points"] = len(cleaned_pts)
        results.append(bench)

    return results


def print_markdown_report(results: list[dict]):
    print("\n# Metrology Benchmark: Raw Scan vs. Cleaned Scan vs. Ground Truth\n")
    print("| Model Name | Raw RMS | Cleaned RMS | RMS Zlepšení (%) | Raw Hausdorff | Cleaned Hausdorff | Blíže k etalonu? |")
    print("|---|---|---|---|---|---|---|")
    for r in results:
        name = r["target_name"]
        raw_rms = r["raw_metrics"]["rms_distance_mm"]
        clean_rms = r["cleaned_metrics"]["rms_distance_mm"]
        imp_rms = r["improvements"]["rms_reduction_pct"]
        raw_hd = r["raw_metrics"]["max_distance_mm"]
        clean_hd = r["cleaned_metrics"]["max_distance_mm"]
        closer = "ANO (PASSED)" if r["improvements"]["closer_to_ground_truth"] else "NE"
        print(f"| **{name}** | {raw_rms:.3f} mm | {clean_rms:.3f} mm | **{imp_rms:.1f} %** | {raw_hd:.3f} mm | {clean_hd:.3f} mm | {closer} |")
    print("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Scan2CAD Cleaning Metrology Benchmark.")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    results = run_benchmark()
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print_markdown_report(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
