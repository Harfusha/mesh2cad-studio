import numpy as np
from numpy.typing import NDArray
import pytest

from scan2cad_recovery.scan_cleaning import propose_mirror_cross
pytestmark = pytest.mark.unit


def rectangle_cloud(
    angle: float = 0.0,
    shift: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    # Four quadrants of a distinctly non-square object: mirror symmetry does
    # not imply that a 90-degree rotation maps the part to itself.
    points = np.array([[sx*x, sy*y, z] for x in np.linspace(1, 6, 9)
                        for y in np.linspace(.5, 2.5, 7) for z in (-.3, .3)
                        for sx in (-1, 1) for sy in (-1, 1)])
    a = np.radians(angle)
    rotation = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    return points @ rotation.T + np.asarray(shift), rotation


def test_cross_detects_two_reflection_planes_on_nonsquare_rotated_part() -> None:
    cloud, rotation = rectangle_cloud(17, (4., -2., .4))
    old = cloud.copy()
    result = propose_mirror_cross(cloud)
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['kind'] == 'MIRROR_CROSS'
    assert np.linalg.norm(np.asarray(result['cross']['origin']) - [4, -2, .4]) < .1
    normals = np.asarray(result['cross']['normals'])
    assert abs(normals[0] @ normals[1]) < 1e-8
    assert abs(normals[0] @ rotation[:, 0]) > .98 or abs(normals[1] @ rotation[:, 0]) > .98
    assert min(result['quadrant_similarity']) > .95
    assert result['candidate_created'] is False
    assert np.array_equal(cloud, old)


def test_cross_selects_symmetric_cross_section_axes_for_tall_asymmetric_part() -> None:
    points = np.array([
        [sx * x, sy * y, z]
        for x in (1., 2.) for y in (.35, .7)
        for z in (0., .5, 1.5, 3.5, 7.)
        for sx in (-1, 1) for sy in (-1, 1)
    ])
    rotation = np.array([
        [.36, -.48, .8],
        [.8, .60, 0.],
        [-.48, .64, .6],
    ])
    cloud = points @ rotation.T + [3., -4., 2.]

    result = propose_mirror_cross(cloud)

    normals = np.asarray(result['cross']['normals'])
    expected = (rotation[:, 0], rotation[:, 1])
    assert max(abs(normals[0] @ expected[0]), abs(normals[1] @ expected[0])) > .98
    assert max(abs(normals[0] @ expected[1]), abs(normals[1] @ expected[1])) > .98
    assert min(result['quadrant_similarity']) > .95


def test_missing_quadrant_requires_a_specific_question() -> None:
    cloud, _ = rectangle_cloud()
    missing = cloud[~((cloud[:, 0] > 0) & (cloud[:, 1] > 0))]
    result = propose_mirror_cross(missing)
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['reason'] in ('FOUR_QUADRANT_IMBALANCE', 'CROSS_SYMMETRY_WEAK')
    assert '?' in result['question']
    assert result['candidate_created'] is False


def test_auto_cross_adjusts_center_but_keeps_missing_quadrant_unconfirmed() -> None:
    cloud, _ = rectangle_cloud()
    missing = cloud[~((cloud[:, 0] > 0) & (cloud[:, 1] > 0))]
    result = propose_mirror_cross(missing)
    adjustment = result['suggested_adjustment']
    initial = result['initial_cross']

    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert len(result['quadrant_counts']) == len(result['quadrant_similarity']) == 4
    assert np.linalg.norm(adjustment['translation']) > .1
    assert np.asarray(result['cross']['origin']) == pytest.approx(
        np.asarray(initial['origin']) + np.asarray(adjustment['translation']))
    assert '?' in result['question']
    assert result['candidate_created'] is False


def test_explicit_cross_is_not_silently_moved_and_exclusions_protect_asymmetry() -> None:
    cloud, _ = rectangle_cloud()
    anomaly = np.array([[8., 1.4, .3], [8., 1.45, .3], [8., 1.5, .3]])
    cloud = np.vstack((cloud, anomaly))
    origin = [0., 0., 0.]
    result = propose_mirror_cross(cloud, cross_origin=origin, normal_u=[1, 0, 0], normal_v=[0, 1, 0],
                                  excluded_regions=[{'center': [8., 1.45, .3], 'radius': .2}])
    assert result['cross']['origin'] == pytest.approx(origin)
    assert result['protected_count'] == len(anomaly)
    assert min(result['quadrant_similarity']) > .95


def test_nonorthogonal_cross_planes_are_rejected() -> None:
    cloud, _ = rectangle_cloud()
    with pytest.raises(ValueError):
        propose_mirror_cross(cloud, cross_origin=[0, 0, 0], normal_u=[1, 0, 0], normal_v=[1, 1, 0])


def test_cross_comparison_does_not_alias_an_ordered_large_scan() -> None:
    cloud, _ = rectangle_cloud()
    ordered = np.tile(cloud, (13, 1))[:6397]
    result = propose_mirror_cross(ordered, cross_origin=[0, 0, 0], normal_u=[1, 0, 0], normal_v=[0, 1, 0])
    assert result['status'] == 'REVIEW_REQUIRED'
    assert min(result['quadrant_counts']) > 1000
    assert min(result['quadrant_similarity']) > .95


def test_points_near_axes_do_not_match_themselves_across_quadrants() -> None:
    # Each quadrant occupies a different height range, so no reflected point
    # has a counterpart there even though its own reflection is very close.
    points = np.array([[sx * .001, sy * .001, 10 * q + z]
                       for q, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1)))
                       for z in range(8)], dtype=float)
    result = propose_mirror_cross(points, cross_origin=[0, 0, 0],
                                  normal_u=[1, 0, 0], normal_v=[0, 1, 0])
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['quadrant_similarity'] == pytest.approx([0, 0, 0, 0])
