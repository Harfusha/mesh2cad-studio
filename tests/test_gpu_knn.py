import numpy as np
import pytest
import torch

import scan2cad_recovery.gpu_pointcloud as gpu_pointcloud
from scan2cad_recovery.gpu_pointcloud import gpu_knn
pytestmark = pytest.mark.gpu


def _devices():
    return [torch.device("cpu")] + (
        [torch.device("cuda")] if torch.cuda.is_available() else []
    )


@pytest.mark.parametrize(
    ("thread_limit", "expected_workers"),
    [("1", 1), ("4", 4), ("0", 1), ("invalid", 1), ("999", 32)],
)
def test_cpu_kdtree_uses_bounded_worker_thread_limit(
    monkeypatch, thread_limit, expected_workers
):
    from scipy import spatial

    real_tree = spatial.cKDTree
    observed_workers = []

    class RecordingTree:
        def __init__(self, *args, **kwargs):
            self._tree = real_tree(*args, **kwargs)

        def query(self, *args, **kwargs):
            observed_workers.append(kwargs.get("workers"))
            return self._tree.query(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._tree, name)

    monkeypatch.setenv("OMP_NUM_THREADS", thread_limit)
    monkeypatch.setattr(spatial, "cKDTree", RecordingTree)
    points = torch.arange(96, dtype=torch.float32).reshape(32, 3)

    gpu_knn(points, 3, algorithm="kdtree", use_tree_cache=False)

    assert observed_workers == [expected_workers]


def test_knn_tree_reuses_private_self_query_snapshot(monkeypatch):
    from scipy import spatial

    real_tree = spatial.cKDTree
    copy_options = []
    tree_dtypes = []

    def recording_tree(data, **kwargs):
        tree = real_tree(data, **kwargs)
        copy_options.append(kwargs.get("copy_data"))
        tree_dtypes.append(tree.data.dtype)
        return tree

    monkeypatch.setattr(spatial, "cKDTree", recording_tree)
    points = torch.randn((64, 3))
    gpu_knn(points, 4, algorithm="kdtree", use_tree_cache=False)
    gpu_knn(points[:8].clone(), 4, reference_points=points, algorithm="kdtree")

    assert copy_options == [False, True]
    assert tree_dtypes == [np.float64, np.float64]


def test_auto_knn_uses_measured_fast_kdtree_default_on_cpu_and_cuda():
    for device in _devices():
        points = torch.randn(64, 3, dtype=torch.float32, device=device)
        stats = {}

        distances, indices = gpu_knn(points, 4, algorithm="auto", stats=stats)

        assert stats["algorithm_used"] == "kdtree_built"
        assert distances.device.type == device.type
        assert indices.device.type == device.type


def test_knn_stats_report_device_used_by_search_kernel():
    for device in _devices():
        points = torch.randn(32, 3, dtype=torch.float32, device=device)
        stats = {}

        gpu_knn(points, 4, algorithm="tiled", stats=stats)

        assert stats["execution_device"] == device.type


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
        points, 3, query_chunk_size=2, reference_chunk_size=4, algorithm="tiled"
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


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached"])
@pytest.mark.parametrize("reference_chunk_size", [2, 7])
def test_knn_equal_distance_ties_use_lowest_reference_index(algorithm, reference_chunk_size):
    for device in _devices():
        reference = torch.tensor([
            [1., 0., 0.], [-1., 0., 0.], [0., 1., 0.],
            [0., -1., 0.], [0., 0., 1.], [0., 0., -1.],
            [2., 0., 0.],
        ], dtype=torch.float64, device=device)
        query = torch.zeros((1, 3), dtype=torch.float64, device=device)

        distances, indices = gpu_knn(
            query, 3, reference_points=reference, algorithm=algorithm,
            query_chunk_size=1, reference_chunk_size=reference_chunk_size,
        )

        assert indices.tolist() == [[0, 1, 2]]
        assert distances.tolist() == [[1., 1., 1.]]
        gpu_pointcloud.clear_tree_cache()


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached"])
def test_knn_internal_equal_distance_ties_use_lowest_reference_index(algorithm):
    reference = torch.tensor([
        [1., 0., 0.], [-1., 0., 0.], [0., 1., 0.],
        [0., -2., 0.], [0., 0., 3.], [5., 0., 0.],
    ], dtype=torch.float64)
    query = torch.zeros((1, 3), dtype=torch.float64)

    distances, indices = gpu_knn(
        query, 4, reference_points=reference, algorithm=algorithm,
        reference_chunk_size=3,
    )

    assert indices.tolist() == [[0, 1, 2, 3]]
    assert distances.tolist() == [[1., 1., 1., 2.]]
    gpu_pointcloud.clear_tree_cache()


