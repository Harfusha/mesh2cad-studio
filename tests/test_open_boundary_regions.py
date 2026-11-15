import numpy as np
import pytest

from scan2cad_recovery.general_reconstruction import open_boundary_envelopes
pytestmark = pytest.mark.unit


def test_open_boundary_envelopes_separate_observed_boundary_loops_without_filling():
    vertices = np.array([
        [0., 0., 0.], [2., 0., 0.], [2., 1., 0.], [0., 1., 0.],
        [10., 0., 3.], [12., 0., 3.], [12., 1., 3.], [10., 1., 3.],
    ])
    edges = np.array([
        [0, 1], [1, 2], [2, 3], [3, 0],
        [4, 5], [5, 6], [6, 7], [7, 4],
    ])
    original = vertices.copy()

    regions = open_boundary_envelopes(vertices, edges)

    assert len(regions) == 2
    assert [region['edge_count'] for region in regions] == [4, 4]
    assert all(region['status'] == 'OBSERVED_BOUNDARY' for region in regions)
    assert all(region['kind'] == 'OPEN_BOUNDARY_ENVELOPE' for region in regions)
    assert all(region['boundary_type'] == 'LOOP' for region in regions)
    assert regions[0]['min'] == [0., 0., 0.]
    assert regions[0]['max'] == [2., 1., 0.]
    assert regions[1]['min'] == [10., 0., 3.]
    assert regions[1]['max'] == [12., 1., 3.]
    assert np.array_equal(vertices, original)


def test_open_boundary_envelopes_report_branching_edges_and_empty_input():
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    regions = open_boundary_envelopes(vertices, np.array([[0, 1], [0, 2]]))

    assert len(regions) == 1
    assert regions[0]['boundary_type'] == 'OPEN_CHAIN_OR_BRANCH'
    assert open_boundary_envelopes(vertices, np.empty((0, 2), dtype=np.int64)) == []


def test_open_boundary_envelopes_cap_component_detail_and_reject_bad_indices():
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]])
    edges = np.array([[0, 1], [1, 2]])

    grouped = open_boundary_envelopes(vertices, edges, max_edges=1)
    assert len(grouped) == 1
    assert grouped[0]['detail_limited'] is True
    assert grouped[0]['edge_count'] == 2
    assert grouped[0]['min'] == [0., 0., 0.]
    assert grouped[0]['max'] == [2., 0., 0.]
    with pytest.raises(ValueError, match='boundary edge references a missing vertex'):
        open_boundary_envelopes(vertices, np.array([[0, 3]]))
