import numpy as np
import pytest

from scan2cad_recovery.general_reconstruction import (
    GeneralReconstructionError,
    _edge_connected_face_components,
)

pytestmark = pytest.mark.unit


def test_indexed_shell_components_group_shared_edges_but_not_point_contacts():
    faces = np.asarray(
        [
            [0, 1, 2],
            [1, 2, 3],
            [4, 5, 6],
            [5, 6, 7],
            [0, 8, 9],
            [10, 11, 12],
        ],
        dtype=np.int64,
    )

    assert _edge_connected_face_components(faces) == [[0, 1], [2, 3], [4], [5]]


def test_indexed_shell_components_reject_nonmanifold_edges():
    faces = np.asarray([[0, 1, 2], [0, 1, 3], [0, 1, 4]], dtype=np.int64)

    with pytest.raises(
        GeneralReconstructionError, match="NONMANIFOLD_EDGE_IN_INDEXED_SHELL"
    ):
        _edge_connected_face_components(faces)


def test_indexed_shell_rust_components_preserve_component_order_and_point_contacts():
    faces = []
    for pair in range(128):
        start = pair * 4
        faces.extend(([start, start + 1, start + 2], [start, start + 1, start + 3]))
    faces.append([0, 1_000, 1_001])

    components = _edge_connected_face_components(np.asarray(faces, dtype=np.int64))

    assert components == [[2 * pair, 2 * pair + 1] for pair in range(128)] + [[256]]


def test_indexed_shell_rust_components_reject_nonmanifold_edges():
    faces = [[0, 1, 2], [0, 1, 3], [0, 1, 4]]
    for index in range(253):
        start = 10 + index * 3
        faces.append([start, start + 1, start + 2])

    with pytest.raises(
        GeneralReconstructionError, match="NONMANIFOLD_EDGE_IN_INDEXED_SHELL"
    ):
        _edge_connected_face_components(np.asarray(faces, dtype=np.int64))
