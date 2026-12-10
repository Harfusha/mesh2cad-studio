from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.reconstruction import geometric_evidence

pytestmark = pytest.mark.unit


def test_indexed_transition_contacts_match_scalar_order_and_counts() -> None:
    rng = np.random.default_rng(42)
    for _ in range(100):
        count = 80
        adjacency = rng.integers(-1, count + 1, size=(500, 2))
        supports = {i: int(rng.integers(0, 12)) for i in range(count) if rng.random() < 0.6}
        transition = set(map(int, rng.choice(count, size=20, replace=False)))
        expected: dict[int, int] = {}
        for left, right in adjacency:
            left, right = int(left), int(right)
            if left in transition and right in supports:
                support = supports[right]
            elif right in transition and left in supports:
                support = supports[left]
            else:
                continue
            expected[support] = expected.get(support, 0) + 1
        index = geometric_evidence._transition_contact_index(count, adjacency, supports)
        actual = geometric_evidence._indexed_transition_contacts(count, transition, index)
        assert list(actual.items()) == list(expected.items())


def test_indexed_transition_contacts_with_empty_input() -> None:
    index = geometric_evidence._transition_contact_index(3, np.empty((0, 2), dtype=np.int64), {})
    assert geometric_evidence._indexed_transition_contacts(3, set(), index) == {}
