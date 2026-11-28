"""CPU-safe regressions for optional mesh backend selection and fallback."""

from __future__ import annotations

import sys
from types import ModuleType

import numpy as np
import pytest

from scan2cad_recovery import mesh_acceleration

pytestmark = pytest.mark.unit


def _mesh_with_duplicates():
    vertices = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0], [0, 1, 0]],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [3, 2, 4]], dtype=np.int64)
    return vertices, faces


def _install_pymeshlab(monkeypatch, mode="valid"):
    module = ModuleType("pymeshlab")

    class Mesh:
        def __init__(self, vertex_matrix, face_matrix):
            self.vertices = np.asarray(vertex_matrix)
            self.faces = np.asarray(face_matrix)

        def vertex_matrix(self):
            return self.vertices

        def face_matrix(self):
            return self.faces

    class MeshSet:
        def add_mesh(self, mesh, _name):
            self.source = mesh

        def meshing_remove_duplicate_vertices(self):
            if mode == "raises":
                raise RuntimeError("backend failed")
            self.vertices, inverse = np.unique(
                self.source.vertices, axis=0, return_inverse=True
            )
            self.faces = inverse[self.source.faces]
            if mode == "face-count":
                self.faces = self.faces[:-1]
            elif mode == "geometry":
                self.vertices[0, 0] += 10

        def current_mesh(self):
            return Mesh(self.vertices, self.faces)

    module.Mesh = Mesh
    module.MeshSet = MeshSet
    monkeypatch.setitem(sys.modules, "pymeshlab", module)


def test_pymeshlab_dedup_preserves_all_triangle_geometry(monkeypatch):
    _install_pymeshlab(monkeypatch)
    vertices, faces = _mesh_with_duplicates()

    reduced, remapped, backend = mesh_acceleration.deduplicate_mesh(
        vertices,
        faces,
        prefer_gpu=False,
        prefer_pymeshlab=True,
        min_pymeshlab_vertices=1,
    )

    assert backend == "pymeshlab"
    assert len(reduced) == 3
    np.testing.assert_array_equal(vertices[faces], reduced[remapped])


@pytest.mark.parametrize("mode", ["raises", "face-count", "geometry"])
def test_pymeshlab_failure_returns_exact_cpu_fallback(monkeypatch, mode):
    _install_pymeshlab(monkeypatch, mode)
    vertices, faces = _mesh_with_duplicates()

    reduced, remapped, backend = mesh_acceleration.deduplicate_mesh(
        vertices,
        faces,
        prefer_gpu=False,
        prefer_pymeshlab=True,
        min_pymeshlab_vertices=1,
    )

    expected_vertices, inverse = np.unique(vertices, axis=0, return_inverse=True)
    assert backend == "cpu"
    np.testing.assert_array_equal(reduced, expected_vertices)
    np.testing.assert_array_equal(remapped, inverse[faces])
    np.testing.assert_array_equal(vertices[faces], reduced[remapped])


def test_compact_referenced_vertices_remaps_orphans_exactly():
    vertices = np.arange(18, dtype=np.float64).reshape(6, 3)
    faces = np.array([[1, 3, 5], [5, 3, 1]], dtype=np.int64)

    compacted, remapped = mesh_acceleration.compact_referenced_vertices(vertices, faces)

    np.testing.assert_array_equal(compacted, vertices[[1, 3, 5]])
    np.testing.assert_array_equal(remapped, [[0, 1, 2], [2, 1, 0]])


def test_compact_trusts_explicit_all_vertices_referenced_contract():
    vertices = np.zeros((4, 3))
    faces = np.array([[0, 1, 2]], dtype=np.int64)

    compacted, remapped = mesh_acceleration.compact_referenced_vertices(
        vertices, faces, all_vertices_referenced=True
    )

    assert compacted is vertices
    assert remapped is faces


