"""Parity and timing screen for stereo LR validation backends."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeAlias

import numpy as np

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive import photogrammetry
from scan2cad_recovery.gpu_scheduler import GPUScheduler

LRResult: TypeAlias = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
Backend: TypeAlias = Callable[[], LRResult]


def numpy_reference(left: np.ndarray, right: np.ndarray) -> LRResult:
    height, width = left.shape
    yy = np.broadcast_to(np.arange(height)[:, None], (height, width)).copy()
    xr = np.round(np.arange(width)[None, :] - left).astype(np.int32)
    in_bounds = (xr >= 0) & (xr < width)
    xr_clamped = np.clip(xr, 0, width - 1)
    matched = right[yy, xr_clamped]
    error = np.abs(left - matched)
    valid = (
        np.isfinite(left)
        & (left > 0.5)
        & (left < 64.0)
        & in_bounds
        & (matched > 0.0)
        & (error <= 2.0)
    )
    return valid, error, yy, xr_clamped


def run(output: Path | None) -> dict[str, object]:
    library = (
        rust_geometry._ROOT
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if not library.is_file():
        raise SystemExit(
            "Build the Rust library first: cargo build --release --manifest-path "
            "crates/scan2cad-geometry-core/Cargo.toml"
        )
    rust_geometry._RUST_LIB = None
    rng = np.random.default_rng(77193)
    results: list[dict[str, object]] = []
    cuda_device: str | None = None
    with GPUScheduler().lease_vram(512, client="stereo-lr-benchmark") as backend:
        if backend == "cuda":
            import torch

            cuda_device = torch.cuda.get_device_name(0)
        for height, width in ((480, 640), (720, 1280), (1080, 1920)):
            left = rng.uniform(0.0, 63.0, (height, width)).astype(np.float32)
            right = rng.uniform(-1.0, 63.0, (height, width)).astype(np.float32)

            def rust(values_left: np.ndarray, values_right: np.ndarray) -> LRResult:
                result = rust_geometry.stereo_lr_consistency_rust(
                    values_left,
                    values_right,
                    num_disparities=64,
                    lr_tolerance=2.0,
                    min_disp=0.5,
                )
                if result is None:
                    raise RuntimeError("Rust stereo LR kernel unavailable")
                return result

            implementations: dict[str, Backend] = {
                "numpy": lambda: numpy_reference(left, right),
                "rust": lambda: rust(left, right),
            }
            if backend == "cuda":

                def cuda() -> LRResult:
                    result = photogrammetry._stereo_lr_consistency_cuda(
                        left,
                        right,
                        num_disparities=64,
                        lr_tolerance=2.0,
                        min_disp=0.5,
                    )
                    if result is None:
                        raise RuntimeError(
                            "CUDA stereo LR kernel unavailable under CUDA lease"
                        )
                    return result

                implementations["cuda"] = cuda

            expected = implementations["numpy"]()
            for name, fn in implementations.items():
                actual = fn()
                for got, want in zip(actual, expected, strict=True):
                    np.testing.assert_array_equal(
                        got, want, err_msg=f"{name} parity failure"
                    )

            for fn in implementations.values():
                fn()
            timings: dict[str, list[float]] = {
                name: [] for name in implementations
            }
            for _ in range(21):
                for name, fn in implementations.items():
                    started = time.perf_counter()
                    fn()
                    timings[name].append(time.perf_counter() - started)
            medians = {
                name: statistics.median(values) for name, values in timings.items()
            }
            item = {
                "shape": [height, width],
                "repetitions": 21,
                "parity": "exact",
                "median_seconds": medians,
                "rust_speedup_vs_numpy": medians["numpy"] / medians["rust"],
            }
            if "cuda" in medians:
                item["cuda_speedup_vs_rust"] = medians["rust"] / medians["cuda"]
            results.append(item)

    evidence = {
        "schema_version": 1,
        "date": "2026-11-30",
        "scenario": "Stereo LR validation: NumPy, Rust FFI, and admitted CUDA with host transfers",
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "cuda_device": cuda_device,
            "cuda_lease_backend": backend,
            "cuda_lease_mb": 512,
        },
        "rust_library_sha256": hashlib.sha256(library.read_bytes()).hexdigest(),
        "results": results,
        "scope_note": "Kernel-only; OpenCV StereoSGBM remains CPU-bound and excluded.",
    }
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    print(json.dumps(run(parser.parse_args().output), indent=2))
