import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import propose_cross_consensus
pytestmark = pytest.mark.unit


def cloud():
    return np.array([[sx * (x + dx), sy * (y + dy), z + dz]
                     for x, y, z in ((2., 3., 0.), (4., 6., 1.))
                     for sx, sy, dx, dy, dz in ((-1, -1, 0., 0., 0.),
                                                (1, -1, .01, 0., .01),
                                                (-1, 1, -.01, .01, -.01),
                                                (1, 1, 0., -.01, 0.))])


def propose(points, **kwargs):
    return propose_cross_consensus(points, cross_origin=[0, 0, 0], normal_u=[1, 0, 0],
                                   normal_v=[0, 1, 0], tolerance=.1, **kwargs)


def test_consensus_uses_all_four_parts_and_preserves_input():
    points = cloud()
    original = points.copy()
    result = propose(points)
    assert result['status'] == 'PREVIEW_ONLY'
    assert result['group_count'] == 2
    assert result['supporting_indices'].shape == (2, 4)
    assert result['consensus_points'].shape == (8, 3)
    assert np.array_equal(points, original)
    assert result['candidate_created'] is False


def test_many_strict_pairs_keep_quadrant_index_order():
    count = 25
    index = np.arange(count)
    base = np.column_stack(
        (1.0 + index % 5 * 0.25, 2.0 + index // 5 * 0.3, index * 0.005)
    )
    quadrants = [
        base * [-1, -1, 1],
        base * [1, -1, 1],
        base * [-1, 1, 1],
        base,
    ]
    points = np.vstack(quadrants)

    result = propose(points)

    expected = np.column_stack(
        (index, count + index, 2 * count + index, 3 * count + index)
    )
    assert result["group_count"] == count
    assert np.array_equal(result["supporting_indices"], expected)


def test_missing_or_ambiguous_correspondence_remains_unknown():
    points = cloud()
    missing = propose(points[:-1])
    assert missing['group_count'] == 1
    assert missing['unknown_source_count'] == 3
    assert missing['partial_group_count'] == 1
    assert missing['partial_inferred_points'].shape == (1, 3)
    assert missing['partial_inferred_points'][0] == pytest.approx([4., 6., 1.], abs=.02)
    # Duplicate nearest points make the correspondence ambiguous.
    ambiguous = propose(np.vstack([points, points[1]]))
    assert ambiguous['group_count'] == 1
    assert ambiguous['unknown_source_count'] == 5
    assert ambiguous['partial_group_count'] == 0


def test_partial_consensus_does_not_guess_an_excluded_missing_location():
    missing = cloud()[:-1]
    result = propose(missing, excluded_regions=[{'center': [4, 6, 1], 'radius': .2}])
    assert result['partial_group_count'] == 0
    assert len(result['partial_inferred_points']) == 0


@pytest.mark.parametrize('index,expected', [
    (4, [-4., -6., 1.]), (5, [4., -6., 1.]),
    (6, [-4., 6., 1.]), (7, [4., 6., 1.]),
])
def test_partial_consensus_can_suggest_each_missing_quadrant(index, expected):
    result = propose(np.delete(cloud(), index, axis=0))
    assert result['partial_group_count'] == 1
    assert result['partial_inferred_points'][0] == pytest.approx(expected, abs=.02)


def test_protected_part_excludes_all_four_related_samples():
    result = propose(cloud(), excluded_regions=[{'center': [2, -3, 0], 'radius': .2}])
    assert result['group_count'] == 1
    assert result['protected_source_count'] == 4
    assert not any(np.linalg.norm(point - [2, -3, 0]) < .2 for point in result['consensus_points'])


def test_consensus_follows_a_translated_rotated_cross():
    angle = np.radians(31)
    rotation = np.array([[np.cos(angle), -np.sin(angle), 0],
                         [np.sin(angle), np.cos(angle), 0], [0, 0, 1]])
    shift = np.array([12., -7., 4.])
    original = propose(cloud())
    result = propose_cross_consensus(cloud() @ rotation.T + shift, cross_origin=shift,
                                     normal_u=rotation[:, 0], normal_v=rotation[:, 1], tolerance=.1)
    assert result['group_count'] == original['group_count']
    assert (result['consensus_points'] - shift) @ rotation == pytest.approx(original['consensus_points'])


def test_invalid_tolerance_or_cross_fails_closed():
    with pytest.raises(ValueError):
        propose_cross_consensus(cloud(), cross_origin=[0, 0, 0], normal_u=[1, 0, 0],
                                normal_v=[1, 0, 0], tolerance=.1)
    with pytest.raises(ValueError):
        propose_cross_consensus(cloud(), cross_origin=[0, 0, 0], normal_u=[1, 0, 0],
                                normal_v=[0, 1, 0], tolerance=0)