def test_gpu_selector_uses_duplicate_sample_and_respects_ratio(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: True)
    duplicate_heavy = np.zeros((12, 3), dtype=np.float64)
    unique = np.arange(36, dtype=np.float64).reshape(12, 3)

    assert mesh_acceleration.prefer_gpu_mesh_deduplication(
        duplicate_heavy, min_gpu_vertices=1, sample_size=12
    )
    assert not mesh_acceleration.prefer_gpu_mesh_deduplication(
        unique, min_gpu_vertices=1, sample_size=12, max_unique_sample_ratio=0.99
    )


@pytest.mark.parametrize(
    "vertices,threshold",
    [
        (np.zeros((3, 2)), 0),
        (np.array([[0.0, 0.0, np.nan]]), 0),
        (np.zeros((1, 3)), -1),
    ],
)
def test_deduplicate_vertices_rejects_invalid_inputs(vertices, threshold):
    with pytest.raises(ValueError):
        mesh_acceleration.deduplicate_vertices(
            vertices, prefer_gpu=False, min_gpu_vertices=threshold
        )


def test_deduplicate_vertices_falls_back_after_cuda_failure(monkeypatch):
    torch = ModuleType("torch")

    def fail_from_numpy(_points):
        raise RuntimeError("cuda allocation failed")

    torch.from_numpy = fail_from_numpy
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: True)
    vertices, _ = _mesh_with_duplicates()

    unique, inverse, backend = mesh_acceleration.deduplicate_vertices(
        vertices, prefer_gpu=True, min_gpu_vertices=1
    )

    expected, expected_inverse = np.unique(vertices, axis=0, return_inverse=True)
    assert backend == "cpu"
    np.testing.assert_array_equal(unique, expected)
    np.testing.assert_array_equal(inverse, expected_inverse)


@pytest.mark.parametrize(
    "vertices,faces,options",
    [
        (np.zeros((3, 2)), np.array([[0, 1, 2]]), {}),
        (np.array([[0.0, 0.0, np.nan]]), np.array([[0, 0, 0]]), {}),
        (np.zeros((3, 3)), np.array([[0, 1]], dtype=np.int64), {}),
        (np.zeros((3, 3)), np.array([[0.0, 1.0, 2.0]]), {}),
        (np.zeros((3, 3)), np.empty((0, 3), dtype=np.int64), {}),
        (np.zeros((3, 3)), np.array([[0, 1, 3]], dtype=np.int64), {}),
        (
            np.zeros((3, 3)),
            np.array([[0, 1, 2]], dtype=np.int64),
            {"min_gpu_vertices": -1},
        ),
        (
            np.zeros((3, 3)),
            np.array([[0, 1, 2]], dtype=np.int64),
            {"min_pymeshlab_vertices": -1},
        ),
    ],
)
def test_deduplicate_mesh_rejects_invalid_inputs(vertices, faces, options):
    with pytest.raises(ValueError):
        mesh_acceleration.deduplicate_mesh(vertices, faces, **options)


@pytest.mark.parametrize(
    "faces,vertex_count,min_gpu_edges",
    [
        (np.array([[0, 1]], dtype=np.int64), 3, 0),
        (np.empty((0, 3), dtype=np.int64), 3, 0),
        (np.array([[0, 0, 0]], dtype=np.int64), 0, 0),
        (np.array([[0, 1, 2]], dtype=np.int64), 3, -1),
        (np.array([[0, 1, 3]], dtype=np.int64), 3, 0),
    ],
)
def test_edge_incidence_rejects_invalid_topology(faces, vertex_count, min_gpu_edges):
    with pytest.raises(ValueError):
        mesh_acceleration.mesh_edge_incidence(
            faces, vertex_count=vertex_count, min_gpu_edges=min_gpu_edges
        )


def test_edge_incidence_falls_back_when_cuda_kernel_fails(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: True)

    def fail_cuda(*_args, **_kwargs):
        raise RuntimeError("cuda failed")

    monkeypatch.setattr(mesh_acceleration, "_torch_mesh_edge_incidence", fail_cuda)

    edges, counts, backend = mesh_acceleration.mesh_edge_incidence(
        np.array([[0, 1, 2]], dtype=np.int64),
        vertex_count=3,
        prefer_gpu=True,
        min_gpu_edges=0,
    )

    assert backend == "cpu"
    np.testing.assert_array_equal(edges, [[0, 1], [0, 2], [1, 2]])
    np.testing.assert_array_equal(counts, [1, 1, 1])


