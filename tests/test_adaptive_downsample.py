"""Unit tests for curvature-preserving adaptive point downsampling."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import propose_curvature_adaptive_downsample
from scan2cad_recovery.gpu_pointcloud import GPUPointCloud

pytestmark = pytest.mark.unit


def _generate_test_corner_cloud(n_plane: int = 1500, n_curve: int = 500) -> np.ndarray:
    """Generate cloud with a large flat plane and a high-curvature curved cylinder."""
    rng = np.random.default_rng(42)
    # 1. Flat plane z = 0, x, y in [0, 40]
    x_p = rng.uniform(0, 40, size=n_plane)
    y_p = rng.uniform(0, 40, size=n_plane)
    z_p = rng.normal(0, 0.02, size=n_plane)
    plane = np.column_stack([x_p, y_p, z_p])

    # 2. High-curvature small cylinder: r = 3.0 mm around origin
    theta = rng.uniform(0, 2 * math.pi, size=n_curve)
    z_c = rng.uniform(0, 20, size=n_curve)
    curve = np.column_stack([3.0 * np.cos(theta), 3.0 * np.sin(theta), z_c])

    return np.vstack([plane, curve])


def test_propose_curvature_adaptive_downsample() -> None:
    pts = _generate_test_corner_cloud()
    res = propose_curvature_adaptive_downsample(
        pts,
        base_voxel_size=0.5,
        curvature_threshold=0.03,
        coarse_factor=3.0,
    )

    assert res["status"] == "REVIEW_REQUIRED"
    assert res["source_unchanged"] is True
    assert res["candidate_created"] is False
    assert res["original_count"] == len(pts)
    assert res["downsampled_count"] < res["original_count"]
    # Curvature adaptive sampling should achieve at least 30% point reduction
    assert res["reduction_fraction"] > 0.30

    downsampled = res["downsampled_points"]
    assert isinstance(downsampled, np.ndarray)
    assert downsampled.ndim == 2
    assert downsampled.shape[1] == 3
    assert np.isfinite(downsampled).all()


def test_gpu_pointcloud_adaptive_curvature_downsample() -> None:
    import torch
    pts = _generate_test_corner_cloud()
    # Create GPUPointCloud on CPU tensor
    pc = GPUPointCloud(pts, device=torch.device("cpu"))
    res = pc.adaptive_curvature_downsample(
        base_voxel_size=0.5,
        curvature_threshold=0.03,
        coarse_factor=3.0,
    )

    assert isinstance(res, GPUPointCloud)
    assert len(res.points) < len(pts)
    assert len(res.points) > 50


def test_adaptive_downsample_invalid_voxel_size() -> None:
    pts = np.ones((50, 3))
    with pytest.raises(ValueError, match="BASE_VOXEL_SIZE_INVALID"):
        propose_curvature_adaptive_downsample(pts, base_voxel_size=0.0)

    with pytest.raises(ValueError, match="BASE_VOXEL_SIZE_INVALID"):
        propose_curvature_adaptive_downsample(pts, base_voxel_size=-1.0)