def test_kdtree_tie_probe_obeys_knn_output_chunk_budget(monkeypatch):
    import scipy.spatial

    monkeypatch.setattr(gpu_pointcloud, "MAX_KNN_OUTPUT_ELEMENTS", 8)
    original_tree = scipy.spatial.cKDTree
    query_shapes = []

    class RecordingTree:
        def __init__(self, *args, **kwargs):
            self.tree = original_tree(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self.tree, name)

        def query(self, points, k=1, **kwargs):
            query_shapes.append((len(points), k))
            return self.tree.query(points, k=k, **kwargs)

    monkeypatch.setattr(scipy.spatial, "cKDTree", RecordingTree)
    reference = torch.tensor([[float(i), 0., 0.] for i in range(6)])
    distances, indices = gpu_knn(
        reference[:4], 2, reference_points=reference, algorithm="kdtree"
    )

    assert query_shapes
    assert all(rows * k <= 8 for rows, k in query_shapes)
    assert distances.shape == indices.shape == (4, 2)


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached"])
@pytest.mark.parametrize("k", [1, 2, 3])
def test_audit14_duplicate_points_keep_explicit_self_identity(algorithm, k):
    # cKDTree returns arbitrary zero-distance duplicate indices; callers
    # passing a validated self-map must get that exact index first.
    reference = torch.tensor([[0., 0., 0.]] * 7 + [[1., 0., 0.]])
    query_indices = torch.tensor([5, 7], dtype=torch.long)
    queries = reference.index_select(0, query_indices)
    distances, indices = gpu_knn(
        queries, k, reference_points=reference, query_indices=query_indices,
        algorithm=algorithm, query_chunk_size=1, reference_chunk_size=3,
    )
    assert indices[:, 0].tolist() == [5, 7]
    assert torch.equal(distances[:, 0], torch.zeros(2))
    assert torch.all(distances[:, 1:] >= 0)
    gpu_pointcloud.clear_tree_cache()


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached"])
def test_audit14_bogus_explicit_self_mapping_never_forges_zero_distance(algorithm):
    reference = torch.tensor([[0., 0., 0.], [3., 0., 0.]])
    queries = torch.tensor([[1., 0., 0.]])
    with pytest.raises(ValueError, match="KNN_QUERY_INDICES_COORDINATE_MISMATCH"):
        gpu_knn(
            queries, 1, reference_points=reference,
            query_indices=torch.tensor([0]), algorithm=algorithm,
        )


@pytest.mark.parametrize("invalid", [torch.tensor([0.]), torch.tensor([True]),
                                      torch.tensor([0], dtype=torch.int16)])
def test_audit14_self_mapping_rejects_nonnative_index_dtypes(invalid):
    reference = torch.tensor([[0., 0., 0.]])
    with pytest.raises(ValueError, match="KNN_QUERY_INDICES_INVALID"):
        gpu_knn(
            reference.clone(), 1, reference_points=reference,
            query_indices=invalid,
        )


