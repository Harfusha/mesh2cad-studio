import numpy as np
import torch

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud, gpu_pairwise_dist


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
