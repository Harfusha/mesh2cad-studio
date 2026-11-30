"""Bounded outlier and voxel-sampling invariants for point-cloud cleanup."""
from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytestmark = pytest.mark.unit

import scan2cad_recovery.gpu_pointcloud as gpu_pointcloud
from scan2cad_recovery.gpu_pointcloud import GPUPointCloud


def test_statistical_outlier_filter_is_chunk_invariant_and_keeps_source_immutable():
    grid = np.stack(np.meshgrid(np.arange(6), np.arange(6), np.arange(6)), axis=-1).reshape(-1, 3)
    source = np.vstack((grid, [1000.0, 1000.0, 1000.0])).astype(np.float64)
    original = source.copy()

    small_chunks = GPUPointCloud(source, device=torch.device("cpu")).filter_statistical_outliers(
        nb_neighbors=8, std_ratio=1.5, chunk_size=17,
    )
    large_chunks = GPUPointCloud(source, device=torch.device("cpu")).filter_statistical_outliers(
        nb_neighbors=8, std_ratio=1.5, chunk_size=128,
    )

    assert len(small_chunks) == len(grid)
    np.testing.assert_array_equal(small_chunks.cpu_points(), large_chunks.cpu_points())
    np.testing.assert_array_equal(source, original)
    assert not np.any(np.all(small_chunks.cpu_points() == [1000.0, 1000.0, 1000.0], axis=1))


def test_chunked_pointcloud_processing_reuses_reference_tree(monkeypatch):
    source = np.random.default_rng(42).normal(size=(128, 3)).astype(np.float32)
    original = gpu_pointcloud.gpu_knn
    algorithms = []

    def record_algorithm(*args, **kwargs):
        algorithms.append(kwargs.get("algorithm", "auto"))
        return original(*args, **kwargs)

    monkeypatch.setattr(gpu_pointcloud, "gpu_knn", record_algorithm)
    cloud = GPUPointCloud(source, device=torch.device("cpu"))

    cloud.filter_statistical_outliers(nb_neighbors=8, chunk_size=17)
    assert algorithms == ["kdtree_cached"] * 8

    algorithms.clear()
    normals, curvatures = cloud.estimate_normals(
        k_neighbors=8, chunk_size=17, viewpoint=(0.0, 0.0, 10.0)
    )
    assert algorithms == ["kdtree_cached"] * 8
    assert torch.isfinite(normals).all()
    assert torch.isfinite(curvatures).all()

    algorithms.clear()
    cloud.filter_statistical_outliers(nb_neighbors=8, chunk_size=len(source))
    assert algorithms == ["auto"]

    algorithms.clear()
    cloud.estimate_normals(
        k_neighbors=8, chunk_size=len(source), viewpoint=(0.0, 0.0, 10.0)
    )
    assert algorithms == ["auto"]


def test_statistical_outlier_filter_preserves_explicitly_protected_sparse_detail():
    grid = np.stack(np.meshgrid(np.arange(6), np.arange(6), np.arange(6)), axis=-1).reshape(-1, 3)
    thin_detail = np.asarray([[1000.0, 0.0, 0.0], [1000.1, 0.0, 0.0]])
    source = np.vstack((grid, thin_detail)).astype(np.float64)
    protected = np.zeros(len(source), dtype=bool)
    protected[-len(thin_detail):] = True
    original = source.copy()

    filtered = GPUPointCloud(source, device=torch.device("cpu")).filter_statistical_outliers(
        nb_neighbors=8, std_ratio=1.5, chunk_size=17, protected_mask=protected,
    )

    assert len(filtered) == len(grid) + len(thin_detail)
    for point in thin_detail:
        assert np.any(np.all(np.isclose(filtered.cpu_points(), point, atol=1e-4), axis=1))
    np.testing.assert_array_equal(source, original)


@pytest.mark.parametrize("protected_mask", [
    [True],
    [0] * 10,
    [[True] * 10],
])
def test_statistical_outlier_filter_rejects_invalid_protected_masks(protected_mask):
    cloud = GPUPointCloud(np.arange(30, dtype=np.float32).reshape(10, 3), device=torch.device("cpu"))

    with pytest.raises(ValueError, match="OUTLIER_FILTER_PROTECTED_MASK_INVALID"):
        cloud.filter_statistical_outliers(protected_mask=protected_mask)


@pytest.mark.parametrize("kwargs", [
    {"nb_neighbors": 0},
    {"nb_neighbors": True},
    {"std_ratio": -0.1},
    {"std_ratio": float("nan")},
    {"std_ratio": float("inf")},
    {"std_ratio": 10**400},
    {"chunk_size": 0},
    {"chunk_size": True},
])
def test_statistical_outlier_filter_rejects_invalid_parameters(kwargs):
    cloud = GPUPointCloud(np.arange(30, dtype=np.float32).reshape(10, 3), device=torch.device("cpu"))

    with pytest.raises(ValueError, match="OUTLIER_FILTER_PARAMETERS_INVALID"):
        cloud.filter_statistical_outliers(**kwargs)


def test_voxel_sampling_uses_local_floor_cells_and_preserves_world_transform():
    origin = np.array([1_000_000.0, -2_000_000.0, 3_000_000.0])
    points = np.array([
        [0.1, 0.1, 0.1], [0.2, 0.1, 0.1], [1.1, 0.1, 0.1], [-0.1, 0.1, 0.1],
    ])
    cloud = GPUPointCloud(
        points, device=torch.device("cpu"), origin_mm=origin, local_coordinates=True,
    )

    sampled = cloud.voxel_downsample(0.5)
    sampled_local = sampled.cpu_points() - origin

    assert len(sampled) == 3
    expected = np.array([[0.15, 0.1, 0.1], [1.1, 0.1, 0.1], [-0.1, 0.1, 0.1]])
    for point in expected:
        assert np.any(np.all(np.isclose(sampled_local, point, atol=1e-6), axis=1))
    np.testing.assert_allclose(cloud.cpu_points() - origin, points, atol=1e-6)


@pytest.mark.parametrize("voxel_size", [-0.1, True, float("nan"), float("inf"), 10**400, "0.5"])
def test_voxel_sampling_rejects_invalid_voxel_sizes(voxel_size):
    cloud = GPUPointCloud(np.zeros((2, 3), dtype=np.float32), device=torch.device("cpu"))

    with pytest.raises(ValueError, match="VOXEL_SIZE_INVALID"):
        cloud.voxel_downsample(voxel_size)


def test_zero_voxel_size_preserves_the_disabled_sampling_noop():
    cloud = GPUPointCloud(np.zeros((2, 3), dtype=np.float32), device=torch.device("cpu"))

    assert cloud.voxel_downsample(0) is cloud
