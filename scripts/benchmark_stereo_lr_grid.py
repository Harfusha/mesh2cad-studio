"""Compare stereo LR indexing with the former full-meshgrid implementation."""

from __future__ import annotations

import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scan2cad_recovery.adaptive.photogrammetry as photogrammetry
from scan2cad_recovery.adaptive.photogrammetry import (
    CameraParameters,
    PhotogrammetryEngine,
    PhotogrammetryResult,
)

StereoLRResult = tuple[
    np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray
]


def meshgrid_reference(
    gray1: np.ndarray,
    gray2: np.ndarray,
    *,
    num_disparities: int = 64,
    block_size: int = 7,
    lr_tolerance: float = 2.0,
    min_disp: float = 1.0,
) -> StereoLRResult:
    h, w = gray1.shape[:2]
    n_disp = max(16, (int(num_disparities) // 16) * 16)
    matcher = getattr(cv2, "StereoSGBM_create")(
        minDisparity=0,
        numDisparities=n_disp,
        blockSize=int(block_size),
        P1=8 * int(block_size) ** 2,
        P2=32 * int(block_size) ** 2,
        disp12MaxDiff=1,
        uniquenessRatio=10,
        speckleWindowSize=100,
        speckleRange=32,
    )
    disp_l = matcher.compute(gray1, gray2).astype(np.float32) / 16.0
    disp_r = (
        matcher.compute(
            np.ascontiguousarray(gray2[:, ::-1]),
            np.ascontiguousarray(gray1[:, ::-1]),
        ).astype(np.float32)[:, ::-1]
        / 16.0
    )
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    xr = np.round(xx - disp_l).astype(np.int32)
    in_x = (xr >= 0) & (xr < w)
    xr_clamped = np.clip(xr, 0, w - 1)
    disp_r_matched = disp_r[yy, xr_clamped]
    lr_err = np.abs(disp_l - disp_r_matched)
    valid_lr = (
        np.isfinite(disp_l)
        & (disp_l > min_disp)
        & (disp_l < float(n_disp))
        & in_x
        & (disp_r_matched > 0.0)
        & (lr_err <= lr_tolerance)
    )
    return disp_l, valid_lr, lr_err, yy, xr_clamped


def cuda_lr_reference(
    gray1: np.ndarray,
    gray2: np.ndarray,
    *,
    num_disparities: int = 64,
    block_size: int = 7,
    lr_tolerance: float = 2.0,
    min_disp: float = 1.0,
) -> StereoLRResult:
    import torch

    h, w = gray1.shape
    n_disp = max(16, (int(num_disparities) // 16) * 16)
    matcher = getattr(cv2, "StereoSGBM_create")(
        minDisparity=0,
        numDisparities=n_disp,
        blockSize=int(block_size),
        P1=8 * int(block_size) ** 2,
        P2=32 * int(block_size) ** 2,
        disp12MaxDiff=1,
        uniquenessRatio=10,
        speckleWindowSize=100,
        speckleRange=32,
    )
    disp_l = matcher.compute(gray1, gray2).astype(np.float32) / 16.0
    disp_r = (
        matcher.compute(
            np.ascontiguousarray(gray2[:, ::-1]),
            np.ascontiguousarray(gray1[:, ::-1]),
        ).astype(np.float32)[:, ::-1]
        / 16.0
    )
    device = "cuda"
    left = torch.as_tensor(disp_l, device=device)
    right = torch.as_tensor(disp_r, device=device)
    yy, yi = torch.meshgrid(
        torch.arange(h, device=device), torch.arange(w, device=device), indexing="ij"
    )
    x = torch.arange(w, dtype=torch.float64, device=device)[None, :]
    xr = torch.round(x - left.to(torch.float64)).to(torch.int32)
    in_x = (xr >= 0) & (xr < w)
    xr_clamped = xr.clamp(0, w - 1)
    matched = right[yy, xr_clamped.to(torch.int64)]
    lr_err = torch.abs(left - matched)
    valid = (
        torch.isfinite(left)
        & (left > min_disp)
        & (left < float(n_disp))
        & in_x
        & (matched > 0.0)
        & (lr_err <= lr_tolerance)
    )
    return (
        disp_l,
        valid.cpu().numpy(),
        lr_err.cpu().numpy(),
        yy.cpu().numpy(),
        xr_clamped.cpu().numpy(),
    )


def make_case(
    height: int, width: int
) -> tuple[np.ndarray, np.ndarray, CameraParameters, CameraParameters]:
    rng = np.random.default_rng(77)
    left = rng.integers(0, 256, (height, width, 3), dtype=np.uint8)
    right = np.zeros_like(left)
    right[:, :-32] = left[:, 32:]
    right[:, -32:] = rng.integers(0, 256, (height, 32, 3), dtype=np.uint8)
    intrinsics = np.array(
        [[900.0, 0, width / 2], [0, 900.0, height / 2], [0, 0, 1]],
        dtype=np.float64,
    )
    camera1 = CameraParameters(intrinsics, np.zeros(5))
    camera2 = CameraParameters(
        intrinsics, np.zeros(5), t_vec=np.array([[-100.0], [0.0], [0.0]])
    )
    return left, right, camera1, camera2


def same_result(a: PhotogrammetryResult, b: PhotogrammetryResult) -> bool:
    if (a.status, a.diagnostics) != (b.status, b.diagnostics):
        return False
    for name in ("points_3d", "colors", "confidence", "reprojection_errors"):
        left, right = getattr(a, name), getattr(b, name)
        if left is None or right is None:
            if left is not right:
                return False
        elif not np.array_equal(left, right):
            return False
    return True


def main() -> None:
    candidate_lr = photogrammetry.compute_stereo_disparity_with_lr_check
    engine = PhotogrammetryEngine()
    runs_after_warmup = 6
    report: dict[str, Any] = {
        "method": "alternating full dense stereo runs after exact output comparison",
        "runs_after_warmup": runs_after_warmup,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "cuda_cases": [],
        "cases": [],
    }
    torch_module: Any = None
    try:
        import torch

        torch_module = torch
        report["torch"] = torch.__version__
        report["cuda_device"] = (
            torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
        )
        use_cuda = torch.cuda.is_available()
    except ImportError:
        use_cuda = False
    try:
        for height, width in ((480, 640), (720, 1280), (1080, 1920)):
            left, right, camera1, camera2 = make_case(height, width)
            photogrammetry.compute_stereo_disparity_with_lr_check = meshgrid_reference
            baseline = engine.triangulate_dense_stereo_views(
                left, right, camera1, camera2
            )
            photogrammetry.compute_stereo_disparity_with_lr_check = candidate_lr
            candidate_result = engine.triangulate_dense_stereo_views(
                left, right, camera1, camera2
            )
            if not same_result(baseline, candidate_result):
                raise AssertionError(f"dense stereo parity failed at {height}x{width}")

            if use_cuda:
                torch_module.cuda.reset_peak_memory_stats()
                photogrammetry.compute_stereo_disparity_with_lr_check = (
                    cuda_lr_reference
                )
                cuda_result = engine.triangulate_dense_stereo_views(
                    left, right, camera1, camera2
                )
                if not same_result(baseline, cuda_result):
                    raise AssertionError(f"CUDA parity failed at {height}x{width}")
                cuda_peak_mib = torch_module.cuda.max_memory_allocated() / (1024 * 1024)
            else:
                cuda_peak_mib = None

            samples: dict[str, list[float]] = {"meshgrid": [], "broadcast": []}
            if use_cuda:
                samples["cuda"] = []
            for run in range(runs_after_warmup):
                names = list(samples)
                offset = run % len(names)
                order = names[offset:] + names[:offset]
                for name in order:
                    photogrammetry.compute_stereo_disparity_with_lr_check = (
                        meshgrid_reference
                        if name == "meshgrid"
                        else cuda_lr_reference
                        if name == "cuda"
                        else candidate_lr
                    )
                    started = time.perf_counter()
                    result = engine.triangulate_dense_stereo_views(
                        left, right, camera1, camera2
                    )
                    samples[name].append(time.perf_counter() - started)
                    if not same_result(baseline, result):
                        raise AssertionError(
                            f"{name} parity failed at {height}x{width}"
                        )

            baseline_ms = statistics.median(samples["meshgrid"]) * 1000
            for name in ("broadcast", "cuda"):
                if name not in samples:
                    continue
                timings = samples[name]
                candidate_ms = statistics.median(timings) * 1000
                row = {
                    "image_size": [width, height],
                    "status": baseline.status,
                    "point_count": len(baseline.points_3d),
                    "exact_output_parity": True,
                    "meshgrid_median_ms": baseline_ms,
                    "candidate_median_ms": candidate_ms,
                    "median_speedup": baseline_ms / candidate_ms,
                    "meshgrid_p95_ms": float(
                        np.percentile(samples["meshgrid"], 95) * 1000
                    ),
                    "candidate_p95_ms": float(np.percentile(timings, 95) * 1000),
                }
                if name == "cuda":
                    row["peak_cuda_allocation_mib"] = cuda_peak_mib
                (
                    report["cases"] if name == "broadcast" else report["cuda_cases"]
                ).append({"candidate": name, **row})
    finally:
        photogrammetry.compute_stereo_disparity_with_lr_check = candidate_lr

    destination = ROOT / "docs/superpowers/evidence/stereo-lr-grid-2026-11-29.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