@pytest.mark.parametrize("bad_k", [True, 1.0])
def test_audit14_invalid_k_types_are_rejected(bad_k):
    reference = torch.tensor([[0., 0., 0.]])
    with pytest.raises(ValueError):
        gpu_knn(reference, bad_k)


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached"])
def test_audit14_knn_precision_is_consistent_across_algorithms(algorithm):
    float64_reference = torch.tensor(
        [[1.e12, 0., 0.], [1.e12 + .125, 0., 0.], [1.e12 + .5, 0., 0.]],
        dtype=torch.float64,
    )
    distances, indices = gpu_knn(
        float64_reference[:1], 3, reference_points=float64_reference,
        query_indices=torch.tensor([0]), algorithm=algorithm,
        reference_chunk_size=2,
    )
    assert distances.dtype == torch.float64
    assert indices.tolist() == [[0, 1, 2]]
    torch.testing.assert_close(
        distances[0], torch.tensor([0., .125, .5], dtype=torch.float64),
        rtol=0., atol=1e-12,
    )


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached"])
def test_audit14_knn_rejects_dtype_mismatch_instead_of_changing_oracle(algorithm):
    queries = torch.tensor([[0., 0., 0.]], dtype=torch.float32)
    ref = queries.to(torch.float64)
    with pytest.raises(ValueError, match="KNN_POINT_DTYPE_MISMATCH"):
        gpu_knn(queries, 1, reference_points=ref, algorithm=algorithm)
    for dtype in (torch.int64, torch.float16, torch.bfloat16):
        source = torch.zeros((1, 3), dtype=dtype)
        with pytest.raises(ValueError, match="KNN_POINT_DTYPE_MISMATCH"):
            gpu_knn(source, 1, algorithm=algorithm)


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached", "auto"])
def test_audit15_rejects_oversized_dense_knn_results_before_indexing(algorithm):
    # 4,097 x 4,097 > 8,388,608 entries. No dense N×k allocation and
    # no cKDTree construction should happen, even for an explicit backend.
    points = torch.zeros((4097, 3), dtype=torch.float32)
    with pytest.raises(ValueError, match="KNN_OUTPUT_RESOURCE_LIMIT"):
        gpu_knn(points, 4097, algorithm=algorithm)


@pytest.mark.parametrize("invalid", [0, -1, True, 1.5, float("nan")])
def test_audit15_invalid_auto_backend_comparison_budget_is_rejected(invalid):
    points = torch.tensor([[0., 0., 0.]])
    with pytest.raises(ValueError, match="KNN_COMPARISON_BUDGET_INVALID"):
        gpu_knn(points, 1, max_tiled_comparisons=invalid)


def test_audit15_small_knn_results_remain_unaffected_by_output_budget():
    points = torch.tensor([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]])
    for algorithm in ("tiled", "kdtree", "kdtree_cached", "auto"):
        distances, indices = gpu_knn(points, 3, algorithm=algorithm)
        assert distances.shape == (3, 3)
        assert indices.shape == (3, 3)
        assert indices[:, 0].tolist() == [0, 1, 2]


def test_audit15_cached_tree_uses_frozen_query_coordinates_after_live_mutation(monkeypatch):
    """Live query mutation after hashing must not forge a zero self-distance."""
    from scan2cad_recovery.gpu_pointcloud import clear_tree_cache

    clear_tree_cache()
    reference = torch.tensor([[0., 0., 0.], [2., 0., 0.]])
    query = reference[:1].clone()
    original_sha = gpu_pointcloud.hashlib.sha256
    invoked = {"mutated": False}

    def mutate_query_after_snapshot_hash(data=b""):
        digest = original_sha(data)
        if not invoked["mutated"]:
            invoked["mutated"] = True
            query.data[0] = torch.tensor([100., 0., 0.])
        return digest

    monkeypatch.setattr(gpu_pointcloud.hashlib, "sha256", mutate_query_after_snapshot_hash)
    distances, indices = gpu_knn(
        query, 1, reference_points=reference,
        query_indices=torch.tensor([0]), algorithm="kdtree_cached",
    )
    assert invoked["mutated"]
    assert distances.tolist() == [[0.]]
    assert indices.tolist() == [[0]]

    # The next call sees the newly mutated live query and refuses to map it
    # to the old reference point merely because its explicit index is 0.
    with pytest.raises(ValueError, match="KNN_QUERY_INDICES_COORDINATE_MISMATCH"):
        gpu_knn(
            query, 1, reference_points=reference,
            query_indices=torch.tensor([0]), algorithm="kdtree_cached",
        )
    clear_tree_cache()


def test_audit15_noncached_tree_uses_frozen_query_during_construction(monkeypatch):
    from scipy import spatial

    reference = torch.tensor([[0., 0., 0.], [5., 0., 0.]])
    query = reference[:1].clone()
    original_constructor = spatial.cKDTree
    mutated = {"done": False}

    def mutate_during_tree_build(*args, **kwargs):
        tree = original_constructor(*args, **kwargs)
        query.data[0] = torch.tensor([50., 0., 0.])
        mutated["done"] = True
        return tree

    monkeypatch.setattr(spatial, "cKDTree", mutate_during_tree_build)
    distances, indices = gpu_knn(
        query, 1, reference_points=reference,
        query_indices=torch.tensor([0]), algorithm="kdtree",
    )
    assert mutated["done"]
    assert distances.tolist() == [[0.]]
    assert indices.tolist() == [[0]]


