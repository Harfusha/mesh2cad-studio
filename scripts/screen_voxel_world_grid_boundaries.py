"""CPU-only screen of a possible world-grid Torch voxel implementation."""

from __future__ import annotations

import json

import numpy as np
import torch

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud
from scan2cad_recovery.rust_geometry import voxel_downsample_rust


def torch_world_grid(cloud: np.ndarray, size: float) -> np.ndarray:
    values = torch.from_numpy(cloud.copy())
    keys = torch.floor(values / size).to(torch.int64)
    unique, inverse = torch.unique(keys, dim=0, return_inverse=True)
    counts = torch.bincount(inverse, minlength=len(unique))
    sums = torch.zeros((len(unique), 3), dtype=torch.float64)
    sums.index_add_(0, inverse, values)
    return (sums / counts[:, None]).numpy()


def main() -> None:
    rng = np.random.default_rng(20261203)
    rows = []
    for offset in (0.0, 1e8, -1e8):
        for size in (0.125, 1.3, 10.0):
            boundaries = (np.arange(-30, 31, dtype=np.float64) * size) + offset
            coords = np.concatenate((boundaries, np.nextafter(boundaries, -np.inf),
                                     np.nextafter(boundaries, np.inf)))
            cloud = np.column_stack((coords, rng.permutation(coords), rng.permutation(coords)))
            count = 100_000 if offset == 1e8 and size == 1.3 else 5000
            cloud = np.concatenate((cloud, cloud, rng.normal(size=(count, 3)) * 20 + offset))
            cloud = np.ascontiguousarray(cloud, dtype=np.float64)
            reference = voxel_downsample_rust(cloud, size)
            if reference is None:
                raise RuntimeError("Native reference unavailable")
            candidate = torch_world_grid(cloud, size)
            origin = (cloud.min(axis=0) + cloud.max(axis=0)) * 0.5
            current = (GPUPointCloud((cloud - origin).astype(np.float32), device=torch.device("cpu"))
                       .voxel_downsample(size).cpu_points().astype(np.float64) + origin)
            delta = float(np.max(np.abs(reference - candidate))) if reference.shape == candidate.shape else None
            rows.append({"offset": offset, "size": size, "points": len(cloud),
                         "cpu_voxels": len(reference), "prototype_voxels": len(candidate),
                         "current_voxels": len(current), "prototype_exact": bool(np.array_equal(reference, candidate)),
                         "prototype_max_abs_delta": delta})
    print(json.dumps({"device": "CPU", "cases": rows,
                      "warning": "Prototype only; CUDA reductions, placement and timing not tested."}, indent=2))


if __name__ == "__main__":
    main()
