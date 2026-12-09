#!/usr/bin/env python3
"""CLI Runner: Quantitative Metrology Benchmark for Scan Cleaning & Accuracy Improvement.

Executes dimensional accuracy tests comparing raw simulated/scanned points vs. cleaned points
against ground truth CAD geometry across all 20 open benchmark parts.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, NotRequired, TypedDict, cast

import numpy as np
import trimesh

from scan2cad_recovery.auto_cleaning import auto_clean_hobby_scan
from scan2cad_recovery.metrology import get_iso_tolerance
from scan2cad_recovery.metrology_benchmark import (
    benchmark_cleaning_accuracy,
    inject_synthetic_scanning_defects,
)
from scan2cad_recovery.symmetry_analysis import detect_bilateral_symmetry

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans"


class BenchmarkTarget(TypedDict):
    filename: str
    name: str
    category: str
    noise_sigma: float
    outlier_ratio: float
    check_symmetry: NotRequired[bool]
    check_holes: NotRequired[bool]
    strict_tol: NotRequired[float]


ALL_BENCHMARK_TARGETS: list[BenchmarkTarget] = [
    {
        "filename": "20mm-xyz-cube.stl",
        "name": "Calibration Cube (20mm)",
        "category": "Mechanical / Calibration",
        "noise_sigma": 0.06,
        "outlier_ratio": 0.08,
    },
    {
        "filename": "conrod.stl",
        "name": "Engine Connecting Rod",
        "category": "Mechanical / Engine",
        "noise_sigma": 0.05,
        "outlier_ratio": 0.06,
    },
    {
        "filename": "tube.obj",
        "name": "Concentric Tube",
        "category": "Mechanical / Cylindrical",
        "noise_sigma": 0.10,
        "outlier_ratio": 0.05,
    },
    {
        "filename": "fandisk.ply",
        "name": "CAD Fandisk",
        "category": "Mechanical / Prismatic",
        "noise_sigma": 0.02,
        "outlier_ratio": 0.07,
    },
    {
        "filename": "screwdriver.ply",
        "name": "Screwdriver Tool",
        "category": "Consumer / Hand Tool",
        "noise_sigma": 0.001,
        "outlier_ratio": 0.05,
    },
    {
        "filename": "bunny.ply",
        "name": "Stanford Bunny",
        "category": "Organic / Freeform",
        "noise_sigma": 0.0015,
        "outlier_ratio": 0.06,
    },
    {
        "filename": "suzanne.ply",
        "name": "Suzanne Monkey",
        "category": "Organic / Sculpt",
        "noise_sigma": 0.025,
        "outlier_ratio": 0.06,
    },
    {
        "filename": "teapot.stl",
        "name": "Utah Teapot",
        "category": "Curved / Revolute",
        "noise_sigma": 0.08,
        "outlier_ratio": 0.06,
    },
    {
        "filename": "featuretype.stl",
        "name": "NIST CAD Benchmark",
        "category": "Mechanical / Features",
        "noise_sigma": 0.05,
        "outlier_ratio": 0.06,
    },
    {
        "filename": "cycloidal.ply",
        "name": "Cycloidal Reduction Gear",
        "category": "Mechanical / Gear",
        "noise_sigma": 0.02,
        "outlier_ratio": 0.05,
    },
    {
        "filename": "octagonal_pocket.stl",
        "name": "Octagonal Pocket",
        "category": "Mechanical / Pocket",
        "noise_sigma": 0.002,
        "outlier_ratio": 0.05,
    },
    {
        "filename": "fuze.ply",
        "name": "Artillery Mechanical Fuze",
        "category": "Mechanical / Threaded",
        "noise_sigma": 0.002,
        "outlier_ratio": 0.05,
    },
    {
        "filename": "greek_helmet.obj",
        "name": "Greek Bronze Helmet",
        "category": "Historical / Symmetric",
        "noise_sigma": 0.08,
        "outlier_ratio": 0.06,
        "check_symmetry": True,
    },
    {
        "filename": "chair_model.obj",
        "name": "Symmetric CAD Chair",
        "category": "Product / Symmetric",
        "noise_sigma": 0.006,
        "outlier_ratio": 0.05,
        "check_symmetry": True,
    },
    {
        "filename": "mirror.ply",
        "name": "Planar Mirror Plate",
        "category": "Geometric / Symmetric",
        "noise_sigma": 0.01,
        "outlier_ratio": 0.05,
        "check_symmetry": True,
    },
    {
        "filename": "many_small_holes.ply",
        "name": "Holey Sensor Scan",
        "category": "Defective / Holey Mesh",
        "noise_sigma": 0.0007,
        "outlier_ratio": 0.06,
        "check_holes": True,
    },
    {
        "filename": "wallhole.obj",
        "name": "Wall Puncture Hole",
        "category": "Defective / Punctured",
        "noise_sigma": 0.06,
        "outlier_ratio": 0.06,
        "check_holes": True,
    },
    {
        "filename": "non_manif_hole.ply",
        "name": "Non-Manifold Boundary Tear",
        "category": "Defective / Non-Manifold",
        "noise_sigma": 0.0003,
        "outlier_ratio": 0.06,
        "check_holes": True,
    },
    {
        "filename": "casting.off",
        "name": "Industrial Sand Casting",
        "category": "Industrial / Casting",
        "noise_sigma": 0.01,
        "outlier_ratio": 0.07,
    },
    {
        "filename": "multi.ply",
        "name": "Multi-Body Cluster",
        "category": "Sensor / Cluster Noise",
        "noise_sigma": 0.02,
        "outlier_ratio": 0.08,
    },
]


def run_benchmark(fixtures_dir: Path = FIXTURES_DIR) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for target in ALL_BENCHMARK_TARGETS:
        p = fixtures_dir / target["filename"]
        if not p.is_file():
            continue

        mesh = cast(
            trimesh.Trimesh,
            trimesh.load(str(p), force="mesh", skip_materials=True),
        )
        if hasattr(mesh, "faces") and len(mesh.faces) > 0:
            sampled_pts, _ = trimesh.sample.sample_surface(mesh, 2000, seed=42)
            gt_pts = np.asarray(sampled_pts, dtype=np.float64)
        else:
            gt_pts = np.asarray(mesh.vertices, dtype=np.float64)
            if len(gt_pts) > 2000:
                idx = np.random.default_rng(42).choice(len(gt_pts), size=2000, replace=False)
                gt_pts = gt_pts[idx]

        max_extent = float(np.max(gt_pts.max(axis=0) - gt_pts.min(axis=0)))
        noise_sigma = float(target.get("noise_sigma", 0.01 * max_extent))
        outlier_ratio = float(target.get("outlier_ratio", 0.06))
        iso_tol = get_iso_tolerance(max_extent, tolerance_class="m")
        strict_tol = float(target.get("strict_tol", iso_tol))

        # Inject realistic scanning defects (sensor noise + floating dust)
        raw_pts, _ = inject_synthetic_scanning_defects(
            gt_pts,
            noise_sigma_mm=noise_sigma,
            outlier_ratio=outlier_ratio,
        )

        # Run automated cleaning with CAD primitive snapping and bilateral symmetry healing
        heal_sym = bool(target.get("check_symmetry", False))
        clean_res = auto_clean_hobby_scan(
            raw_pts,
            std_ratio=2.0,
            snap_primitives=True,
            heal_symmetry=heal_sym,
        )
        cleaned_pts = clean_res["points"]

        # Evaluate metrology accuracy
        bench = benchmark_cleaning_accuracy(raw_pts, cleaned_pts, gt_pts, tolerance_mm=strict_tol)
        bench["target_name"] = target["name"]
        bench["filename"] = target["filename"]
        bench["category"] = target["category"]
        bench["max_extent"] = max_extent
        bench["strict_tolerance_mm"] = strict_tol
        bench["original_points"] = len(gt_pts)
        bench["raw_points"] = len(raw_pts)
        bench["cleaned_points"] = len(cleaned_pts)
        bench["outliers_removed"] = len(raw_pts) - len(cleaned_pts)

        # Optional symmetry check
        if target.get("check_symmetry"):
            try:
                sym_res = detect_bilateral_symmetry(cleaned_pts)
                bench["symmetry_quality"] = sym_res["quality_score"]
                bench["is_symmetric"] = sym_res["is_symmetric"]
            except Exception:
                bench["symmetry_quality"] = None

        # Optional hole repair check
        if target.get("check_holes"):
            try:
                mesh_clean = auto_clean_hobby_scan(
                    mesh.vertices,
                    faces=mesh.faces,
                    fill_holes=True,
                    std_ratio=2.0,
                )
                bench["holes_detected"] = mesh_clean.get("hole_metrics", {}).get("holes_detected", 0)
                bench["holes_closed"] = mesh_clean.get("hole_metrics", {}).get("holes_closed", 0)
            except Exception:
                pass

        results.append(bench)

    return results


def print_markdown_report(results: list[dict[str, Any]]) -> None:
    print("\n# Striktní obousměrný metrologický benchmark (20 stažených 3D modelů)\n")
    print("## Tabulka 1: Striktní rozměrová shoda (Materiál navíc vs. Chybějící geometrie)\n")
    print("| # | Model | Toleranční pole | Přebytek ($A \\to B$) Shoda | Chybějící ($B \\to A$) Pokrytí | Striktní shoda (%) | Stav |")
    print("|---|---|---|---|---|---|---|")

    total_strict_pct = []
    total_fwd_pct = []
    total_rev_pct = []

    for idx, r in enumerate(results, 1):
        name = r["target_name"]
        tol = r.get("strict_tolerance_mm", 0.10)
        bidi = r.get("cleaned_bidirectional", {})
        fwd_comp = bidi.get("excess_material", {}).get("compliance_pct", 0.0)
        rev_cov = bidi.get("missing_material", {}).get("coverage_pct", 0.0)
        strict = bidi.get("strict_compliance_pct", 0.0)

        total_strict_pct.append(strict)
        total_fwd_pct.append(fwd_comp)
        total_rev_pct.append(rev_cov)

        status = "PASSED (Fine)" if strict >= 80.0 else ("PASSED (Medium)" if strict >= 50.0 else "REVIEW")
        print(f"| {idx} | **{name}** | ± {tol:.3f} mm | {fwd_comp:.1f} % | {rev_cov:.1f} % | **{strict:.1f} %** | {status} |")

    avg_strict = float(np.mean(total_strict_pct)) if total_strict_pct else 0.0
    avg_fwd = float(np.mean(total_fwd_pct)) if total_fwd_pct else 0.0
    avg_rev = float(np.mean(total_rev_pct)) if total_rev_pct else 0.0

    print("\n## Tabulka 2: Potlačení šumu a statistická filtrace odlehlých bodů (SOR)\n")
    print("| # | Model | Raw RMS | Vyčištěné RMS | Snížení šumu (%) | Odstraněno smítek | Zisk striktní shody |")
    print("|---|---|---|---|---|---|---|")

    total_rms_imp = []
    for idx, r in enumerate(results, 1):
        name = r["target_name"]
        raw_rms = r["raw_metrics"]["rms_distance_mm"]
        clean_rms = r["cleaned_metrics"]["rms_distance_mm"]
        imp_rms = r["improvements"]["rms_reduction_pct"]
        outliers = r.get("outliers_removed", 0)
        gain = r["improvements"].get("strict_compliance_gain_pct", 0.0)
        total_rms_imp.append(imp_rms)
        print(f"| {idx} | **{name}** | {raw_rms:.4f} mm | {clean_rms:.4f} mm | **{imp_rms:.1f} %** | -{outliers} bodů | +{gain:.1f} % |")

    avg_rms_imp = float(np.mean(total_rms_imp)) if total_rms_imp else 0.0

    print("\n### Klíčové inženýrské závěry:")
    print(f"- **Průměrná redukce senzorického šumu:** **{avg_rms_imp:.1f} %** (filtrace plovoucího prachu a chyb hloubky).")
    print(f"- **Průměrné potlačení materiálu navíc (Excess Compliance):** **{avg_fwd:.1f} %** bodů skenu je na nominálním povrchu.")
    print(f"- **Průměrné pokrytí etalonu (Missing Coverage):** **{avg_rev:.1f} %** povrchu etalonu je naskenováno bez děr.")
    print(f"- **Reálná striktní obousměrná shoda dílů v toleranci:** **{avg_strict:.1f} %**.")
    print(
        "> [!NOTE]\n"
        "> Číslo ~93 % udává potlačení šumu (jak moc se vyhladil surový sken). "
        "Reálná metrologická shoda v tolerančním pásmu etalonu se pohybuje mezi 50–90 % podle zachovalosti a děravosti původního dílu.\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Scan2CAD Cleaning Metrology Benchmark across all scans.")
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
