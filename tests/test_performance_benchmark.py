import pytest
import torch

import scan2cad_recovery.gpu_pointcloud as gpu_pointcloud
from scripts.benchmark_performance import run_benchmark_suite

pytestmark = pytest.mark.gpu


def test_cpu_knn_benchmark_rejects_cached_neighbor_index_mismatch(monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)

    def mismatched_knn(points, k, *, algorithm, **kwargs):
        distances = torch.ones((len(points), k), dtype=points.dtype, device=points.device)
        indices = torch.arange(k, device=points.device).expand(len(points), -1).clone()
        if algorithm == "kdtree_cached":
            indices += 1
        return distances, indices

    monkeypatch.setattr(gpu_pointcloud, "gpu_knn", mismatched_knn)

    with pytest.raises(AssertionError, match="Cached kNN"):
        run_benchmark_suite(sizes=[64], runs=1)


def test_gpu_knn_benchmark_compares_same_query_and_reference_counts():
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")

    case = run_benchmark_suite(sizes=[64], runs=1)["benchmarks"][0]
    cpu = case["knn_c_kdtree_sampled_queries"]
    gpu = case["knn_gpu_tiled"]

    assert cpu["query_count"] == gpu["query_count"]
    assert cpu["reference_point_count"] == gpu["reference_point_count"] == 64
    assert cpu["execution_device"] == "cpu"
    assert gpu["execution_device"] == "cuda"
    assert cpu["exactness_verified"] is True
    assert gpu["exactness_verified"] is True


def test_gpu_benchmark_uses_full_cloud_when_pairwise_budget_allows_it():
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")

    case = run_benchmark_suite(sizes=[1024], runs=1)["benchmarks"][0]
    gpu = case["knn_gpu_tiled"]

    assert gpu["query_count"] == 1024
    assert gpu["reference_point_count"] == 1024


def test_gpu_benchmark_measures_cpu_fallback_from_cuda_resident_inputs():
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")

    case = run_benchmark_suite(sizes=[64], runs=1)["benchmarks"][0]
    cpu = case["knn_c_kdtree_cuda_inputs"]
    gpu = case["knn_gpu_tiled"]

    assert cpu["query_count"] == gpu["query_count"] == 64
    assert cpu["reference_point_count"] == gpu["reference_point_count"] == 64
    assert cpu["execution_device"] == "cpu"
    assert gpu["execution_device"] == "cuda"
    assert cpu["exactness_verified"] is True
