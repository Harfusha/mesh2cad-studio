import sys

import numpy as np
import pytest

from scan2cad_recovery.mesh_acceleration import mesh_edge_incidence
pytestmark = pytest.mark.gpu


def triangulated_grid(side: int) -> np.ndarray:
    ids = np.arange(side * side, dtype=np.int64).reshape(side, side)
    upper_left = ids[:-1, :-1].ravel()
    upper_right = ids[:-1, 1:].ravel()
    lower_left = ids[1:, :-1].ravel()
    lower_right = ids[1:, 1:].ravel()
    return np.vstack((
        np.column_stack((upper_left, upper_right, lower_left)),
        np.column_stack((upper_right, lower_right, lower_left)),
    ))


def test_mesh_edge_incidence_cpu_counts_grid_topology_exactly():
    side = 20
    faces = triangulated_grid(side)
    edges, counts, backend = mesh_edge_incidence(
        faces, vertex_count=side * side, prefer_gpu=False
    )

    expected_edges = 2 * side * (side - 1) + (side - 1) ** 2
    expected_boundary_edges = 4 * (side - 1)
    assert backend == "cpu"
    assert len(edges) == expected_edges
    assert np.count_nonzero(counts == 1) == expected_boundary_edges
    assert np.all((counts == 1) | (counts == 2))


def test_mesh_edge_incidence_keeps_cpu_for_small_meshes():
    side = 20
    faces = triangulated_grid(side)
    _, _, backend = mesh_edge_incidence(
        faces, vertex_count=side * side, prefer_gpu=True
    )
    assert backend == "cpu"


def test_mesh_edge_incidence_cuda_matches_cpu_when_available():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")

    side = 301
    faces = triangulated_grid(side)
    cpu_edges, cpu_counts, cpu_backend = mesh_edge_incidence(
        faces, vertex_count=side * side, prefer_gpu=False
    )
    gpu_edges, gpu_counts, gpu_backend = mesh_edge_incidence(
        faces, vertex_count=side * side, prefer_gpu=True
    )

    assert cpu_backend == "cpu"
    assert gpu_backend == "cuda"
    np.testing.assert_array_equal(gpu_edges, cpu_edges)
    np.testing.assert_array_equal(gpu_counts, cpu_counts)


def test_compact_referenced_vertices_skips_remap_when_all_vertices_are_used(monkeypatch):
    from scan2cad_recovery import mesh_acceleration

    vertices = np.arange(12, dtype=np.float64).reshape(4, 3)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)

    def unexpected_sort(*args, **kwargs):
        raise AssertionError("Fully referenced mesh should skip index sorting")

    monkeypatch.setattr(np, "unique", unexpected_sort)
    compact_vertices, compact_faces = mesh_acceleration.compact_referenced_vertices(
        vertices, faces
    )

    assert compact_vertices is vertices
    assert compact_faces is faces


def test_compact_referenced_vertices_still_removes_orphan_vertices():
    from scan2cad_recovery.mesh_acceleration import compact_referenced_vertices

    vertices = np.arange(15, dtype=np.float64).reshape(5, 3)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)

    compact_vertices, compact_faces = compact_referenced_vertices(vertices, faces)

    assert compact_vertices.shape == (4, 3)
    np.testing.assert_array_equal(compact_vertices, vertices[:4])
    np.testing.assert_array_equal(compact_faces, faces)


def test_gpu_mesh_dedup_policy_uses_measured_threshold_for_duplicate_heavy_meshes(monkeypatch):
    pytest.importorskip("torch")
    from scan2cad_recovery import mesh_acceleration

    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: True)
    base = np.arange(9_000, dtype=np.float64).reshape(3_000, 3)
    duplicate_heavy = np.tile(base, (167, 1))[:500_000]

    assert not mesh_acceleration.prefer_gpu_mesh_deduplication(duplicate_heavy[:499_999])
    assert mesh_acceleration.prefer_gpu_mesh_deduplication(duplicate_heavy)


