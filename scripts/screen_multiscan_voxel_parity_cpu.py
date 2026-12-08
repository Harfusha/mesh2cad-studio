"""Screen the current Torch voxel path and an aligned float64 candidate on CPU."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud
from scan2cad_recovery.rust_geometry import voxel_downsample_rust

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    rng = np.random.default_rng(20261202)
    results: list[dict[str, object]] = []
    for offset in (np.zeros(3), np.array([1e8, -1e8, 5e7])):
        cloud = rng.normal(size=(5000, 3)) * [20.0, 8.0, 3.0] + offset
        size = 1.3
        reference = voxel_downsample_rust(cloud, size)
        assert reference is not None
        origin = (cloud.min(axis=0) + cloud.max(axis=0)) * 0.5
        current = (
            GPUPointCloud(
                (cloud - origin).astype(np.float32), device=torch.device("cpu")
            )
            .voxel_downsample(size)
            .cpu_points()
            .astype(np.float64)
            + origin
        )

        values = torch.from_numpy(cloud.copy())
        keys = torch.floor(values / size).to(torch.int64)
        unique, inverse = torch.unique(keys, dim=0, return_inverse=True)
        counts = torch.bincount(inverse, minlength=len(unique))
        sums = torch.zeros((len(unique), 3), dtype=torch.float64)
        sums.index_add_(0, inverse, values)
        candidate = (sums / counts[:, None]).numpy()
        np.testing.assert_array_equal(reference, candidate)
        forward = cKDTree(reference).query(current, workers=1)[0]
        backward = cKDTree(current).query(reference, workers=1)[0]
        results.append(
            {
                "offset": offset.tolist(),
                "voxel_size": size,
                "reference_voxels": len(reference),
                "current_torch_cpu_voxels": len(current),
                "candidate_voxels": len(candidate),
                "candidate_exact_on_cpu": True,
                "reference_to_current_p95": float(np.percentile(backward, 95)),
                "reference_to_current_max": float(backward.max()),
                "current_to_reference_p95": float(np.percentile(forward, 95)),
                "current_to_reference_max": float(forward.max()),
            }
        )
    report = {
        "scenario": "Torch CPU simulation of current voxel path and float64 world-grid candidate",
        "limitations": [
            "No CUDA device used: GPU capacity reservations were present. Torch CUDA reduction order, GPU performance and real scan data remain unverified.",
            "The float64 candidate is a prototype and is not connected to production.",
        ],
        "cases": results,
    }
    output = (
        ROOT / "docs/superpowers/evidence/multiscan-voxel-parity-cpu-2026-11-30.json"
    )
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
