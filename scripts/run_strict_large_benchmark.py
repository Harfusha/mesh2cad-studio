#!/usr/bin/env python3
"""Strict Large-Scale Metrology & CAD Reconstruction Benchmark Runner.

Executes dimensional accuracy and reconstruction benchmark across 100+ CAD models
and scans registered in `fixtures/large_benchmark_registry.json`.

Standards & Criteria:
- Strict tolerance standard: ISO 2768-f (Fine / Precision Machining)
- Strict bidirectional compliance: min(excess_material_compliance, missing_material_coverage)
- Realistic multi-tier defect evaluation (Precision, Consumer Ferret Handheld, Severe Occluded)
- Full End-to-End CAD solid reconstruction verification (STEP/B-Rep vs Ground Truth)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import logging
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery.auto_cleaning import auto_clean_hobby_scan
from scan2cad_recovery.metrology import get_iso_tolerance
from scan2cad_recovery.metrology_benchmark import (
    benchmark_cad_reconstruction_accuracy,
    benchmark_cleaning_accuracy,
    inject_aggressive_scanning_defects,
    inject_synthetic_scanning_defects,
)
from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan
from scan2cad_recovery.universal_cad_reconstruction import reconstruct_universal_cad

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("strict_benchmark")

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = WORKSPACE_ROOT / "fixtures" / "strict_large_benchmark_registry.json"
BENCHMARK_DIR = WORKSPACE_ROOT / "fixtures" / "large_scale_benchmark"
REPORT_PATH = WORKSPACE_ROOT / "reports" / "strict_large_metrology_report.json"
ORGANIC_SCAN_ROOT = BENCHMARK_DIR / "organic"
DEFAULT_ORGANIC_SCAN_POINT_BUDGET = 60_000
DEFAULT_ORGANIC_CAD_POINT_BUDGET = 10_000


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _registered_organic_path(relative_path: str) -> Path:
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Organic benchmark path must stay within its dataset: {relative_path}")
    root = (BENCHMARK_DIR / "organic").resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Organic benchmark path escapes its dataset: {relative_path}")
    return path


def _registered_benchmark_path(relative_path: str) -> Path:
    relative = Path(relative_path)
    if relative.is_absolute():
        raise ValueError(f"Benchmark path must be relative: {relative_path}")
    if relative.parts and relative.parts[0].casefold() == "organic":
        organic_relative = Path(*relative.parts[1:]).as_posix()
        return _registered_organic_path(organic_relative)
    root = BENCHMARK_DIR.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Benchmark path must stay within its directory: {relative_path}")
    return path


def evaluate_registered_scan_case(
    case: dict[str, Any], tolerance_class: str = "f"
) -> dict[str, Any]:
    """Validate and clean one registered organic scan, scoring only paired cases."""
    case_id = str(case.get("case_id", case.get("scan_path", "unknown")))
    scan_relative = str(case.get("scan_path", ""))
    try:
        scan_path = _registered_organic_path(scan_relative)
        if not scan_path.is_file():
            return {"case_id": case_id, "error": f"Scan file not found: {scan_relative}"}

        expected_sha256 = str(case.get("sha256", ""))
        actual_sha256 = _sha256_file(scan_path)
        if not expected_sha256 or actual_sha256 != expected_sha256:
            return {
                "case_id": case_id,
                "error": f"Scan SHA-256 mismatch: {scan_relative}",
                "expected_sha256": expected_sha256,
                "actual_sha256": actual_sha256,
            }

        load_started = time.perf_counter()
        loaded = trimesh.load(str(scan_path), process=False, skip_materials=True)
        points = np.asarray(getattr(loaded, "vertices", np.empty((0, 3))), dtype=np.float64)
        load_seconds = time.perf_counter() - load_started
        if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
            return {"case_id": case_id, "error": "Scan has no 3D points"}
        if not np.isfinite(points).all():
            return {"case_id": case_id, "error": "Scan contains non-finite coordinates"}

        expected_points = case.get("point_count")
        if type(expected_points) is int and len(points) != expected_points:
            return {
                "case_id": case_id,
                "error": f"Point count mismatch: expected {expected_points}, found {len(points)}",
            }

        source_point_count = len(points)
        point_budget = int(
            case.get("max_evaluated_points", DEFAULT_ORGANIC_SCAN_POINT_BUDGET)
        )
        if point_budget <= 0:
            return {"case_id": case_id, "error": "Point evaluation budget must be positive"}
        if len(points) > point_budget:
            indices = np.random.default_rng(42).choice(
                len(points), size=point_budget, replace=False
            )
            points = points[indices]

        clean_started = time.perf_counter()
        clean_result = auto_clean_hobby_scan(
            points,
            std_ratio=2.0,
            snap_primitives=True,
            heal_symmetry=False,
        )
        cleaned_points = np.asarray(clean_result.get("points", []), dtype=np.float64)
        cleaning_seconds = time.perf_counter() - clean_started
        if (
            cleaned_points.ndim != 2
            or cleaned_points.shape[1] != 3
            or len(cleaned_points) == 0
            or not np.isfinite(cleaned_points).all()
        ):
            return {"case_id": case_id, "error": "Cleaning produced no finite 3D points"}

        result: dict[str, Any] = {
            "case_id": case_id,
            "scan_path": scan_relative,
            "scan_sha256": actual_sha256,
            "capture_method": case.get("capture_method"),
            "source_point_count": source_point_count,
            "evaluated_point_count": len(points),
            "cleaned_point_count": len(cleaned_points),
            "was_subsampled": len(points) < source_point_count,
            "scan_file_bytes": scan_path.stat().st_size,
            "load_seconds": round(load_seconds, 3),
            "cleaning_seconds": round(cleaning_seconds, 3),
            "reference_model_available": bool(case.get("reference_model_available")),
            "strict_compliance_pct": None,
        }

        if case.get("reference_model_available") is True:
            reference_relative = str(case.get("reference_model_path", ""))
            reference_path = _registered_organic_path(reference_relative)
            if not reference_path.is_file():
                return {
                    "case_id": case_id,
                    "error": f"Reference model not found: {reference_relative}",
                }
            reference_sha256 = _sha256_file(reference_path)
            expected_reference_sha256 = str(case.get("reference_model_sha256", ""))
            if not expected_reference_sha256 or reference_sha256 != expected_reference_sha256:
                return {
                    "case_id": case_id,
                    "error": f"Reference model SHA-256 mismatch: {reference_relative}",
                    "expected_reference_sha256": expected_reference_sha256,
                    "actual_reference_sha256": reference_sha256,
                }
            reference = trimesh.load(
                str(reference_path), force="mesh", process=False, skip_materials=True
            )
            if (
                not isinstance(reference, trimesh.Trimesh)
                or len(reference.vertices) == 0
                or len(reference.faces) == 0
                or not np.isfinite(reference.vertices).all()
            ):
                return {"case_id": case_id, "error": "Reference model is not a finite triangle mesh"}
            reference_points, _ = trimesh.sample.sample_surface(reference, 2000, seed=42)
            max_extent = float(np.max(reference.extents))
            strict_tolerance = float(
                get_iso_tolerance(max_extent, tolerance_class=tolerance_class)
            )
            accuracy = benchmark_cleaning_accuracy(
                points,
                cleaned_points,
                np.asarray(reference_points, dtype=np.float64),
                tolerance_mm=strict_tolerance,
            )
            result.update(accuracy)
            result.update(
                {
                    "status": "PAIRED_SYNTHETIC_ACCURACY_EVALUATED",
                    "reference_model_path": reference_relative,
                    "reference_model_sha256": reference_sha256,
                    "strict_tolerance_mm": strict_tolerance,
                    "tolerance_class": tolerance_class,
                    "physical_metrology_acceptance": False,
                }
            )
        else:
            result["status"] = "INPUT_ONLY_SUCCESS"
        return result
    except Exception as exc:
        return {"case_id": case_id, "error": f"{type(exc).__name__}: {exc}"}


def evaluate_single_model_cleaning(
    model_entry: dict[str, Any],
    tier_name: str = "consumer_handheld",
    tolerance_class: str = "f",
) -> dict[str, Any]:
    """Evaluates cleaning accuracy under strict ISO 2768 tolerance."""
    fname = model_entry["filename"]
    p = BENCHMARK_DIR / fname
    if not p.is_file():
        return {"error": f"File not found: {fname}", "filename": fname}

    try:
        mesh = trimesh.load(str(p), force="mesh", skip_materials=True)
        vertices = np.asarray(
            getattr(mesh, "vertices", np.empty((0, 3))), dtype=np.float64
        )
        if (
            vertices.ndim != 2
            or vertices.shape[1] != 3
            or len(vertices) == 0
            or not np.isfinite(vertices).all()
        ):
            return {
                "error": "Mesh contains no finite 3D vertices",
                "filename": fname,
            }
        faces = getattr(mesh, "faces", None)
        if faces is not None and len(faces) > 0:
            sampled_pts, _ = trimesh.sample.sample_surface(mesh, 2000, seed=42)
            gt_pts = np.asarray(sampled_pts, dtype=np.float64)
        else:
            gt_pts = vertices
            if len(gt_pts) > 2000:
                idx = np.random.default_rng(42).choice(len(gt_pts), size=2000, replace=False)
                gt_pts = gt_pts[idx]
        if gt_pts.ndim != 2 or gt_pts.shape[1] != 3 or len(gt_pts) == 0:
            return {"error": "Mesh produced no finite 3D samples", "filename": fname}
        if not np.isfinite(gt_pts).all():
            return {"error": "Mesh produced no finite 3D samples", "filename": fname}
    except Exception as e:
        return {"error": f"Failed loading mesh: {e}", "filename": fname}

    max_extent = float(np.max(gt_pts.max(axis=0) - gt_pts.min(axis=0)))
    strict_tol = float(get_iso_tolerance(max_extent, tolerance_class=tolerance_class))

    # Match tier params
    tiers = {t["tier"]: t for t in model_entry.get("defect_tiers", [])}
    tier_cfg = tiers.get(tier_name, {
        "noise_sigma_mm": 0.05,
        "outlier_ratio": 0.06,
        "occlusion_ratio": 0.0,
    })

    noise_sigma = float(tier_cfg.get("noise_sigma_mm", 0.05))
    outlier_ratio = float(tier_cfg.get("outlier_ratio", 0.06))
    occlusion_ratio = float(tier_cfg.get("occlusion_ratio", 0.0))

    if occlusion_ratio > 0.0:
        raw_pts, _ = inject_aggressive_scanning_defects(
            gt_pts,
            noise_sigma_mm=noise_sigma,
            outlier_ratio=outlier_ratio,
            occlusion_ratio=occlusion_ratio,
            seed=42,
        )
    else:
        raw_pts, _ = inject_synthetic_scanning_defects(
            gt_pts,
            noise_sigma_mm=noise_sigma,
            outlier_ratio=outlier_ratio,
            seed=42,
        )

    # Clean scan
    heal_sym = bool(model_entry.get("has_bilateral_symmetry", False))
    clean_res = auto_clean_hobby_scan(
        raw_pts,
        std_ratio=2.0,
        snap_primitives=True,
        heal_symmetry=heal_sym,
    )
    cleaned_pts = clean_res["points"]

    bench = benchmark_cleaning_accuracy(raw_pts, cleaned_pts, gt_pts, tolerance_mm=strict_tol)
    bench["filename"] = fname
    bench["model_name"] = model_entry.get("name", fname)
    bench["category"] = model_entry.get("category", "unknown")
    bench["tier"] = tier_name
    bench["max_extent_mm"] = max_extent
    bench["strict_tolerance_mm"] = strict_tol
    bench["tolerance_class"] = tolerance_class

    return bench


def evaluate_cad_reconstruction_pipeline(
    model_entry: dict[str, Any],
    tolerance_class: str = "f",
) -> dict[str, Any]:
    """Executes full End-to-End CAD reconstruction (Scan -> CAD STEP solid) and evaluates accuracy."""
    fname = model_entry["filename"]
    try:
        p = _registered_benchmark_path(fname)
    except ValueError as exc:
        return {"error": str(exc), "filename": fname}
    if not p.is_file():
        return {"error": f"File not found: {fname}", "filename": fname}

    reference_filename = model_entry.get("reference_filename")
    has_reference = (
        reference_filename is not None
        or model_entry.get("reference_model_available") is not False
    )
    try:
        reference_path = (
            _registered_benchmark_path(reference_filename)
            if reference_filename
            else p
        )
    except ValueError as exc:
        return {"error": str(exc), "filename": fname}
    gt_mesh = None
    if has_reference:
        if not reference_path.is_file():
            return {
                "error": f"Reference mesh not found: {reference_path}",
                "filename": fname,
            }
        try:
            gt_mesh = trimesh.load(str(reference_path), force="mesh", skip_materials=True)
        except Exception as e:
            return {"error": f"Failed loading reference mesh: {e}", "filename": fname}

    input_point_count: int | None = None
    cad_input_point_count: int | None = None
    cad_input_subsampled = False
    cad_input_point_budget = model_entry.get("cad_input_point_budget")
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_dir = Path(tmp_dir)
        try:
            reconstruction_input: Path = p
            if type(cad_input_point_budget) is int and cad_input_point_budget > 0:
                loaded_scan = trimesh.load(
                    str(p), process=False, skip_materials=True
                )
                scan_points = np.asarray(
                    getattr(loaded_scan, "vertices", np.empty((0, 3))),
                    dtype=np.float64,
                )
                if (
                    scan_points.ndim != 2
                    or scan_points.shape[1] != 3
                    or len(scan_points) == 0
                    or not np.isfinite(scan_points).all()
                ):
                    return {
                        "error": "CAD input has no finite 3D points",
                        "filename": fname,
                    }
                input_point_count = len(scan_points)
                if len(scan_points) > cad_input_point_budget:
                    selected = np.random.default_rng(42).choice(
                        len(scan_points),
                        size=cad_input_point_budget,
                        replace=False,
                    )
                    scan_points = scan_points[selected]
                    cad_input_subsampled = True
                cad_input_point_count = len(scan_points)
                reconstruction_input = out_dir / "_cad_input.ply"
                point_cloud = cast(Any, trimesh.points.PointCloud)(scan_points)
                cast(Any, point_cloud.export)(reconstruction_input)
            t0 = time.time()
            try:
                res = reconstruct_universal_cad(reconstruction_input, output_dir=out_dir, max_faces=35000)
            except Exception:
                try:
                    res = reconstruct_arbitrary_scan(reconstruction_input, out_dir, scale_mm=1.0, max_faces=35000)
                except Exception:
                    res = reconstruct_arbitrary_scan(reconstruction_input, out_dir, scale_mm=1.0, max_faces=3000)
            elapsed = time.time() - t0
        except Exception as e:
            return {"error": f"Reconstruction failed: {e}", "filename": fname, "success": False}

        step_file = out_dir / "model.step"
        stl_file = out_dir / "model.stl"

        rec_mesh = None
        if stl_file.is_file():
            try:
                rec_mesh = trimesh.load(str(stl_file), force="mesh")
            except Exception:
                pass

        if rec_mesh is None and step_file.is_file():
            # Fallback to general validation info
            pass

        if rec_mesh is not None and gt_mesh is not None:
            accuracy = benchmark_cad_reconstruction_accuracy(
                rec_mesh,
                gt_mesh,
                tolerance_class=tolerance_class,
                sample_count=2000,
            )
            return {
                "filename": fname,
                "reference_filename": str(reference_filename or fname),
                "model_name": model_entry.get("name", fname),
                "category": model_entry.get("category", "unknown"),
                "status": "SUCCESS",
                "solid_count": res.get("solid_count", 0),
                "volume_mm3": res.get("volume_mm3"),
                "reconstruction_strategy": res.get("reconstruction_strategy"),
                "elapsed_seconds": round(elapsed, 2),
                "strict_compliance_pct": accuracy["strict_compliance_pct"],
                "symmetric_rms_mm": accuracy["symmetric_rms_mm"],
                "strict_tolerance_mm": accuracy["strict_tolerance_mm"],
                "tolerance_class": tolerance_class,
                "input_point_count": input_point_count,
                "cad_input_point_count": cad_input_point_count,
                "cad_input_subsampled": cad_input_subsampled,
                "cad_input_point_budget": cad_input_point_budget,
            }
        else:
            return {
                "filename": fname,
                "reference_filename": reference_filename,
                "model_name": model_entry.get("name", fname),
                "category": model_entry.get("category", "unknown"),
                "status": res.get("status", "PARTIAL"),
                "solid_count": res.get("solid_count", 0),
                "volume_mm3": res.get("volume_mm3"),
                "reconstruction_strategy": res.get("reconstruction_strategy"),
                "elapsed_seconds": round(elapsed, 2),
                # No mesh means no accuracy measurement. Keep it distinct from
                # a measured 0% score so aggregate output metrics stay honest.
                "strict_compliance_pct": None,
                "accuracy_status": (
                    "NOT_EVALUATED_NO_GROUND_TRUTH"
                    if gt_mesh is None
                    else "NOT_EVALUATED_NO_RECONSTRUCTED_MESH"
                ),
                "input_point_count": input_point_count,
                "cad_input_point_count": cad_input_point_count,
                "cad_input_subsampled": cad_input_subsampled,
                "cad_input_point_budget": cad_input_point_budget,
            }


def summarize_cad_results(cad_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Report output and solid scores overall and by registered model category."""
    if not cad_results:
        return {
            "evaluated_models": 0,
            "compliance_evaluated_models": 0,
            "models_with_valid_solids": 0,
            "solid_compliance_evaluated_models": 0,
            "valid_solids_produced": 0,
            "solid_success_rate_pct": None,
            "mean_cad_output_compliance_pct": None,
            "median_cad_output_compliance_pct": None,
            "mean_cad_solid_compliance_pct": None,
            "median_cad_solid_compliance_pct": None,
            "category_breakdown": {},
        }

    def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
        def compliance(row: dict[str, Any]) -> float | None:
            value = row.get("strict_compliance_pct")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            value = float(value)
            return value if math.isfinite(value) and 0.0 <= value <= 100.0 else None

        solid_results = [
            row for row in rows if type(row.get("solid_count")) is int and row["solid_count"] > 0
        ]
        all_compliance = [value for row in rows if (value := compliance(row)) is not None]
        solid_compliance = [value for row in solid_results if (value := compliance(row)) is not None]
        return {
            "evaluated_models": len(rows),
            "compliance_evaluated_models": len(all_compliance),
            "models_with_valid_solids": len(solid_results),
            "solid_compliance_evaluated_models": len(solid_compliance),
            "valid_solids_produced": sum(row["solid_count"] for row in solid_results),
            "solid_success_rate_pct": round(len(solid_results) / len(rows) * 100.0, 1),
            "mean_cad_output_compliance_pct": round(float(np.mean(all_compliance)), 2)
            if all_compliance
            else None,
            "median_cad_output_compliance_pct": round(float(np.median(all_compliance)), 2)
            if all_compliance
            else None,
            "mean_cad_solid_compliance_pct": round(float(np.mean(solid_compliance)), 2)
            if solid_compliance
            else None,
            "median_cad_solid_compliance_pct": round(float(np.median(solid_compliance)), 2)
            if solid_compliance
            else None,
        }

    summary = summarize(cad_results)
    categories = sorted({str(row.get("category", "unknown")) for row in cad_results})
    summary["category_breakdown"] = {
        category: summarize(
            [row for row in cad_results if str(row.get("category", "unknown")) == category]
        )
        for category in categories
    }
    return summary


