import pytest
import torch

import scan2cad_recovery.gpu_pointcloud as gpu_pointcloud
from scan2cad_recovery.gpu_pointcloud import gpu_knn
pytestmark = pytest.mark.gpu


def _devices():
    return [torch.device("cpu")] + (
        [torch.device("cuda")] if torch.cuda.is_available() else []
    )


def test_gpu_knn_matches_brute_force_and_keeps_exact_neighbors():
    for device in _devices():
        points = torch.tensor(
            [
                [0.0, 0.0, 0.0],
                [0.8, 0.1, 0.0],
                [0.0, 1.3, 0.2],
                [2.4, 0.0, 0.3],
                [3.0, 2.1, 0.7],
                [-1.1, 0.3, 0.2],
                [0.4, -2.0, 0.4],
            ],
            device=device,
        )
        expected = torch.cdist(points, points).topk(4, largest=False)

        distances, indices = gpu_knn(
            points, 4, query_chunk_size=2, reference_chunk_size=3
        )

        assert torch.allclose(distances, expected.values, atol=1e-6)
        assert torch.allclose(
            distances, torch.gather(torch.cdist(points, points), 1, indices), atol=1e-6
        )
        assert torch.equal(
            torch.sort(indices, dim=1).values,
            torch.sort(expected.indices, dim=1).values,
        )


def test_gpu_knn_bounds_every_distance_tile(monkeypatch):
    points = torch.arange(39, dtype=torch.float32).reshape(13, 3)
    original = gpu_pointcloud.gpu_pairwise_dist
    tile_shapes = []

    def record_tile(query, reference, chunk_cols=2048):
        tile_shapes.append((len(query), len(reference)))
        return original(query, reference, chunk_cols=chunk_cols)

    monkeypatch.setattr(gpu_pointcloud, "gpu_pairwise_dist", record_tile)
    distances, indices = gpu_knn(
        points, 3, query_chunk_size=2, reference_chunk_size=4
    )

    assert tile_shapes
    assert max(rows for rows, _ in tile_shapes) <= 2
    assert max(cols for _, cols in tile_shapes) <= 4
    assert distances.shape == (13, 3)
    assert indices.shape == (13, 3)
    assert torch.isfinite(distances).all()
    assert (indices >= 0).all()
    assert (indices < len(points)).all()


def test_gpu_knn_keeps_self_in_subset_queries():
    points = torch.tensor(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [3.0, 0.0, 0.0], [8.0, 0.0, 0.0]]
    )
    query_indices = torch.tensor([1, 3])
    distances, indices = gpu_knn(
        points[query_indices],
        2,
        reference_points=points,
        query_indices=query_indices,
        query_chunk_size=1,
        reference_chunk_size=2,
    )

    assert torch.equal(distances[:, 0], torch.zeros(2))
    assert (indices[:, 0] == query_indices).all()


def test_gpu_knn_rejects_invalid_dimensions_and_tile_sizes():
    points = torch.zeros((4, 3))

    for kwargs in (
        {"k": 0},
        {"k": 5},
        {"k": 1, "query_chunk_size": 0},
        {"k": 1, "reference_chunk_size": 0},
    ):
        with pytest.raises(ValueError):
            gpu_knn(points, **kwargs)


def test_audit9_knn_does_not_collapse_distinct_close_neighbors_into_zero():
    # For large intra-cloud coordinates, squared-norm expansion rounded
    # 1000.00 vs 1000.01 and 1000.02 to the same zero distance.
    refs = torch.tensor([
        [1000., 1000., 1000.],
        [1000.01, 1000., 1000.],
        [1000.02, 1000., 1000.],
    ], dtype=torch.float32)
    query = refs[:1].clone()
    distances, indices = gpu_knn(
        query, 3, reference_points=refs, algorithm="tiled",
        query_chunk_size=1, reference_chunk_size=2,
    )
    assert indices.tolist() == [[0, 1, 2]]
    assert distances[0, 0] == 0.
    assert distances[0, 1] > 0.009
    assert distances[0, 2] > distances[0, 1]
