"""Balanced multiscan sampling preserves world-grid voxel assignment."""

from __future__ import annotations

import math
import sys
from types import ModuleType

import numpy as np
import pytest

from scan2cad_recovery import multiscan_workflow

pytestmark = pytest.mark.unit


def _cloud_with_voxel_boundaries(offset):
    origin = np.array([offset, -offset, offset / 2], dtype=np.float64)
    rng = np.random.default_rng(20261203)
    cloud = rng.uniform(-1, 1, size=(100_000, 3)) * [90.0, 18.0, 7.0] + origin
    cloud[0] = origin + [-100.0, -20.0, -8.0]
    cloud[1] = origin + [100.0, 20.0, 8.0]
    diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))
    voxel_size = 2.0 * diagonal / math.sqrt(5000)
    boundary_points = []
    for axis, center in enumerate(origin):
        first_index = math.floor(center / voxel_size)
        for index in range(first_index - 1, first_index + 2):
            boundary = index * voxel_size
            for value in (
                np.nextafter(boundary, -np.inf),
                boundary,
                np.nextafter(boundary, np.inf),
            ):
                point = origin.copy()
                point[axis] = value
                boundary_points.append(point)
    return np.vstack((cloud, boundary_points))


@pytest.mark.parametrize("offset", [0.0, 1e8], ids=["origin", "large-offset"])
def test_gpu_available_keeps_world_grid_voxel_path(monkeypatch, offset):
    gpu_checks = []
    fake_gpu = ModuleType("scan2cad_recovery.gpu_pointcloud")

    class UnexpectedGpuDispatch:
        def __init__(self, *_args, **_kwargs):
            pytest.fail("Balanced sampling must not dispatch centered float32 CUDA voxels")

    fake_gpu.GPUPointCloud = UnexpectedGpuDispatch
    monkeypatch.setitem(sys.modules, "scan2cad_recovery.gpu_pointcloud", fake_gpu)
    monkeypatch.setattr(
        multiscan_workflow,
        "cuda_is_usable",
        lambda *_: gpu_checks.append(True) or True,
        raising=False,
    )
    cloud = _cloud_with_voxel_boundaries(offset)
    args = ([{"points": cloud}], [np.eye(4)])
    native, native_meta = multiscan_workflow._balanced_multiscan_points(
        *args, max_points=5000
    )
    assert native_meta["backend"] == "cpu"
    assert gpu_checks == []

    monkeypatch.setattr(multiscan_workflow, "voxel_downsample_rust", lambda *_: None)
    fallback, fallback_meta = multiscan_workflow._balanced_multiscan_points(
        *args, max_points=5000
    )
    assert fallback_meta == native_meta
    np.testing.assert_array_equal(fallback, native)