def select_cad_representatives(
    models: list[dict[str, Any]], sample_budget: int
) -> list[dict[str, Any]]:
    """Select a deterministic, category-balanced subset within the requested cap."""
    if sample_budget <= 0 or not models:
        return []

    categories: dict[str, list[dict[str, Any]]] = {}
    for model in models:
        category = str(model.get("category", "unknown"))
        categories.setdefault(category, []).append(model)

    selected: list[dict[str, Any]] = []
    offsets = {category: 0 for category in categories}
    category_names = sorted(categories)
    while len(selected) < sample_budget:
        added_in_round = False
        for category in category_names:
            offset = offsets[category]
            group = categories[category]
            if offset >= len(group):
                continue
            selected.append(group[offset])
            offsets[category] += 1
            added_in_round = True
            if len(selected) == sample_budget:
                break
        if not added_in_round:
            break
    return selected


def format_compliance(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "n/a"
    percentage = float(value)
    if not math.isfinite(percentage):
        return "n/a"
    return f"{percentage:.1f}%"


def run_strict_benchmark_suite(
    tolerance_class: str = "f",
    max_workers: int = 8,
    run_cad_reconstruction: bool = True,
    cad_reconstruction_sample: int = 15,
    organic_cad_sample: int = 5,
    organic_cad_point_budget: int = DEFAULT_ORGANIC_CAD_POINT_BUDGET,
) -> dict[str, Any]:
    t_start = time.time()
    logger.info("Loading benchmark registry from %s", REGISTRY_PATH)
    if not REGISTRY_PATH.is_file():
        raise FileNotFoundError(f"Registry not found: {REGISTRY_PATH}")

    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    models = registry.get("models", [])
    logger.info("Loaded %d models. Starting parallel evaluation (tolerance_class=%s)...", len(models), tolerance_class)

    organic_scan_benchmark = None
    organic_manifest_relative = registry.get("organic_scan_manifest")
    if organic_manifest_relative:
        organic_manifest_path = (BENCHMARK_DIR / organic_manifest_relative).resolve()
        benchmark_root = BENCHMARK_DIR.resolve()
        if not organic_manifest_path.is_relative_to(benchmark_root):
            raise ValueError("Organic scan manifest must stay within the benchmark directory")
        organic_manifest = json.loads(organic_manifest_path.read_text(encoding="utf-8"))
        organic_cases: list[dict[str, Any]] = []
        for asset in organic_manifest.get("assets", []):
            for scan in asset.get("scans", []):
                organic_cases.append(
                    {
                        "case_id": f"synthetic/{asset['name']}/{scan['tier']}",
                        "scan_path": scan["scan_path"],
                        "sha256": scan["scan_sha256"],
                        "point_count": scan["point_count"],
                        "capture_method": "synthetic partial-view scan",
                        "reference_model_available": True,
                        "reference_model_path": asset["reference_ply_mm"],
                        "reference_model_sha256": asset["reference_ply_sha256"],
                        "max_evaluated_points": DEFAULT_ORGANIC_SCAN_POINT_BUDGET,
                    }
                )
        real_capture_manifest = organic_manifest.get("real_point_cloud_captures", {})
        for scan in real_capture_manifest.get("point_clouds", []):
            organic_cases.append(
                {
                    "case_id": scan["path"],
                    "scan_path": scan["path"],
                    "sha256": scan["sha256"],
                    "point_count": scan["points"],
                    "capture_method": scan.get("capture_method"),
                    "reference_model_available": False,
                    "max_evaluated_points": DEFAULT_ORGANIC_SCAN_POINT_BUDGET,
                }
            )

        organic_results: list[dict[str, Any]] = []
        organic_errors: list[dict[str, Any]] = []
        organic_cad_cases: list[dict[str, Any]] = []
        for case in organic_cases:
            result = evaluate_registered_scan_case(case, tolerance_class)
            if "error" in result:
                organic_errors.append(
                    {"case_id": case["case_id"], "error": result["error"]}
                )
            else:
                organic_results.append(result)
                cad_case: dict[str, Any] = {
                    "filename": f"organic/{case['scan_path']}",
                    "reference_model_available": case.get("reference_model_available") is True,
                    "name": case["case_id"],
                    "category": (
                        case["case_id"].split("/")[1]
                        if case.get("reference_model_available") is True
                        else "real_scans_input_only"
                    ),
                    "capture_method": case.get("capture_method"),
                    "cad_input_point_budget": organic_cad_point_budget,
                }
                if case.get("reference_model_available") is True:
                    cad_case["reference_filename"] = (
                        f"organic/{case['reference_model_path']}"
                    )
                organic_cad_cases.append(cad_case)
        organic_cad_results: list[dict[str, Any]] = []
        organic_cad_errors: list[dict[str, Any]] = []
        selected_organic_cad_cases = (
            select_cad_representatives(organic_cad_cases, organic_cad_sample)
            if run_cad_reconstruction
            else []
        )
        for case in selected_organic_cad_cases:
            try:
                result = evaluate_cad_reconstruction_pipeline(case, tolerance_class)
                if "error" in result:
                    organic_cad_errors.append(
                        {"case_id": case["name"], "error": str(result["error"])}
                    )
                else:
                    result["case_id"] = case["name"]
                    organic_cad_results.append(result)
            except Exception as exc:
                organic_cad_errors.append(
                    {"case_id": case["name"], "error": str(exc)}
                )
        organic_scan_benchmark = {
            "manifest_path": organic_manifest_relative,
            "requested_cases": len(organic_cases),
            "completed_cases": len(organic_results),
            "paired_accuracy_cases": sum(
                result.get("reference_model_available") is True
                for result in organic_results
            ),
            "real_input_only_cases": sum(
                result.get("status") == "INPUT_ONLY_SUCCESS"
                for result in organic_results
            ),
            "errors": organic_errors,
            "results": organic_results,
            "cad_requested_cases": len(selected_organic_cad_cases),
            "cad_completed_cases": len(organic_cad_results),
            "cad_errors": organic_cad_errors,
            "cad_results": organic_cad_results,
            "cad_summary": summarize_cad_results(organic_cad_results),
            "cad_real_input_only_cases": sum(
                result.get("accuracy_status") == "NOT_EVALUATED_NO_GROUND_TRUTH"
                for result in organic_cad_results
            ),
        }
        logger.info(
            "Organic scans: %d/%d completed (%d paired, %d real input-only, %d errors)",
            len(organic_results),
            len(organic_cases),
            organic_scan_benchmark["paired_accuracy_cases"],
            organic_scan_benchmark["real_input_only_cases"],
            len(organic_errors),
        )

    # Run every tier declared by each model. This keeps new registry tiers
    # (including precision and organic scan cases) from silently going untested.
    tier_order = {
        "precision_industrial": 0,
        "consumer_handheld": 1,
        "severe_handheld_defects": 2,
    }
    cleaning_cases = [
        (model, tier["tier"])
        for model in models
        for tier in model.get("defect_tiers", [])
        if tier.get("tier")
    ]
    tier_names = sorted(
        {tier_name for _, tier_name in cleaning_cases},
        key=lambda name: (tier_order.get(name, len(tier_order)), name),
    )
    cleaning_results_by_tier: dict[str, list[dict[str, Any]]] = {
        name: [] for name in tier_names
    }
    cleaning_errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                evaluate_single_model_cleaning, model, tier_name, tolerance_class
            ): (model, tier_name)
            for model, tier_name in cleaning_cases
        }
        for future in concurrent.futures.as_completed(futures):
            model, tier_name = futures[future]
            try:
                result = future.result()
            except Exception as exc:
                result = {"error": str(exc), "filename": model.get("filename")}
            if "error" in result:
                cleaning_errors.append(
                    {
                        "filename": model.get("filename"),
                        "model_name": model.get("name", model.get("filename")),
                        "tier": tier_name,
                        "error": result["error"],
                    }
                )
            else:
                cleaning_results_by_tier[tier_name].append(result)

    # 3. CAD Reconstruction on representative subset across categories
    cad_results = []
    cad_reconstruction_errors = []
    requested_cad_models = 0
    if run_cad_reconstruction:
        selected_for_cad = select_cad_representatives(models, cad_reconstruction_sample)
        requested_cad_models = len(selected_for_cad)

        logger.info("Running End-to-End CAD Reconstruction on %d representative models...", len(selected_for_cad))
        for m in selected_for_cad:
            try:
                res = evaluate_cad_reconstruction_pipeline(m, tolerance_class)
                if "error" not in res:
                    cad_results.append(res)
                    compliance_label = format_compliance(
                        res.get("strict_compliance_pct")
                    )
                    logger.info(
                        "CAD Reconstructed: %s -> Compliance: %s (Solid: %s)",
                        res["filename"],
                        compliance_label,
                        res.get("solid_count", 0),
                    )
                else:
                    logger.warning("CAD reconstruction note for %s: %s", m.get("filename"), res.get("error"))
                    cad_reconstruction_errors.append(
                        {
                            "filename": m.get("filename"),
                            "model_name": m.get("name", m.get("filename")),
                            "error": str(res["error"]),
                        }
                    )
            except Exception as e:
                logger.warning("CAD reconstruction exception on %s: %s", m.get("filename"), e)
                cad_reconstruction_errors.append(
                    {
                        "filename": m.get("filename"),
                        "model_name": m.get("name", m.get("filename")),
                        "error": str(e),
                    }
                )

    # Calculate statistics
    def calc_stats(res_list: list[dict[str, Any]]) -> dict[str, Any]:
        if not res_list:
            return {}
        raw_comp = [r["raw_strict_compliance_pct"] for r in res_list]
        clean_comp = [r["cleaned_strict_compliance_pct"] for r in res_list]
        rms_red = [r["improvements"]["rms_reduction_pct"] for r in res_list]
        excess_comp = [r["cleaned_bidirectional"]["excess_material"]["compliance_pct"] for r in res_list]
        missing_cov = [r["cleaned_bidirectional"]["missing_material"]["coverage_pct"] for r in res_list]

        return {
            "model_count": len(res_list),
            "mean_raw_compliance_pct": round(float(np.mean(raw_comp)), 2),
            "mean_cleaned_compliance_pct": round(float(np.mean(clean_comp)), 2),
            "median_cleaned_compliance_pct": round(float(np.median(clean_comp)), 2),
            "mean_rms_reduction_pct": round(float(np.mean(rms_red)), 2),
            "mean_excess_compliance_pct": round(float(np.mean(excess_comp)), 2),
            "mean_missing_coverage_pct": round(float(np.mean(missing_cov)), 2),
        }

    overall_by_tier = {
        tier_name: calc_stats(results)
        for tier_name, results in cleaning_results_by_tier.items()
    }
    overall_consumer = overall_by_tier.get("consumer_handheld", {})
    overall_severe = overall_by_tier.get("severe_handheld_defects", {})
    overall_precision = overall_by_tier.get("precision_industrial", {})

    category_breakdown_by_tier = {}
    for tier_name, results in cleaning_results_by_tier.items():
        category_breakdown_by_tier[tier_name] = {
            category: calc_stats(
                [result for result in results if result["category"] == category]
            )
            for category in sorted({result["category"] for result in results})
        }
    cat_breakdown = category_breakdown_by_tier.get("consumer_handheld", {})

    cad_stats = summarize_cad_results(cad_results)

    total_time = round(time.time() - t_start, 2)
    summary_report = {
        "timestamp_epoch": time.time(),
        "total_elapsed_seconds": total_time,
        "standard_applied": f"ISO 2768-{tolerance_class} (Strict Fine / Precision)",
        "tolerance_class": tolerance_class,
        "total_models_evaluated": len(
            cleaning_results_by_tier.get("consumer_handheld", [])
        ),
        "total_cleaning_cases": sum(
            len(results) for results in cleaning_results_by_tier.values()
        ),
        "requested_cleaning_cases": len(cleaning_cases),
        "cleaning_case_errors": cleaning_errors,
        "local_only_unverified_assets": [
            {
                "filename": model["filename"],
                "sha256": model.get("sha256"),
                "provenance_status": model.get("provenance_status"),
                "license_status": model.get("license_status"),
            }
            for model in models
            if model.get("local_only") is True
        ],
        "overall_by_tier": overall_by_tier,
        "category_breakdown_by_tier": category_breakdown_by_tier,
        "overall_precision_industrial": overall_precision,
        "overall_consumer_handheld": overall_consumer,
        "overall_severe_defects": overall_severe,
        "category_breakdown_consumer": cat_breakdown,
        "requested_cad_models": requested_cad_models,
        "cad_reconstruction_errors": cad_reconstruction_errors,
        "cad_reconstruction_end_to_end": cad_stats,
        "organic_scan_benchmark": organic_scan_benchmark,
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(summary_report, indent=2), encoding="utf-8")
    logger.info("Report successfully written to %s in %.2fs", REPORT_PATH, total_time)

    # Print summary
    print("\n" + "=" * 90)
    print(f"  STRIKTNÍ METROLOGICKÝ BENCHMARK (ISO 2768-{tolerance_class.upper()} FINE / PRECISION)")
    print("=" * 90)
    print(
        f"Vyhodnoceno modelů: {overall_consumer.get('model_count', 0)} | "
        f"Čas běhu: {total_time}s"
    )
    print("-" * 90)
    print(
        f"Cleaning: {summary_report['total_cleaning_cases']}/"
        f"{summary_report['requested_cleaning_cases']} případů; "
        f"chyby: {len(cleaning_errors)}"
    )
    if organic_scan_benchmark is not None:
        print(
            "Organické vstupy: "
            f"{organic_scan_benchmark['completed_cases']}/"
            f"{organic_scan_benchmark['requested_cases']} | "
            f"párované: {organic_scan_benchmark['paired_accuracy_cases']} | "
            f"reálné bez GT: {organic_scan_benchmark['real_input_only_cases']} | "
            f"chyby: {len(organic_scan_benchmark['errors'])} | "
            f"CAD: {organic_scan_benchmark['cad_completed_cases']}/"
            f"{organic_scan_benchmark['cad_requested_cases']} | "
            f"CAD reálné bez GT: {organic_scan_benchmark['cad_real_input_only_cases']}"
        )
    for index, (tier_name, stats) in enumerate(overall_by_tier.items(), start=1):
        print(f"{index}. Tier {tier_name} ({stats.get('model_count', 0)} modelů):")
        print(f"   * Surový sken shoda:    {stats.get('mean_raw_compliance_pct')}%")
        print(
            f"   * Vyčištěný sken shoda: {stats.get('mean_cleaned_compliance_pct')}% "
            f"(medián: {stats.get('median_cleaned_compliance_pct')}%)"
        )
        print(f"   * Snížení RMS šumu:     {stats.get('mean_rms_reduction_pct')}%")
        print(f"   * Přebytek v toleranci: {stats.get('mean_excess_compliance_pct')}%")
        print(f"   * Pokrytí v toleranci:  {stats.get('mean_missing_coverage_pct')}%")
        print("-" * 90)
    print("-" * 90)
    print(f"3. Plná End-to-End CAD rekonstrukce (Sken -> STEP B-Rep Solid):")
    if cad_stats:
        def percent_label(value: Any) -> str:
            return "n/a" if value is None else f"{value}%"

        print(f"   * Testováno reprezentativních modelů: {cad_stats.get('evaluated_models')}")
        print(
            f"   * Modely s platným B-Rep tělesem: {cad_stats.get('models_with_valid_solids')} "
            f"({cad_stats.get('solid_success_rate_pct')}%); solids celkem: "
            f"{cad_stats.get('valid_solids_produced')}"
        )
        print(
            f"   * Shoda všech CAD výstupů: "
            f"{percent_label(cad_stats.get('mean_cad_output_compliance_pct'))} "
            f"(n={cad_stats.get('compliance_evaluated_models')})"
        )
        print(
            f"   * Shoda CAD solidů: "
            f"{percent_label(cad_stats.get('mean_cad_solid_compliance_pct'))} "
            f"(n={cad_stats.get('solid_compliance_evaluated_models')})"
        )
    print("-" * 90)
    print("4. Geometrické kategorie podle tieru:")
    for tier_name, categories in category_breakdown_by_tier.items():
        print(f"   {tier_name}:")
        for category, stats in categories.items():
            print(
                f"   - {category:<32}: {stats.get('model_count')} modelů | "
                f"vyčištěno {stats.get('mean_cleaned_compliance_pct')}%"
            )
    print("=" * 90 + "\n")

    return summary_report


