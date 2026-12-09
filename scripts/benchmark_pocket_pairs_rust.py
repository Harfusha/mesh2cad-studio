"""Paired parity and end-to-end benchmark for Rust pocket-pair detection."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import platform
import statistics
import subprocess
import time
from typing import Any, Callable, cast

import numpy as np
import torch

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.reconstruction import geometric_evidence


SOURCE = "scan2cad_recovery/reconstruction/geometric_evidence.py"


def _head_implementation() -> Callable[
    [list[dict[str, Any]], np.ndarray | None], list[dict[str, Any]]
]:
    source = subprocess.check_output(
        ["git", "show", f"HEAD:{SOURCE}"], text=True, encoding="utf-8"
    )
    module = ast.parse(source)
    function = next(
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_detect_pockets_evidence"
    )
    namespace: dict[str, Any] = {"np": np, "Any": Any}
    exec(compile(ast.Module(body=[function], type_ignores=[]), SOURCE, "exec"), namespace)
    return cast(
        Callable[[list[dict[str, Any]], np.ndarray | None], list[dict[str, Any]]],
        namespace[function.name],
    )


def _fixture(
    count: int, kind: str, with_normals: bool
) -> tuple[list[dict[str, Any]], np.ndarray | None]:
    features: list[dict[str, Any]] = []
    for index in range(count):
        distance = float(index) if kind == "early_match" else 0.0
        features.append(
            {
                "feature_id": f"plane_{index}",
                "normal": [0.0, 0.0, 1.0],
                "support_face_indices": [index] if with_normals else [0],
                "distance_mm": distance,
            }
        )
    normals = np.tile([0.0, 0.0, 1.0], (count, 1)) if with_normals else None
    return features, normals


def _cuda_pair_candidates(
    normals: np.ndarray,
    distances: np.ndarray,
    has_faces: np.ndarray,
    facet_normals: np.ndarray,
    facet_valid: np.ndarray,
    top_bounds: np.ndarray,
) -> list[tuple[int, int, float]] | None:
    count = len(distances)
    if not torch.cuda.is_available() or count < 2:
        return None
    device = torch.device("cuda")
    feature_normals = torch.as_tensor(normals, dtype=torch.float64, device=device)
    plane_distances = torch.as_tensor(distances, dtype=torch.float64, device=device)
    supporting_faces = torch.as_tensor(has_faces, dtype=torch.bool, device=device)
    facets = torch.as_tensor(facet_normals, dtype=torch.float64, device=device)
    valid_facets = torch.as_tensor(facet_valid, dtype=torch.bool, device=device)
    bounded_tops = torch.as_tensor(top_bounds, dtype=torch.bool, device=device)
    normal_dots = feature_normals @ feature_normals.T
    facet_dots = facets @ facets.T
    depth = plane_distances.unsqueeze(0) - plane_distances.unsqueeze(1)
    facet_direction = torch.sign((facets * feature_normals).sum(dim=1))
    depth = depth * torch.where(valid_facets, facet_direction, 1.0).unsqueeze(1)
    near_boundary = (
        ((normal_dots - 0.98).abs() <= 1e-12).any()
        | ((facet_dots - 0.7).abs() <= 1e-12).any()
        | ((depth - 0.8).abs() <= 1e-12).any()
    )
    if bool(near_boundary.item()):
        return None
    aligned_facets = ~(
        valid_facets[:, None] & bounded_tops[None, :] & valid_facets[None, :]
    ) | (facet_dots >= 0.7)
    accepted = (
        supporting_faces[:, None]
        & supporting_faces[None, :]
        & ~torch.eye(count, dtype=torch.bool, device=device)
        & aligned_facets
        & (normal_dots > 0.98)
        & (depth > 0.8)
    )
    has_pair = accepted.any(dim=1)
    floors = torch.arange(count, device=device)[has_pair]
    tops = accepted.to(torch.int8).argmax(dim=1)[has_pair]
    depths = depth[floors, tops]
    pair_rows = torch.stack((floors, tops), dim=1).cpu().numpy()
    depth_rows = depths.cpu().numpy()
    return [
        (int(pair[0]), int(pair[1]), float(value))
        for pair, value in zip(pair_rows, depth_rows, strict=True)
    ]


def benchmark(library: Path) -> dict[str, Any]:
    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: library
    if not rust_geometry.is_rust_available():
        raise RuntimeError(f"Could not load Rust library: {library}")

    baseline = _head_implementation()
    current_rust = geometric_evidence._detect_pockets_evidence
    current_python: Any = getattr(geometric_evidence, "pocket_pair_candidates_rust")
    results: list[dict[str, Any]] = []
    cuda_results: list[dict[str, Any]] = []
    try:
        for kind, counts, with_normals in (
            ("parallel_no_match", (8, 16, 24, 32, 64, 128, 256, 512, 1024), False),
            ("parallel_no_match", (32, 64, 128, 256, 512, 1024), True),
            ("early_match", (32, 128, 512, 1024), True),
        ):
            for count in counts:
                features, normals = _fixture(count, kind, with_normals)
                expected = baseline(features, normals)
                python_samples: list[float] = []
                rust_samples: list[float] = []
                python_output: list[dict[str, Any]] | None = None
                rust_output: list[dict[str, Any]] | None = None
                for repeat in range(3):
                    variants = (False, True) if repeat % 2 == 0 else (True, False)
                    for use_rust in variants:
                        setattr(
                            geometric_evidence,
                            "pocket_pair_candidates_rust",
                            current_python if use_rust else (lambda *args: None),
                        )
                        start = time.perf_counter()
                        output = current_rust(features, normals)
                        elapsed = time.perf_counter() - start
                        if use_rust:
                            rust_output = output
                            rust_samples.append(elapsed)
                        else:
                            python_output = output
                            python_samples.append(elapsed)
                python_median = statistics.median(python_samples)
                rust_median = statistics.median(rust_samples)
                if expected != python_output or expected != rust_output:
                    raise AssertionError(f"Output mismatch: {kind} count={count}")
                results.append(
                    {
                        "case": kind,
                        "feature_count": count,
                        "facet_normals_available": with_normals,
                        "output_count": len(expected),
                        "exact_output_parity": True,
                        "python_cached_median_seconds": python_median,
                        "rust_dispatch_median_seconds": rust_median,
                        "speedup_vs_cached_python": python_median / rust_median,
                        "python_samples_seconds": python_samples,
                        "rust_samples_seconds": rust_samples,
                    }
                )
                if torch.cuda.is_available() and count >= 32:
                    setattr(
                        geometric_evidence,
                        "pocket_pair_candidates_rust",
                        _cuda_pair_candidates,
                    )
                    warm_output = current_rust(features, normals)
                    torch.cuda.synchronize()
                    cuda_samples = []
                    for _ in range(3):
                        start = time.perf_counter()
                        cuda_output = current_rust(features, normals)
                        elapsed = time.perf_counter() - start
                        cuda_samples.append(elapsed)
                    if expected != warm_output or expected != cuda_output:
                        raise AssertionError(f"CUDA parity mismatch: {kind} count={count}")
                    cuda_median = statistics.median(cuda_samples)
                    cuda_results.append(
                        {
                            "case": kind,
                            "feature_count": count,
                            "facet_normals_available": with_normals,
                            "output_count": len(expected),
                            "exact_output_parity": True,
                            "cuda_median_seconds": cuda_median,
                            "speedup_vs_cached_python": python_median / cuda_median,
                            "speedup_vs_rust": rust_median / cuda_median,
                            "samples_seconds": cuda_samples,
                        }
                    )
    finally:
        setattr(geometric_evidence, "pocket_pair_candidates_rust", current_python)
    return {
        "baseline_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
        ).strip(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "rust_library": str(library.resolve()),
        "cuda_device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "method": "current cached Python fallback versus current Rust ABI path; both include feature packing and output dictionaries",
        "results": results,
        "cuda_method": "warm CUDA device; includes NumPy-to-device copies, float64 pair matrices, result copyback, Python feature packing and output dictionaries",
        "cuda_results": cuda_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("library", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "docs/superpowers/evidence/pocket-pair-rust-benchmark-2026-11-30.json"
        ),
    )
    args = parser.parse_args()
    result = benchmark(args.library)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
