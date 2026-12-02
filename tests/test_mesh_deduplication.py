import numpy as np
import pytest

from scan2cad_recovery.mesh_acceleration import (
    deduplicate_mesh,
    prefer_gpu_mesh_deduplication,
)
pytestmark = pytest.mark.gpu


def _duplicate_mesh():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
    ])
    faces = np.asarray([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    return vertices, faces


def test_mesh_deduplication_cpu_returns_exact_unique_vertices_and_faces():
    vertices, faces = _duplicate_mesh()

    unique, remapped, backend = deduplicate_mesh(
        vertices, faces, prefer_gpu=False, prefer_pymeshlab=False
    )

    expected_vertices, inverse = np.unique(vertices, axis=0, return_inverse=True)
    assert backend == "cpu"
    np.testing.assert_array_equal(unique, expected_vertices)
    np.testing.assert_array_equal(remapped, inverse[faces])


def test_gpu_selector_prefers_duplicate_heavy_mesh_when_cuda_probe_succeeds(monkeypatch):
    monkeypatch.setattr(
        "scan2cad_recovery.mesh_acceleration.cuda_is_usable", lambda _torch: True
    )
    vertices, _ = _duplicate_mesh()

    assert prefer_gpu_mesh_deduplication(
        vertices, min_gpu_vertices=1, sample_size=len(vertices)
    )


def test_mesh_deduplication_cuda_matches_cpu_exactly_when_available():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is not available")
    vertices, faces = _duplicate_mesh()

    cpu_vertices, cpu_faces, cpu_backend = deduplicate_mesh(
        vertices, faces, prefer_gpu=False, prefer_pymeshlab=False
    )
    gpu_vertices, gpu_faces, gpu_backend = deduplicate_mesh(
        vertices, faces, prefer_gpu=True, min_gpu_vertices=0,
        prefer_pymeshlab=False,
    )

    assert cpu_backend == "cpu"
    assert gpu_backend == "cuda"
    np.testing.assert_array_equal(gpu_vertices, cpu_vertices)
    np.testing.assert_array_equal(gpu_faces, cpu_faces)
