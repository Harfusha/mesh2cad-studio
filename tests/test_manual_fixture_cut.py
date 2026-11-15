import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import propose_manual_fixture_cut, apply_fixture_mesh_review, suggest_manual_fixture_cut
pytestmark = pytest.mark.unit


def surface():
    triangles = np.array([[[-2, 0, 0], [-2, 1, 0], [-2, 0, 1]],
                          [[-1, 0, 0], [-1, 1, 0], [-1, 0, 1]],
                          [[1, 0, 0], [1, 1, 0], [1, 0, 1]],
                          [[-.2, 3, 0], [.2, 3, 0], [0, 4, 0]]], dtype=float)
    return triangles.reshape(-1, 3), np.arange(12).reshape(-1, 3)


def test_preview_preserves_original_and_crossing_faces():
    vertices, faces = surface()
    before = vertices.copy(), faces.copy()
    proposal = propose_manual_fixture_cut(vertices, faces, point=[0, 0, 0], normal=[1, 0, 0], removed_side=-1)
    assert proposal['status'] == 'REVIEW_REQUIRED'
    assert proposal['proposed_faces'].tolist() == [0, 1]
    assert proposal['uncertain_faces'].tolist() == [3]
    assert proposal['candidate_created'] is False
    assert proposal['unknown_regions']
    assert np.array_equal(vertices, before[0]) and np.array_equal(faces, before[1])
    derived = apply_fixture_mesh_review(vertices, faces, proposal, selected_faces=proposal['proposed_faces'])
    assert derived['faces'].tolist() == faces[[2, 3]].tolist()
    assert derived['hidden_surface_filled'] is False


def test_protected_faces_and_margin_are_never_removed():
    vertices, faces = surface()
    result = propose_manual_fixture_cut(vertices, faces, point=[0, 0, 0], normal=[1, 0, 0], removed_side=-1,
        excluded_regions=[{'center': [-2, .2, .1], 'radius': .1}], margin=1.1)
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert len(result['proposed_faces']) == 0
    assert 0 in result['protected_faces']
    assert 1 in result['uncertain_faces']


@pytest.mark.parametrize('kwargs', [
    {'point': [0, 0, 0], 'normal': [0, 0, 0], 'removed_side': -1},
    {'point': [0, 0, 0], 'normal': [1, 0, 0], 'removed_side': 0},
    {'point': [0, 0, 0], 'normal': [1, 0, 0], 'removed_side': -1, 'margin': -1},
])
def test_invalid_cut_is_rejected(kwargs):
    vertices, faces = surface()
    with pytest.raises(ValueError):
        propose_manual_fixture_cut(vertices, faces, **kwargs)


def test_cut_that_removes_everything_is_blocked():
    vertices, faces = surface()
    result = propose_manual_fixture_cut(vertices, faces, point=[10, 0, 0], normal=[1, 0, 0], removed_side=-1)
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['reason'] == 'CUT_REMOVES_ALL_FACES'


def test_cut_moves_and_rotates_with_the_scan():
    vertices, faces = surface()
    angle = np.radians(37.)
    rotation = np.array([[np.cos(angle), -np.sin(angle), 0.],
                         [np.sin(angle), np.cos(angle), 0.], [0., 0., 1.]])
    offset = np.array([8., -3., 4.])
    first = propose_manual_fixture_cut(vertices, faces, point=[0, 0, 0], normal=[1, 0, 0], removed_side=-1)
    moved = propose_manual_fixture_cut(vertices @ rotation.T + offset, faces, point=offset,
                                       normal=rotation[:, 0], removed_side=-1)
    assert moved['proposed_faces'].tolist() == first['proposed_faces'].tolist()
    assert moved['uncertain_faces'].tolist() == first['uncertain_faces'].tolist()


def test_changing_side_keeps_a_preview_of_the_opposite_part():
    vertices, faces = surface()
    result = propose_manual_fixture_cut(vertices, faces, point=[0, 0, 0], normal=[1, 0, 0], removed_side=1)
    assert result['proposed_faces'].tolist() == [2]
    assert result['uncertain_faces'].tolist() == [3]


def test_invalid_protected_region_is_rejected_even_if_no_faces_are_selected():
    vertices, faces = surface()
    with pytest.raises(ValueError):
        propose_manual_fixture_cut(vertices, faces, point=[100, 0, 0], normal=[1, 0, 0],
                                   removed_side=1, excluded_regions=[{'center': [0, 0, 0], 'radius': -1}])


def test_suggest_end_fixture_plane_keeps_unknown_and_requires_review():
    rng = np.random.default_rng(5)
    body = np.column_stack((rng.uniform(-5, 5, 6000), rng.uniform(-30, 50, 6000), rng.uniform(-1, 1, 6000)))
    stand = np.column_stack((rng.uniform(-6, 6, 2000), rng.uniform(-45, -30, 2000), rng.uniform(-6, 6, 2000)))
    result = suggest_manual_fixture_cut(np.vstack((body, stand)))
    assert result['status'] == 'REVIEW_REQUIRED'
    assert abs(result['point'][1] + 30) < 6
    assert abs(result['normal'][1]) > .95
    assert result['candidate_created'] is False
    assert result['uncertainty']


def test_suggest_ambiguous_two_ends_stops_with_one_question():
    rng = np.random.default_rng(6)
    body = np.column_stack((rng.uniform(-5, 5, 6000), rng.uniform(-30, 30, 6000), rng.uniform(-1, 1, 6000)))
    ends = np.vstack([np.column_stack((rng.uniform(-6, 6, 1500), rng.uniform(a, b, 1500), rng.uniform(-6, 6, 1500)))
                      for a,b in ((-45, -30), (30, 45))])
    result = suggest_manual_fixture_cut(np.vstack((body, ends)))
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['question'].count('?') == 1
    assert result['candidate_created'] is False
