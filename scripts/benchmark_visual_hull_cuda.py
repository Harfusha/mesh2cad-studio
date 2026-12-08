"""Compare OpenCV visual-hull projection with a matched Torch CUDA prototype."""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scan2cad_recovery.adaptive.photogrammetry import CameraParameters, PhotogrammetryEngine


def inputs(
    max_grid_voxels: int,
    distortion: bool,
) -> tuple[
    list[np.ndarray],
    list[CameraParameters],
    tuple[tuple[float, float, float], tuple[float, float, float]],
    float,
    int,
]:
    resolution = 2.0
    bounds = ((-100.0, -100.0, -100.0), (100.0, 100.0, 100.0))
    masks = []
    cameras = []
    y, x = np.ogrid[:1024, :1024]
    for offset in (-120.0, -40.0, 40.0, 120.0):
        masks.append(((x - 512) ** 2 + (y - 512) ** 2 <= 220**2).astype(np.uint8) * 255)
        angle = offset / 1000.0
        c, s = np.cos(angle), np.sin(angle)
        cameras.append(
            CameraParameters(
                k_matrix=np.array([[800.0, 0.0, 512.0], [0.0, 800.0, 512.0], [0.0, 0.0, 1.0]]),
                dist_coeffs=(
                    np.array([0.05, -0.01, 0.001, -0.002, 0.005])
                    if distortion
                    else np.zeros(5)
                ),
                r_mat=np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]]),
                t_vec=np.array([[offset], [0.0], [800.0]]),
                image_size=(1024, 1024),
            )
        )
    return masks, cameras, bounds, resolution, max_grid_voxels


def grid_for(
    bounds: tuple[tuple[float, float, float], tuple[float, float, float]],
    resolution: float,
    max_grid_voxels: int,
) -> np.ndarray:
    minimum = np.asarray(bounds[0], dtype=np.float64)
    maximum = np.asarray(bounds[1], dtype=np.float64)
    extent = np.maximum(maximum - minimum, resolution)
    estimate = np.maximum(1.0, extent / resolution).prod()
    step = resolution * max(1.0, (estimate / max(1, max_grid_voxels)) ** (1.0 / 3.0))
    axes = [np.arange(minimum[i], maximum[i] + step * 0.5, step, dtype=np.float32) for i in range(3)]
    return np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)


def measure(function: Callable[[], np.ndarray], runs: int) -> dict[str, float]:
    function()
    samples = []
    for _ in range(runs):
        torch.cuda.synchronize()
        started = time.perf_counter()
        function()
        torch.cuda.synchronize()
        samples.append(time.perf_counter() - started)
    return {
        "runs": runs,
        "median_seconds": statistics.median(samples),
        "p95_seconds": float(np.percentile(samples, 95)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--voxel-limits", nargs="+", type=int, default=[1_000, 10_000, 50_000, 100_000, 400_000])
    parser.add_argument("--distortion", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/superpowers/evidence/visual-hull-cuda-production-2026-11-29.json",
    )
    args = parser.parse_args()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for this candidate comparison")
    results = []
    engine = PhotogrammetryEngine()
    torch.cuda.reset_peak_memory_stats()
    for cap in args.voxel_limits:
        masks, cameras, bounds, resolution, _ = inputs(cap, args.distortion)
        def cpu() -> np.ndarray:
            with patch("scan2cad_recovery.gpu_runtime.cuda_is_usable", return_value=False):
                return engine.compute_visual_hull(masks, cameras, bounds, resolution, cap)

        def gpu() -> np.ndarray:
            return engine.compute_visual_hull(masks, cameras, bounds, resolution, cap)
        cpu_result = cpu()
        gpu_result = gpu()
        exact = np.array_equal(cpu_result, gpu_result)
        if not exact:
            raise AssertionError(
                f"Visual-hull parity failed at cap={cap}: cpu={cpu_result.shape}, cuda={gpu_result.shape}"
            )
        cpu_time = measure(cpu, args.runs)
        cuda_time = measure(gpu, args.runs)
        results.append(
            {
                "max_grid_voxels": cap,
                "grid_point_count": len(grid_for(bounds, resolution, cap)),
                "mask_count": len(masks),
                "image_shape": list(masks[0].shape),
                "cpu_opencv": cpu_time,
                "cuda_torch": cuda_time,
                "speedup": cpu_time["median_seconds"] / cuda_time["median_seconds"],
                "result_count": len(cpu_result),
                "exact_parity": exact,
            }
        )
    record = {
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": sys.version.split()[0],
            "torch": str(torch.__version__),
            "cuda": torch.version.cuda,
            "device": torch.cuda.get_device_name(0),
        },
        "workload": {
            "bounds_mm": [[-100, -100, -100], [100, 100, 100]],
            "resolution_mm": 2.0,
            "camera_count": 4,
            "distortion": "calibrated 5 coefficients" if args.distortion else "zero, 5 coefficients",
            "runs_after_warmup": args.runs,
        },
        "results": results,
        "cuda_peak_allocated_mb": torch.cuda.max_memory_allocated() / (1024 * 1024),
        "scope_note": "Production dispatch is measured against its forced OpenCV fallback; unsupported intrinsics, distortions, pixel boundaries and small grids retain CPU behavior.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
