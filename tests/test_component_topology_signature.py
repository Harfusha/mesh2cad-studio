from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery import mesh_components
pytestmark = pytest.mark.unit


def test_per_component_euler_signature_catches_cancelling_topology_changes():
    signature = getattr(mesh_components, "component_euler_signature", None)
    assert callable(signature), "mesh reduction must compare topology per component"

    two_disks = np.asarray([
        [0, 1, 2], [0, 2, 3],
        [4, 5, 6], [4, 6, 7],
    ], dtype=np.int64)
    disk_labels = np.asarray([0, 0, 1, 1], dtype=np.int64)

    annulus = []
    for index in range(4):
        following = (index + 1) % 4
        annulus.extend([
            [index, following, 4 + following],
            [index, 4 + following, 4 + index],
        ])
    tetrahedron = [
        [8, 9, 10], [8, 11, 9], [9, 11, 10], [10, 11, 8],
    ]
    changed_topology = np.asarray([*annulus, *tetrahedron], dtype=np.int64)
    changed_labels = np.asarray([0] * len(annulus) + [1] * len(tetrahedron), dtype=np.int64)

    source_signature = signature(two_disks, disk_labels)
    reduced_signature = signature(changed_topology, changed_labels)

    assert len(source_signature) == len(reduced_signature) == 2
    assert sum(source_signature) == sum(reduced_signature) == 2
    assert source_signature == (1, 1)
    assert reduced_signature == (0, 2)
    assert source_signature != reduced_signature


def test_per_component_euler_signature_rejects_mismatched_labels():
    signature = getattr(mesh_components, "component_euler_signature", None)
    assert callable(signature), "mesh reduction must compare topology per component"

    with pytest.raises(ValueError, match="INVALID_COMPONENT_TOPOLOGY_SIGNATURE"):
        signature(np.asarray([[0, 1, 2]], dtype=np.int64), np.asarray([], dtype=np.int64))


def test_boundary_signature_distinguishes_torus_from_annulus_with_same_euler():
    euler_signature = mesh_components.component_euler_signature
    boundary_signature = getattr(mesh_components, "component_boundary_signature", None)
    assert callable(boundary_signature), "mesh reduction must compare boundary components"

    size = 4
    torus = []
    for i in range(size):
        for j in range(size):
            a = i * size + j
            b = ((i + 1) % size) * size + j
            c = ((i + 1) % size) * size + (j + 1) % size
            d = i * size + (j + 1) % size
            torus.extend([[a, b, c], [a, c, d]])

    annulus = []
    for i in range(size):
        following = (i + 1) % size
        annulus.extend([
            [i, following, size + following],
            [i, size + following, size + i],
        ])

    torus_faces = np.asarray(torus, dtype=np.int64)
    annulus_faces = np.asarray(annulus, dtype=np.int64)
    torus_labels = np.zeros(len(torus_faces), dtype=np.int64)
    annulus_labels = np.zeros(len(annulus_faces), dtype=np.int64)

    assert euler_signature(torus_faces, torus_labels) == (0,)
    assert euler_signature(annulus_faces, annulus_labels) == (0,)
    assert boundary_signature(torus_faces, torus_labels) == (0,)
    assert boundary_signature(annulus_faces, annulus_labels) == (2,)


def test_boundary_signature_rejects_malformed_triangles_or_labels():
    signature = getattr(mesh_components, "component_boundary_signature", None)
    assert callable(signature), "mesh reduction must compare boundary components"

    with pytest.raises(ValueError, match="INVALID_COMPONENT_BOUNDARY_SIGNATURE"):
        signature(np.asarray([[0, 0, 1]], dtype=np.int64), np.asarray([0], dtype=np.int64))
    with pytest.raises(ValueError, match="INVALID_COMPONENT_BOUNDARY_SIGNATURE"):
        signature(np.asarray([[0, 1, 2]], dtype=np.int64), np.asarray([], dtype=np.int64))


def test_boundary_signature_rejects_labels_that_split_edge_connected_faces():
    signature = getattr(mesh_components, "component_boundary_signature", None)
    assert callable(signature), "mesh reduction must compare boundary components"

    faces = np.asarray([[0, 1, 2], [1, 3, 2]], dtype=np.int64)
    labels = np.asarray([0, 1], dtype=np.int64)
    with pytest.raises(ValueError, match="INVALID_COMPONENT_BOUNDARY_SIGNATURE"):
        signature(faces, labels)


