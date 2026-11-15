import numpy as np
import pytest

from scan2cad_recovery.mesh_components import connected_face_components
pytestmark = pytest.mark.unit


def test_connected_face_components_groups_adjacent_faces_and_keeps_isolates():
    count, labels = connected_face_components(
        6,
        np.asarray([[0, 1], [1, 2], [3, 4]], dtype=np.int64),
    )

    assert count == 3
    assert labels[0] == labels[1] == labels[2]
    assert labels[3] == labels[4]
    assert labels[5] not in {labels[0], labels[3]}


@pytest.mark.parametrize(
    "face_count,pairs",
    [
        (-1, np.empty((0, 2), dtype=np.int64)),
        (3, np.asarray([[0, 3]], dtype=np.int64)),
        (3, np.asarray([[0, 1, 2]], dtype=np.int64)),
    ],
)
def test_connected_face_components_rejects_malformed_graph(face_count, pairs):
    with pytest.raises(ValueError):
        connected_face_components(face_count, pairs)
