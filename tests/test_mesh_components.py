import numpy as np
import pytest
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components as scipy_connected_components

from scan2cad_recovery.mesh_components import connected_face_components
import scan2cad_recovery.mesh_components as mesh_components
from scan2cad_recovery import rust_geometry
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


def test_connected_face_components_uses_native_result_for_large_sparse_graph(monkeypatch):
    face_count = 300
    pairs = np.column_stack((np.arange(200), np.arange(1, 201))).astype(np.int64)
    expected = np.arange(face_count, dtype=np.int32) // 100
    calls = []

    def native(count, edges):
        calls.append((count, edges.copy()))
        return 3, expected

    monkeypatch.setattr(mesh_components.rust_geometry, "connected_face_components_fast", native)
    count, labels = connected_face_components(face_count, pairs)

    assert count == 3
    np.testing.assert_array_equal(labels, expected)
    assert calls and calls[0][0] == face_count


def test_connected_face_components_uses_loaded_native_for_small_graph(monkeypatch):
    calls = []
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: True)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: type('Lib', (), {'s2c_rust_face_components': object()})())
    monkeypatch.setattr(rust_geometry, 'connected_face_components_fast',
                        lambda n, pairs: calls.append((n, pairs.copy())) or (1, np.zeros(n, dtype=np.int32)))
    count, labels = connected_face_components(3, np.array([[0, 1], [1, 2]]))
    assert count == 1 and calls[0][0] == 3
    np.testing.assert_array_equal(labels, [0, 0, 0])


@pytest.mark.parametrize('loaded', [False, True])
def test_connected_face_components_small_graph_falls_back_without_native_symbol(monkeypatch, loaded):
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: loaded)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: object())
    def unexpected(*_args):
        raise AssertionError('unavailable native kernel was called')
    monkeypatch.setattr(rust_geometry, 'connected_face_components_fast', unexpected)
    count, labels = connected_face_components(3, np.array([[0, 1]]))
    assert count == 2
    np.testing.assert_array_equal(labels, [0, 0, 1])


def test_connected_face_components_small_graph_falls_back_when_native_declines(monkeypatch):
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: True)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: type('Lib', (), {'s2c_rust_face_components': object()})())
    monkeypatch.setattr(rust_geometry, 'connected_face_components_fast', lambda *_args: None)
    count, labels = connected_face_components(3, np.array([[0, 1]]))
    assert count == 2
    np.testing.assert_array_equal(labels, [0, 0, 1])


def test_rust_face_component_labels_match_scipy_when_native_library_is_built():
    pairs = np.asarray([[2, 3], [0, 1], [1, 2], [4, 5]], dtype=np.int64)
    result = rust_geometry.connected_face_components_fast(7, pairs)
    if result is None:
        pytest.skip("Rust face-component library is not built")

    rows = np.concatenate((pairs[:, 0], pairs[:, 1]))
    columns = np.concatenate((pairs[:, 1], pairs[:, 0]))
    expected_count, expected_labels = scipy_connected_components(
        coo_matrix((np.ones(len(rows), dtype=np.uint8), (rows, columns)), shape=(7, 7)).tocsr(),
        directed=False,
        return_labels=True,
    )
    assert result[0] == expected_count
    np.testing.assert_array_equal(result[1], expected_labels)


@pytest.mark.parametrize(
    "face_count,pairs",
    [
        (True, np.asarray([[0, 0]], dtype=np.int64)),
        (2.5, np.asarray([[0, 1]], dtype=np.int64)),
        (2, np.asarray([[0, 2]], dtype=np.int64)),
    ],
)
def test_rust_face_component_adapter_rejects_invalid_inputs(face_count, pairs):
    assert rust_geometry.connected_face_components_fast(face_count, pairs) is None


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
