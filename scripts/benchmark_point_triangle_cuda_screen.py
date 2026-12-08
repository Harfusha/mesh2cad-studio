"""Screen CUDA transfer and compute cost against the paired Rust point-triangle kernel."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.gpu_metrology import _point_triangle_distances_torch

ROOT = Path(__file__).resolve().parents[1]
GPU_PAIR_BATCH = 65_536


def _cuda(points: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    output = np.empty(len(points), dtype=np.float64)
    for start in range(0, len(points), GPU_PAIR_BATCH):
        stop = min(start + GPU_PAIR_BATCH, len(points))
        gpu_points = torch.as_tensor(points[start:stop], dtype=torch.float64, device="cuda")
        gpu_triangles = torch.as_tensor(
            triangles[start:stop], dtype=torch.float64, device="cuda"
        )
        output[start:stop] = (
            _point_triangle_distances_torch(gpu_points, gpu_triangles).cpu().numpy()
        )
    return output


def _case(pair_count: int, repeats: int) -> dict[str, Any]:
    rng = np.random.default_rng(8801 + pair_count)
    points = rng.normal(size=(pair_count, 3))
    triangles = rng.normal(size=(pair_count, 3, 3))
    triangles[::101, 2] = triangles[::101, 1]
    triangles[::173, 1] = triangles[::173, 0]
    points[::257] = triangles[::257, 0]

    rust = rust_geometry.point_triangle_distances_rust(points, triangles)
    cuda = _cuda(points, triangles)
    if rust is None:
        raise RuntimeError("Rust point-triangle ABI unavailable")
    np.testing.assert_allclose(cuda, rust, rtol=1e-12, atol=1e-12)
    if not np.isfinite(cuda).all():
        raise AssertionError("CUDA returned non-finite distances")

    samples: dict[str, list[float]] = {"rust": [], "cuda": []}
    for repeat in range(repeats):
        order = ("rust", "cuda") if repeat % 2 == 0 else ("cuda", "rust")
        for backend in order:
            started = time.perf_counter()
            result = (
                rust_geometry.point_triangle_distances_rust(points, triangles)
                if backend == "rust"
                else _cuda(points, triangles)
            )
            if result is None:
                raise RuntimeError("Rust point-triangle ABI became unavailable")
            samples[backend].append(time.perf_counter() - started)
            np.testing.assert_allclose(result, rust, rtol=1e-12, atol=1e-12)

    rust_median = statistics.median(samples["rust"])
    cuda_median = statistics.median(samples["cuda"])
    return {
        "pair_count": pair_count,
        "input_sha256": hashlib.sha256(
            points.tobytes() + triangles.tobytes()
        ).hexdigest(),
        "exact_within_1e-12": True,
        "rust_seconds": samples["rust"],
        "cuda_seconds": samples["cuda"],
        "rust_median_seconds": rust_median,
        "cuda_median_seconds": cuda_median,
        "cuda_speedup_vs_rust": rust_median / cuda_median,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", type=int, nargs="+", default=[4096, 16_384, 65_536, 250_000, 1_000_000])
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/superpowers/evidence/point-triangle-cuda-screen-2026-11-30.json",
    )
    args = parser.parse_args()
    if args.repeats < 5 or any(count < 1 for count in args.pairs):
        parser.error("repeats >= 5 and pair counts >= 1 required")
    if not torch.cuda.is_available():
        parser.error("CUDA device unavailable")
    torch.cuda.synchronize()
    cases = [_case(count, args.repeats) for count in args.pairs]
    report = {
        "schema_version": 1,
        "benchmark": "paired point-triangle distances: Rust ABI versus existing CUDA tensor kernel",
        "revision": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "gpu": torch.cuda.get_device_name(0),
        "torch": torch.__version__,
        "batch_size": GPU_PAIR_BATCH,
        "repeats": args.repeats,
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(report, indent=2) + "\n"
    args.output.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
