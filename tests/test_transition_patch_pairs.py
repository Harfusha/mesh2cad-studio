from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.reconstruction import geometric_evidence

pytestmark = pytest.mark.unit


def test_transition_pairs_preserve_thresholds_order_and_deduplication():
    supports = [{"face_indices": np.array(indices)} for indices in ([0, 1], [2], [3, 4], [5])]
    adjacency = np.array([[0, 2], [2, 0], [2, 3], [0, 5], [3, 5], [0, 1], [0, 6]])
    angles = np.array([1.0, 35.0, 35.000001, 0.999999, 12.0, 10.0, 10.0])
    result = geometric_evidence._transition_patch_pairs(7, adjacency, angles, supports)
    np.testing.assert_array_equal(result, [[0, 1], [2, 3]])


def test_transition_pairs_empty_when_no_valid_edges():
    supports = [{"face_indices": np.array([0, 1])}, {"face_indices": np.array([2, 3])}]
    result = geometric_evidence._transition_patch_pairs(
        4, np.array([[0, 2], [0, 1]]), np.array([0.99, 10.0]), supports
    )
    assert result.shape == (0, 2)


def test_transition_pairs_match_scalar_for_random_graphs():
    rng = np.random.default_rng(42)
    for _ in range(50):
        labels = rng.integers(-1, 8, size=80)
        supports = [{"face_indices": np.flatnonzero(labels == label)} for label in range(8)]
        adjacency = rng.integers(-1, 81, size=(500, 2))
        angles = rng.choice([0.0, 1.0, 2.0, 35.0, 36.0, np.nan], size=500)
        mapping = {int(face): index for index, support in enumerate(supports) for face in support["face_indices"]}
        expected = set()
        for (left, right), angle in zip(adjacency, angles):
            a, b = mapping.get(int(left)), mapping.get(int(right))
            if a is not None and b is not None and a != b and 1.0 <= angle <= 35.0:
                expected.add(tuple(sorted((a, b))))
        actual = geometric_evidence._transition_patch_pairs(80, adjacency, angles, supports)
        assert actual.tolist() == [list(pair) for pair in sorted(expected)]