def main(argv: list[str] | None = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description="Strict Metrology Benchmark Runner")
    parser.add_argument("--tolerance-class", default="f", choices=["f", "m", "c"], help="ISO 2768 tolerance class (default: f)")
    parser.add_argument("--max-workers", type=int, default=8, help="Parallel worker threads")
    parser.add_argument("--cad-samples", type=int, default=6, help="Number of models to evaluate with CAD reconstruction")
    parser.add_argument(
        "--organic-cad-samples",
        type=int,
        default=5,
        help="Number of paired organic scans to reconstruct through the CAD pipeline (0 disables)",
    )
    parser.add_argument(
        "--organic-cad-point-budget",
        type=int,
        default=DEFAULT_ORGANIC_CAD_POINT_BUDGET,
        help="Maximum deterministic point sample per organic CAD reconstruction",
    )
    parser.add_argument("--skip-cad", action="store_true", help="Skip CAD STEP reconstruction")
    args = parser.parse_args(argv)

    report = run_strict_benchmark_suite(
        tolerance_class=args.tolerance_class,
        max_workers=args.max_workers,
        run_cad_reconstruction=not args.skip_cad,
        cad_reconstruction_sample=args.cad_samples,
        organic_cad_sample=args.organic_cad_samples,
        organic_cad_point_budget=args.organic_cad_point_budget,
    )
    requested = report.get("requested_cleaning_cases")
    completed = report.get("total_cleaning_cases")
    errors = report.get("cleaning_case_errors")
    if (
        type(requested) is not int
        or requested <= 0
        or type(completed) is not int
        or completed != requested
        or not isinstance(errors, list)
        or errors
    ):
        logging.error(
            "Benchmark incomplete: %s/%s cleaning cases; %d case errors.",
            completed,
            requested,
            len(errors) if isinstance(errors, list) else -1,
        )
        raise SystemExit(1)
    organic = report.get("organic_scan_benchmark")
    if organic is not None:
        organic_requested = organic.get("requested_cases")
        organic_completed = organic.get("completed_cases")
        organic_errors = organic.get("errors")
        if (
            type(organic_requested) is not int
            or organic_requested <= 0
            or type(organic_completed) is not int
            or organic_completed != organic_requested
            or not isinstance(organic_errors, list)
            or organic_errors
        ):
            logging.error(
                "Organic benchmark incomplete: %s/%s cases; %d case errors.",
                organic_completed,
                organic_requested,
                len(organic_errors) if isinstance(organic_errors, list) else -1,
            )
            raise SystemExit(1)
        organic_cad_requested = organic.get("cad_requested_cases")
        organic_cad_completed = organic.get("cad_completed_cases")
        organic_cad_errors = organic.get("cad_errors")
        if not args.skip_cad and (
            type(organic_cad_requested) is not int
            or type(organic_cad_completed) is not int
            or organic_cad_completed != organic_cad_requested
            or not isinstance(organic_cad_errors, list)
            or organic_cad_errors
        ):
            logging.error(
                "Organic CAD benchmark incomplete: %s/%s cases; %d case errors.",
                organic_cad_completed,
                organic_cad_requested,
                len(organic_cad_errors) if isinstance(organic_cad_errors, list) else -1,
            )
            raise SystemExit(1)
    if not args.skip_cad:
        cad_requested = report.get("requested_cad_models")
        cad_stats = report.get("cad_reconstruction_end_to_end")
        cad_completed = cad_stats.get("evaluated_models") if isinstance(cad_stats, dict) else None
        cad_errors = report.get("cad_reconstruction_errors")
        if (
            type(cad_requested) is not int
            or cad_requested <= 0
            or type(cad_completed) is not int
            or cad_completed != cad_requested
            or not isinstance(cad_errors, list)
            or cad_errors
        ):
            logging.error(
                "Benchmark incomplete: %s/%s CAD models; %d model errors.",
                cad_completed,
                cad_requested,
                len(cad_errors) if isinstance(cad_errors, list) else -1,
            )
            raise SystemExit(1)
    return report


if __name__ == "__main__":
    main()