def test_gpu_selector_stays_cpu_when_cuda_is_unusable(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: False)

    assert not mesh_acceleration.prefer_gpu_mesh_deduplication(
        np.zeros((8, 3)), min_gpu_vertices=1
    )


def test_optional_torch_import_failure_keeps_gpu_selector_cpu(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)

    assert not mesh_acceleration.prefer_gpu_mesh_deduplication(
        np.zeros((8, 3)), min_gpu_vertices=1
    )


def test_deduplicate_mesh_falls_back_when_cuda_call_raises(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: True)
    original = mesh_acceleration.deduplicate_vertices
    calls = 0

    def fail_gpu_once(vertices, **options):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("cuda dedup failed")
        return original(
            vertices, prefer_gpu=False, min_gpu_vertices=options["min_gpu_vertices"]
        )

    monkeypatch.setattr(mesh_acceleration, "deduplicate_vertices", fail_gpu_once)
    vertices, faces = _mesh_with_duplicates()

    reduced, remapped, backend = mesh_acceleration.deduplicate_mesh(
        vertices,
        faces,
        prefer_gpu=True,
        min_gpu_vertices=1,
        prefer_pymeshlab=False,
    )

    expected, inverse = np.unique(vertices, axis=0, return_inverse=True)
    assert backend == "cpu"
    assert calls == 2
    np.testing.assert_array_equal(reduced, expected)
    np.testing.assert_array_equal(remapped, inverse[faces])


def test_edge_incidence_uses_cpu_when_cuda_is_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: False)

    edges, counts, backend = mesh_acceleration.mesh_edge_incidence(
        np.array([[0, 1, 2]], dtype=np.int64),
        vertex_count=3,
        prefer_gpu=True,
        min_gpu_edges=0,
    )

    assert backend == "cpu"
    np.testing.assert_array_equal(edges, [[0, 1], [0, 2], [1, 2]])
    np.testing.assert_array_equal(counts, [1, 1, 1])


def _grid_mesh(side=3):
    ids = np.arange(side * side, dtype=np.int64).reshape(side, side)
    upper_left, upper_right = ids[:-1, :-1].ravel(), ids[:-1, 1:].ravel()
    lower_left, lower_right = ids[1:, :-1].ravel(), ids[1:, 1:].ravel()
    faces = np.vstack(
        (
            np.column_stack((upper_left, upper_right, lower_left)),
            np.column_stack((upper_right, lower_right, lower_left)),
        )
    )
    y, x = np.meshgrid(np.arange(side), np.arange(side), indexing="ij")
    return np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side))), faces


@pytest.mark.parametrize(
    "vertices",
    [
        np.zeros((3, 2)),
        np.empty((0, 3)),
        np.array([[0.0, 0.0, np.nan]]),
    ],
)
def test_voxel_candidate_rejects_invalid_vertices(vertices):
    with pytest.raises(ValueError, match="INVALID_MESH_VERTICES"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, np.array([[0, 0, 0]]), max_faces=4, cell_size=1.0
        )


@pytest.mark.parametrize(
    "faces",
    [
        np.empty((0, 3), dtype=np.int64),
        np.array([[0, 1, 9]], dtype=np.int64),
        np.array([[-1, 1, 2]], dtype=np.int64),
    ],
)
def test_voxel_candidate_rejects_invalid_faces(faces):
    vertices, _ = _grid_mesh()
    with pytest.raises(ValueError, match="INVALID_MESH_TOPOLOGY"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, max_faces=4, cell_size=1.0
        )


