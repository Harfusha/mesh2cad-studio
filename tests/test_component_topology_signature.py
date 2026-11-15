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
