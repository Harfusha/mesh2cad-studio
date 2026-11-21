import numpy as np
import pytest

from scan2cad_recovery.triangle_distance import (
    _bounded_candidate_faces,
    point_triangle_distance,
)

pytestmark = pytest.mark.unit


def test_point_triangle_distance_handles_face_edges_vertices_and_degeneracy():
    triangle = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]])

    assert point_triangle_distance(np.array([0.5, 0.5, 3.0]), triangle) == pytest.approx(3.0)
    assert point_triangle_distance(np.array([2.0, 2.0, 0.0]), triangle) == pytest.approx(np.sqrt(2.0))
    assert point_triangle_distance(np.array([-1.0, 0.0, 0.0]), triangle) == pytest.approx(1.0)
    assert point_triangle_distance(
        np.array([1.0, 1.0, 0.0]),
        np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [1.0, 0.0, 0.0]]),
    ) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("point", "expected"),
    [
        ((-1.0, 0.5, 0.0), 1.0),       # edge AB
        ((0.5, -1.0, 0.0), 1.0),       # edge AC
        ((2.0, 2.0, 0.0), np.sqrt(2)), # edge BC
        ((-1.0, -1.0, 0.0), np.sqrt(2)),
        ((3.0, -1.0, 0.0), np.sqrt(2)),
        ((-1.0, 3.0, 0.0), np.sqrt(2)),
    ],
)
def test_point_triangle_distance_matches_each_edge_and_vertex_region(point, expected):
    triangle = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]])

    assert point_triangle_distance(np.asarray(point), triangle) == pytest.approx(expected)


def test_point_triangle_distance_scales_down_to_small_millimeter_features():
    scale = 1e-9
    triangle = scale * np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    point = scale * np.array([0.25, 0.25, 0.125])

    assert point_triangle_distance(point, triangle) == pytest.approx(scale * 0.125, rel=1e-12)


@pytest.mark.parametrize(
    ("point", "triangle"),
    [
        ([np.nan, 0.0, 0.0], [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        ([0.0, 0.0, 0.0], [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, np.inf, 0.0]]),
    ],
)
def test_point_triangle_distance_rejects_nonfinite_input(point, triangle):
    with pytest.raises(ValueError, match="POINT_TRIANGLE_NONFINITE"):
        point_triangle_distance(np.asarray(point), np.asarray(triangle))


def test_exact_triangle_oracle_matches_bruteforce_and_face_order_permutations():
    rng = np.random.default_rng(205)
    vertices = rng.normal(size=(60, 3))
    faces = np.arange(60).reshape(-1, 3)
    points = rng.normal(size=(9, 3))
    expected = np.array([
        min(point_triangle_distance(point, vertices[face]) for face in faces)
        for point in points
    ])
    order = rng.permutation(len(faces))
    permuted = np.array([
        min(point_triangle_distance(point, vertices[faces[index]]) for index in order)
        for point in points
    ])

    np.testing.assert_allclose(permuted, expected, rtol=1e-12, atol=1e-12)


def test_deviation_candidate_cap_is_checked_before_materializing_face_indices():
    class OversubscribedTree:
        def query_ball_point(self, _point, _radius, *, workers=1, return_length=False,
                             return_sorted=None):
            if return_length:
                return 100_001
            pytest.fail("candidate list must not be materialized over the configured cap")

    with pytest.raises(ValueError, match="DEVIATION_CANDIDATE_RESOURCE_LIMIT"):
        _bounded_candidate_faces(
            OversubscribedTree(), np.zeros(3), 0.0, 1.0, candidate_limit=100_000
        )


def test_bounded_candidates_keep_long_triangle_with_distant_centroid():
    from scipy.spatial import cKDTree

    vertices = []
    faces = []
    for _ in range(8):
        base = len(vertices)
        vertices.extend([[0.1, 0.0, 0.0], [0.1, 0.01, 0.0], [0.1, 0.0, 0.01]])
        faces.append([base, base + 1, base + 2])
    base = len(vertices)
    vertices.extend([[0.0, 0.0, 0.001], [1000.0, 0.0, 0.0], [0.0, 1000.0, 0.0]])
    faces.append([base, base + 1, base + 2])
    vertices = np.asarray(vertices)
    faces = np.asarray(faces)
    triangles = vertices[faces]
    centroids = triangles.mean(axis=1)
    tree = cKDTree(centroids)
    nearest_distance, _ = tree.query(np.zeros(3), k=1, workers=1)
    maximum_radius = float(np.max(np.linalg.norm(triangles - centroids[:, None, :], axis=2)))

    candidates = _bounded_candidate_faces(
        tree, np.zeros(3), nearest_distance, maximum_radius, candidate_limit=len(faces),
    )
    exact = min(point_triangle_distance(np.zeros(3), triangles[index]) for index in candidates)

    assert len(faces) - 1 in candidates
    assert exact == pytest.approx(0.001, abs=1e-9)


def test_deviation_is_translation_invariant_and_reports_bounded_performance():
    torch = pytest.importorskip("torch")
    from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

    translation = np.array([1.0e9, -1.0e9, 5.0e8])
    vertices = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]]) + translation
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    points = np.array([[0.5, 0.5, 0.25], [3.0, 0.0, 0.5]]) + translation

    inspector = GPUMetrologyInspector(device=torch.device("cpu"))
    result = inspector.compute_deviation(
        points, vertices, faces, chunk_size=1,
    )
    unshifted = inspector.compute_deviation(
        points - translation, vertices - translation, faces, chunk_size=1,
    )

    np.testing.assert_allclose(result["distances"], [0.25, np.sqrt(1.25)], atol=1e-7)
    np.testing.assert_allclose(result["distances"], unshifted["distances"], atol=1e-7)
    assert result["distance_kind"] == "EXACT_POINT_TO_TRIANGLE"
    assert result["verified_bounds"] is True
    profile = result["performance_profile"]
    assert profile["face_count"] == 1
    assert profile["query_point_count"] == 2
    assert profile["exact_triangle_evaluations"] >= 2
    assert profile["candidate_face_limit_per_point"] <= 100_000
    assert profile["peak_candidate_faces_per_point"] == 1
    assert all(value >= 0 for value in profile["timings_seconds"].values())