@pytest.mark.parametrize(
    "options",
    [
        {"max_faces": True},
        {"max_attempts": 0},
        {"boundary_guard_layers": 17},
    ],
)
def test_voxel_candidate_rejects_invalid_budgets(options):
    vertices, faces = _grid_mesh()
    settings = {"max_faces": 4, "max_attempts": 4, "boundary_guard_layers": 2}
    settings.update(options)
    with pytest.raises(ValueError, match="INVALID_MESH_BUDGET"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, cell_size=1.0, **settings
        )


def test_voxel_candidate_rejects_input_already_within_face_budget():
    vertices, faces = _grid_mesh()
    with pytest.raises(ValueError, match="MESH_WITHIN_FACE_BUDGET"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, max_faces=len(faces), cell_size=1.0
        )


def test_voxel_candidate_derives_cell_size_and_meets_face_budget():
    vertices, faces = _grid_mesh(side=30)

    candidate = mesh_acceleration.voxel_cluster_mesh_candidate(
        vertices, faces, max_faces=1_000, cell_size=None, prefer_gpu=False
    )

    assert 0 < len(candidate["faces"]) <= 1_000
    assert len(candidate["faces"]) < len(faces)
    assert candidate["backend"] == "cpu"


def test_voxel_candidate_refuses_budget_that_cannot_preserve_boundary_guard():
    vertices, faces = _grid_mesh(side=30)

    with pytest.raises(ValueError, match="CLUSTER_CANDIDATE_UNAVAILABLE"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, max_faces=200, cell_size=None, prefer_gpu=False
        )


def test_voxel_candidate_requires_measurable_spacing_for_auto_cell_size():
    _, faces = _grid_mesh()
    vertices = np.zeros((9, 3))

    with pytest.raises(ValueError, match="MESH_SPACING_UNAVAILABLE"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, max_faces=4, cell_size=None, prefer_gpu=False
        )


@pytest.mark.parametrize("cell_size", [True, "1", float("nan"), 0.0, -1.0])
def test_voxel_candidate_rejects_invalid_cell_size(cell_size):
    vertices, faces = _grid_mesh()
    with pytest.raises(ValueError, match="INVALID_CLUSTER_CELL_SIZE"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, max_faces=4, cell_size=cell_size, prefer_gpu=False
        )


def test_voxel_candidate_rejects_nonmanifold_source():
    vertices = np.array([[0.0, 0.0, 0.0], [1, 0, 0], [0, 1, 0]])
    faces = np.tile(np.array([[0, 1, 2]], dtype=np.int64), (5, 1))

    with pytest.raises(ValueError, match="NONMANIFOLD_MESH"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices, faces, max_faces=4, cell_size=1.0
        )


def test_voxel_candidate_refuses_when_attempts_cannot_reduce_mesh():
    vertices, faces = _grid_mesh(side=4)

    with pytest.raises(ValueError, match="CLUSTER_CANDIDATE_UNAVAILABLE"):
        mesh_acceleration.voxel_cluster_mesh_candidate(
            vertices,
            faces,
            max_faces=4,
            cell_size=1e-12,
            max_attempts=1,
            prefer_gpu=False,
        )


def test_voxel_candidate_retries_cpu_after_cuda_failure(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: True)
    vertices, faces = _grid_mesh(side=30)

    candidate = mesh_acceleration.voxel_cluster_mesh_candidate(
        vertices, faces, max_faces=1_000, cell_size=2.0, prefer_gpu=True
    )

    assert candidate["backend"] == "cpu"
    assert 0 < len(candidate["faces"]) <= 1_000


def test_voxel_candidate_uses_cpu_when_cuda_is_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", ModuleType("torch"))
    monkeypatch.setattr(mesh_acceleration, "cuda_is_usable", lambda _torch: False)
    vertices, faces = _grid_mesh(side=30)

    candidate = mesh_acceleration.voxel_cluster_mesh_candidate(
        vertices, faces, max_faces=1_000, cell_size=2.0, prefer_gpu=True
    )

    assert candidate["backend"] == "cpu"
    assert 0 < len(candidate["faces"]) <= 1_000