def test_audit15_explicit_self_index_snapshot_survives_caller_mutation(monkeypatch):
    from scan2cad_recovery.gpu_pointcloud import clear_tree_cache

    clear_tree_cache()
    reference = torch.tensor([[0., 0., 0.]] * 7 + [[1., 0., 0.]])
    query = reference[5:6].clone()
    identity = torch.tensor([5])
    original_sha = gpu_pointcloud.hashlib.sha256
    changed = {"done": False}

    def replace_requested_identity_after_snapshot(data=b""):
        digest = original_sha(data)
        if not changed["done"]:
            changed["done"] = True
            # Both references have identical coordinates; coordinates alone
            # cannot detect a forged identity when caller mutates indices.
            identity.data[0] = 1
        return digest

    monkeypatch.setattr(gpu_pointcloud.hashlib, "sha256", replace_requested_identity_after_snapshot)
    distances, indices = gpu_knn(
        query, 1, reference_points=reference,
        query_indices=identity, algorithm="kdtree_cached",
    )
    assert changed["done"]
    assert identity.tolist() == [1]
    assert indices.tolist() == [[5]]
    assert distances.tolist() == [[0.]]
    clear_tree_cache()


@pytest.mark.parametrize("algorithm", ["tiled", "kdtree", "kdtree_cached", "auto"])
@pytest.mark.parametrize("seed", [7, 109])
def test_audit15_random_float64_knn_matches_independent_distance_order(algorithm, seed):
    """Nondegenerate nearest-neighbor outputs must agree across backends."""
    rng = torch.Generator().manual_seed(seed)
    reference = torch.randn((67, 3), generator=rng, dtype=torch.float64)
    query = reference[:9].clone()
    identity = torch.arange(9)
    oracle_distances = torch.cdist(
        query, reference, p=2, compute_mode="donot_use_mm_for_euclid_dist"
    )
    for k in (1, 3, 7):
        expected = torch.argsort(oracle_distances, dim=1, stable=True)[:, :k]
        distances, indices = gpu_knn(
            query, k, reference_points=reference,
            query_indices=identity, algorithm=algorithm,
            query_chunk_size=4, reference_chunk_size=13,
        )
        assert torch.equal(indices, expected)
        torch.testing.assert_close(
            distances, torch.gather(oracle_distances, 1, expected),
            rtol=1e-11, atol=1e-11,
        )
    gpu_pointcloud.clear_tree_cache()


def test_audit15_oversized_tiled_parameters_adapt_to_distance_budget(monkeypatch):
    # Avoid millions of computations: temporarily reduce the same hard cap
    # both the inner distance kernel and the auto-tiler consult.
    monkeypatch.setattr(gpu_pointcloud, "MAX_PAIRWISE_DISTANCE_ELEMENTS", 40)
    reference = torch.tensor([
        [float(i * i) + .17 * i, float(i) / 3., 0.] for i in range(13)
    ], dtype=torch.float64)
    query = reference[:7].clone()
    expected = torch.cdist(query, reference, p=2,
                           compute_mode="donot_use_mm_for_euclid_dist")
    stats = {}
    distances, indices = gpu_knn(
        query, 3, reference_points=reference, algorithm="tiled",
        query_chunk_size=100, reference_chunk_size=100,
        stats=stats,
    )
    assert stats["effective_query_chunk_size"] == 7
    assert stats["effective_reference_chunk_size"] == 5
    assert (stats["effective_query_chunk_size"]
            * stats["effective_reference_chunk_size"] <= 40)
    oracle_indices = torch.argsort(expected, dim=1)[:, :3]
    assert torch.equal(indices, oracle_indices)
    torch.testing.assert_close(
        distances, torch.gather(expected, 1, oracle_indices),
        rtol=1e-12, atol=1e-12,
    )


def test_audit16_output_limit_checked_before_expensive_self_map_validation(monkeypatch):
    points = torch.zeros((4097, 3), dtype=torch.float64)
    explicit_indices = torch.arange(len(points))
    def must_not_validate_coordinates(*args, **kwargs):
        pytest.fail("Rejection should precede potentially expensive coordinate matching")
    monkeypatch.setattr(torch, "equal", must_not_validate_coordinates)
    with pytest.raises(ValueError, match="KNN_OUTPUT_RESOURCE_LIMIT"):
        gpu_knn(
            points.clone(), 4097, reference_points=points,
            query_indices=explicit_indices, algorithm="kdtree_cached",
        )
