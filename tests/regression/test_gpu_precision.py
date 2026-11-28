import numpy as np
import pytest
import torch

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud, gpu_pairwise_dist

pytestmark = pytest.mark.unit


def test_pairwise_dist_is_translation_invariant_for_large_float64_coordinates():
    base = torch.tensor([[0.0, 0.0, 0.0], [0.25, -0.5, 1.0]], dtype=torch.float64)
    other = torch.tensor([[1.0, 2.0, 2.0], [-1.0, 0.0, 0.0]], dtype=torch.float64)
    translation = torch.tensor([1.0e12, -1.0e12, 5.0e11], dtype=torch.float64)

    expected = gpu_pairwise_dist(base, other)
    actual = gpu_pairwise_dist(base + translation, other + translation)

    torch.testing.assert_close(actual, expected, rtol=1e-10, atol=1e-10)


def test_gpu_point_cloud_uses_local_float32_and_restores_world_coordinates():
    origin = np.array([1.0e12, -1.0e12, 5.0e11], dtype=np.float64)
    points = origin + np.array([[0.0, 0.0, 0.0], [0.125, 0.25, -0.5], [1.0, -1.0, 2.0]])

    cloud = GPUPointCloud(points, device=torch.device("cpu"))

    assert cloud.points.dtype == torch.float32
    assert np.max(np.abs(cloud.points.cpu().numpy())) < 2
    np.testing.assert_allclose(cloud.cpu_points(), points, rtol=0, atol=5e-5)


def test_primitive_world_transform_moves_positions_and_plane_offset_only():
    cloud = GPUPointCloud(
        np.array([[1000.0, 2000.0, 3000.0], [1002.0, 2000.0, 3000.0]]),
        device=torch.device("cpu"),
    )
    local = [{"type": "PLANE", "normal": [0, 0, 1], "offset_d": -2.0,
              "centroid": [0, 0, 2], "bounds": {"min": [-1, -1, 1], "max": [1, 1, 3]}}]

    world = cloud.to_world_primitives(local)

    assert world[0]["centroid"] == [1001.0, 2000.0, 3002.0]
    assert world[0]["offset_d"] == -3002.0
    assert world[0]["bounds"]["min"] == [1000.0, 1999.0, 3001.0]
    assert local[0]["centroid"] == [0, 0, 2]


def test_audit9_pairwise_dist_preserves_near_neighbors_inside_large_cloud():
    # Dot-product norm expansion rounds this 0.01-mm gap to zero in float32,
    # even after translation rebase to the first point.
    x = torch.tensor([
        [0., 0., 0.],
        [1000., 1000., 1000.],
        [1000.01, 1000., 1000.],
    ], dtype=torch.float32)
    result = gpu_pairwise_dist(x, x[1:], chunk_cols=1)
    expected = torch.linalg.vector_norm(x[:, None, :] - x[None, 1:, :], dim=-1)
    torch.testing.assert_close(result, expected, rtol=1e-5, atol=1e-6)
    assert result[1, 1] > 0.009
    assert result[2, 0] > 0.009


def test_audit9_pairwise_dist_rejects_nonfinite_data_and_mixed_dtype():
    import pytest

    valid = torch.tensor([[1., 2., 3.]], dtype=torch.float32)
    with pytest.raises(ValueError, match="PAIRWISE_DISTANCE_NONFINITE_INPUT"):
        gpu_pairwise_dist(valid, torch.tensor([[float("nan"), 0., 0.]]))
    with pytest.raises(ValueError, match="PAIRWISE_DISTANCE_TENSOR_MISMATCH"):
        gpu_pairwise_dist(valid, valid.to(torch.float64))


def test_audit9_pairwise_dist_empty_inputs_and_bounded_chunking():
    a = torch.empty((0, 3), dtype=torch.float32)
    b = torch.ones((5, 3), dtype=torch.float32)
    assert gpu_pairwise_dist(a, b).shape == (0, 5)
    cloud = torch.randn((31, 3), generator=torch.Generator().manual_seed(42))
    measured = gpu_pairwise_dist(cloud, cloud, chunk_cols=7)
    expected = torch.linalg.vector_norm(cloud[:, None, :] - cloud[None, :, :], dim=-1)
    torch.testing.assert_close(measured, expected, atol=1e-5, rtol=1e-5)