def test_batched_euler_matches_scalar_with_large_unsigned_ids(monkeypatch):
    monkeypatch.setattr(mesh_components.rust_geometry, "rust_library_loaded", lambda: False)
    rng = np.random.default_rng(42)
    faces = rng.integers(0, 4000, size=(5000, 3), dtype=np.uint64) + np.uint64(2**63)
    labels = rng.integers(0, 128, size=5000, dtype=np.uint64) + np.uint64(2**63)
    faces[::13, 1] = faces[::13, 0]
    expected = []
    for label in np.unique(labels):
        group = faces[labels == label]
        vertices = np.unique(group)
        edges = np.sort(np.concatenate((group[:, [0, 1]], group[:, [1, 2]], group[:, [2, 0]])), axis=1)
        expected.append(len(vertices) - len(np.unique(edges, axis=0)) + len(group))
    calls = []
    batch = mesh_components._component_euler_batched
    def observe(*args):
        calls.append(1)
        return batch(*args)
    monkeypatch.setattr(mesh_components, "_component_euler_batched", observe)
    assert mesh_components.component_euler_signature(faces[::-1], labels[::-1]) == tuple(sorted(expected))
    assert calls == [1]


@pytest.mark.parametrize("fail_sort", [False, True])
def test_batched_euler_memory_error_falls_back(monkeypatch, fail_sort):
    monkeypatch.setattr(mesh_components.rust_geometry, "rust_library_loaded", lambda: False)
    count = 2500
    faces = np.arange(count * 6, dtype=np.int64).reshape(count * 2, 3)
    labels = np.repeat(np.arange(count), 2)
    def fail(*_args, **_kwargs):
        raise MemoryError("simulated allocation failure")
    monkeypatch.setattr(mesh_components, "_component_euler_batched", fail)
    if fail_sort:
        monkeypatch.setattr(mesh_components.np, "argsort", fail)
    assert mesh_components.component_euler_signature(faces, labels) == (2,) * count


@pytest.mark.parametrize("label", [2**53 + 1, 2**63 + 1, 2**64 - 1])
def test_boundary_signature_handles_large_unsigned_labels(label):
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    labels = np.array([label], dtype=np.uint64)
    with np.errstate(invalid="ignore"):
        assert mesh_components.component_boundary_signature(faces, labels) == (1,)


def test_boundary_signature_rejects_split_with_large_unsigned_labels():
    faces = np.array([[0, 1, 2], [1, 3, 2]], dtype=np.int64)
    labels = np.array([2**63 + 1, 2**63 + 2], dtype=np.uint64)
    with np.errstate(invalid="ignore"):
        with pytest.raises(ValueError, match="INVALID_COMPONENT_BOUNDARY_SIGNATURE"):
            mesh_components.component_boundary_signature(faces, labels)


def test_boundary_signature_many_open_and_closed_unsigned_components(monkeypatch):
    monkeypatch.setattr(mesh_components.rust_geometry, "rust_library_loaded", lambda: False)
    count = 2500
    base = np.arange(count, dtype=np.int64)[:, None] * 4
    disks = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
    disk_labels = np.tile(np.arange(count, dtype=np.uint64) + np.uint64(2**63), 2)
    tetra = np.array([[0, 1, 2], [0, 3, 1], [1, 3, 2], [2, 3, 0]], dtype=np.int64) + count * 4
    faces = np.vstack((disks, tetra))
    labels = np.concatenate((disk_labels, np.full(4, np.uint64(2**63 + count), dtype=np.uint64)))
    rng = np.random.default_rng(42)
    order = rng.permutation(len(faces))
    calls = []
    search = mesh_components.np.searchsorted
    def observe(*args, **kwargs):
        calls.append(1)
        return search(*args, **kwargs)
    monkeypatch.setattr(mesh_components.np, "searchsorted", observe)
    with np.errstate(invalid="ignore"):
        assert mesh_components.component_boundary_signature(faces[order], labels[order]) == (0,) + (1,) * count
    assert len(calls) >= 2


@pytest.mark.parametrize("operation", ["argsort", "searchsorted"])
def test_boundary_grouping_memory_error_falls_back(monkeypatch, operation):
    monkeypatch.setattr(mesh_components.rust_geometry, "rust_library_loaded", lambda: False)
    count = 2500
    base = np.arange(count, dtype=np.int64)[:, None] * 4
    faces = np.vstack((base + [0, 1, 2], base + [0, 2, 3]))
    labels = np.tile(np.arange(count, dtype=np.int64), 2)
    def fail(*_args, **_kwargs):
        raise MemoryError("simulated allocation failure")
    monkeypatch.setattr(mesh_components.np, operation, fail)
    assert mesh_components.component_boundary_signature(faces, labels) == (1,) * count