def test_deviation_checks_candidate_count_before_materializing_face_list(monkeypatch):
    torch = pytest.importorskip("torch")
    import scipy.spatial
    from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

    class OversubscribedTree:
        def __init__(self, _centroids):
            pass

        def query(self, _points, k=1, workers=1):
            return np.array([0.0]), np.array([0])

        def query_ball_point(self, _point, _radius, *, workers=1, return_length=False,
                             return_sorted=None):
            if return_length:
                return 100_001
            pytest.fail("candidate list must not be materialized over the configured cap")

    monkeypatch.setattr(scipy.spatial, "cKDTree", OversubscribedTree)
    vertices = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])

    with pytest.raises(ValueError, match="DEVIATION_CANDIDATE_RESOURCE_LIMIT"):
        GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
            np.array([[0.25, 0.25, 1.0]]), vertices, np.array([[0, 1, 2]]),
        )


@pytest.mark.gpu
def test_cuda_deviation_uses_exact_gpu_triangle_path_when_available():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

    vertices = np.array([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0],
        [4.0, 0.0, 0.0], [6.0, 0.0, 0.0], [5.0, 0.0, 0.0],
    ])
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    points = np.array([[0.5, 0.5, 1.0], [2.0, 2.0, 0.0], [-1.0, 0.0, 0.0], [5.0, 1.0, 0.0]])
    inspector = GPUMetrologyInspector(device=torch.device("cuda"))

    result = inspector.compute_deviation(points, vertices, faces, chunk_size=2)
    expected = np.array([
        min(point_triangle_distance(point, vertices[face]) for face in faces)
        for point in points
    ])

    assert result["execution_backend"] == "cuda"
    profile = result["performance_profile"]
    assert 0 < profile["peak_candidate_pair_batch"] <= profile["gpu_pair_batch_limit"]
    np.testing.assert_allclose(result["distances"], expected, atol=1e-12)


@pytest.mark.gpu
def test_cuda_and_cpu_deviation_match_after_rotation_translation_and_face_reorder():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

    vertices = []
    faces = []
    for _ in range(8):
        base = len(vertices)
        vertices.extend([[0.1, 0.0, 0.0], [0.1, 0.01, 0.0], [0.1, 0.0, 0.01]])
        faces.append([base, base + 1, base + 2])
    base = len(vertices)
    vertices.extend([[0.0, 0.0, 0.001], [1000.0, 0.0, 0.0], [0.0, 1000.0, 0.0]])
    faces.append([base, base + 1, base + 2])
    rotation = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    translation = np.array([1e6, -2e6, 3e6])
    transformed_vertices = np.asarray(vertices) @ rotation.T + translation
    transformed_faces = np.asarray(faces)[::-1]
    point = translation.reshape(1, 3)

    cpu = GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
        point, transformed_vertices, transformed_faces, chunk_size=1,
    )
    cuda = GPUMetrologyInspector(device=torch.device("cuda")).compute_deviation(
        point, transformed_vertices, transformed_faces, chunk_size=1,
    )

    assert cpu["execution_backend"] == "cpu"
    assert cuda["execution_backend"] == "cuda"
    np.testing.assert_allclose(cpu["distances"], [0.001], atol=1e-8)
    np.testing.assert_allclose(cuda["distances"], cpu["distances"], atol=1e-8)


@pytest.mark.gpu
def test_cuda_out_of_memory_returns_resource_limit(monkeypatch):
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    import scan2cad_recovery.gpu_metrology as gpu_metrology

    def raise_oom(*_args, **_kwargs):
        raise torch.cuda.OutOfMemoryError("simulated allocation failure")

    monkeypatch.setattr(gpu_metrology, "_point_triangle_distances_torch", raise_oom)
    vertices = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]])

    with pytest.raises(ValueError, match="DEVIATION_RESOURCE_LIMIT"):
        gpu_metrology.GPUMetrologyInspector(device=torch.device("cuda")).compute_deviation(
            np.array([[0.5, 0.5, 1.0]]), vertices, np.array([[0, 1, 2]]),
        )


@pytest.mark.gpu
def test_cuda_candidate_batches_bound_dense_duplicate_face_memory():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector

    vertices = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]])
    faces = np.repeat(np.array([[0, 1, 2]], dtype=np.int64), 70_000, axis=0)
    points = np.array([[0.5, 0.5, 1.0], [0.25, 0.25, 0.5]])
    result = GPUMetrologyInspector(device=torch.device("cuda")).compute_deviation(
        points, vertices, faces, chunk_size=2
    )

    profile = result["performance_profile"]
    assert result["execution_backend"] == "cuda"
    assert profile["peak_candidate_faces_per_point"] == 70_000
    assert profile["candidate_face_limit_per_point"] == 100_000
    assert profile["peak_candidate_pair_batch"] <= profile["gpu_pair_batch_limit"] == 65_536
    assert profile["exact_triangle_evaluations"] == 140_000
    np.testing.assert_allclose(result["distances"], [1.0, 0.5], atol=1e-12)