def test_cuda_mesh_dedup_matches_exact_cpu_geometry_when_available():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")

    from scan2cad_recovery import mesh_acceleration

    side = 100
    ids = np.arange(side * side, dtype=np.int64).reshape(side, side)
    upper_left = ids[:-1, :-1].ravel()
    upper_right = ids[:-1, 1:].ravel()
    lower_left = ids[1:, :-1].ravel()
    lower_right = ids[1:, 1:].ravel()
    source_faces = np.vstack((
        np.column_stack((upper_left, upper_right, lower_left)),
        np.column_stack((upper_right, lower_right, lower_left)),
    ))
    coordinates = np.column_stack((ids.ravel(), ids.ravel() % side, ids.ravel() // side))
    source_vertices = coordinates[source_faces.reshape(-1)].astype(np.float64)
    triangle_indices = np.arange(len(source_vertices), dtype=np.int64).reshape(-1, 3)

    cpu_vertices, cpu_faces, cpu_backend = mesh_acceleration.deduplicate_mesh(
        source_vertices, triangle_indices, prefer_gpu=False, prefer_pymeshlab=False
    )
    cuda_vertices, cuda_faces, cuda_backend = mesh_acceleration.deduplicate_mesh(
        source_vertices,
        triangle_indices,
        prefer_gpu=True,
        min_gpu_vertices=1,
        prefer_pymeshlab=False,
    )

    assert cpu_backend == "cpu"
    assert cuda_backend == "cuda"
    np.testing.assert_array_equal(cuda_vertices, cpu_vertices)
    np.testing.assert_array_equal(cuda_faces, cpu_faces)


def test_vertex_cluster_candidate_is_bounded_and_preserves_open_boundary_geometry():
    from scan2cad_recovery.mesh_acceleration import voxel_cluster_mesh_candidate

    side = 100
    y, x = np.meshgrid(np.arange(side), np.arange(side), indexing="ij")
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    faces = triangulated_grid(side)
    source_edges, source_counts, _ = mesh_edge_incidence(
        faces, vertex_count=len(vertices), prefer_gpu=False
    )
    source_boundary = vertices[np.unique(source_edges[source_counts == 1])]

    candidate = voxel_cluster_mesh_candidate(
        vertices, faces, max_faces=4_000, cell_size=2.0, prefer_gpu=False
    )

    assert candidate["backend"] == "cpu"
    assert 0 < len(candidate["faces"]) <= 4_000
    assert len(candidate["faces"]) < len(faces)
    candidate_edges, candidate_counts, _ = mesh_edge_incidence(
        candidate["faces"], vertex_count=len(candidate["vertices"]), prefer_gpu=False
    )
    candidate_boundary = candidate["vertices"][np.unique(candidate_edges[candidate_counts == 1])]
    source_keys = np.unique(source_boundary, axis=0)
    candidate_keys = np.unique(candidate_boundary, axis=0)
    np.testing.assert_array_equal(candidate_keys, source_keys)


def test_reviewed_cluster_reuses_source_edges_and_refuses_shifted_boundary(monkeypatch):
    import trimesh
    from scan2cad_recovery import mesh_acceleration
    from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh

    side = 100
    y, x = np.indices((side, side), dtype=np.float64)
    vertices = np.column_stack((x.ravel(), y.ravel(), np.full(side * side, -0.0)))
    faces = triangulated_grid(side)[:, ::-1]
    original_cluster = mesh_acceleration.voxel_cluster_mesh_candidate

    def moved_candidate(points, triangles, **kwargs):
        candidate = original_cluster(points, triangles, **{**kwargs, "prefer_gpu": False})
        candidate["vertices"] = candidate["vertices"] + [0.125, 0.0, 0.0]
        return candidate

    original_edge_index = trimesh.Trimesh.edges_unique_inverse.fget

    def edge_index(mesh):
        assert len(mesh.faces) != len(faces), "Source boundary was computed again"
        return original_edge_index(mesh)

    monkeypatch.setattr(mesh_acceleration, "GPU_MESH_CLUSTER_MIN_FACES", 0)
    monkeypatch.setattr(mesh_acceleration, "voxel_cluster_mesh_candidate", moved_candidate)
    monkeypatch.setattr(trimesh.Trimesh, "edges_unique_inverse", property(edge_index))

    with pytest.raises(ValueError, match="SIMPLIFICATION_DEVIATION_TOO_HIGH") as refusal:
        prepare_reviewed_mesh(vertices, faces, max_faces=4_000)
    assert refusal.value.rejection_reason == "BOUNDARY_GEOMETRY_CHANGED"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows native geometry library required")
def test_native_vertex_cluster_matches_cpu_fallback_exactly(monkeypatch):
    from scan2cad_recovery import mesh_acceleration
    from scan2cad_recovery.rust_geometry import voxel_cluster_labels_rust

    lo, hi = np.iinfo(np.int64).min, np.iinfo(np.int64).max
    keys = np.array([
        [hi, 0, 0, 0], [lo, 2, 0, 0], [-4, 0, 1, 0],
        [-4, -1, 1, 0], [-4, 0, 1, 12], [-4, 0, 1, 0], [lo, 2, 0, 0],
    ], dtype=np.int64)
    groups, expected = np.unique(keys, axis=0, return_inverse=True)
    labels, count = voxel_cluster_labels_rust(keys)
    np.testing.assert_array_equal(labels, expected)
    assert count == len(groups)
    assert voxel_cluster_labels_rust(keys.astype(np.int32)) is None
    assert voxel_cluster_labels_rust(keys[:, :3]) is None

    calls = []

    def observe_native(keys):
        labels = voxel_cluster_labels_rust(keys)
        assert labels is not None
        calls.append(keys.shape)
        return labels

    side = 100
    y, x = np.indices((side, side), dtype=np.float64)
    vertices = np.column_stack((x.ravel() - 50, y.ravel(), np.zeros(side * side)))
    faces = triangulated_grid(side)
    kwargs = {"max_faces": 4_000, "cell_size": 2.0, "prefer_gpu": False}
    monkeypatch.setattr(mesh_acceleration, "voxel_cluster_labels_rust", observe_native)
    native = mesh_acceleration.voxel_cluster_mesh_candidate(vertices, faces, **kwargs)
    assert calls and all(shape == (side * side, 4) for shape in calls)

    monkeypatch.setattr(mesh_acceleration, "voxel_cluster_labels_rust", lambda _keys: None)
    fallback = mesh_acceleration.voxel_cluster_mesh_candidate(vertices, faces, **kwargs)
    for key in ("vertices", "faces", "_source_boundary_edges"):
        np.testing.assert_array_equal(native.pop(key), fallback.pop(key))
    assert native == fallback


def test_cuda_vertex_cluster_candidate_matches_cpu_when_available():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")

    from scan2cad_recovery.mesh_acceleration import voxel_cluster_mesh_candidate

    side = 80
    y, x = np.meshgrid(np.arange(side), np.arange(side), indexing="ij")
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    faces = triangulated_grid(side)
    cpu = voxel_cluster_mesh_candidate(
        vertices, faces, max_faces=2_500, cell_size=2.0, prefer_gpu=False
    )
    cuda = voxel_cluster_mesh_candidate(
        vertices, faces, max_faces=2_500, cell_size=2.0, prefer_gpu=True
    )

    assert cpu["backend"] == "cpu"
    assert cuda["backend"] == "cuda"

    def canonical_triangle_geometry(candidate):
        triangles = candidate["vertices"][candidate["faces"]]
        canonical = np.sort(triangles, axis=1).reshape(len(triangles), 9)
        return canonical[np.lexsort(canonical.T[::-1])]

    np.testing.assert_allclose(
        canonical_triangle_geometry(cuda), canonical_triangle_geometry(cpu),
        rtol=0, atol=1e-10,
    )
