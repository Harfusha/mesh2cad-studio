from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from scan2cad_recovery.reconstruction import geometric_evidence

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value_dtype", [np.float32, np.float64, np.int64])
@pytest.mark.parametrize("weight_dtype", [np.float32, np.float64, np.int64])
def test_transition_weighted_average_matches_numpy_exactly(
    value_dtype: Any,
    weight_dtype: Any,
) -> None:
    rng = np.random.default_rng(42)
    for size in (2, 3, 17, 257):
        for _ in range(10):
            values = rng.integers(-1000, 1000, size=(size, 3)).astype(value_dtype)
            weights = rng.integers(1, 100, size=size).astype(weight_dtype)
            expected = np.average(values, axis=0, weights=weights)
            actual = geometric_evidence._weighted_transition_average(values, weights)
            assert actual.dtype == expected.dtype
            np.testing.assert_array_equal(actual.view(np.uint8), expected.view(np.uint8))


def test_transition_weighted_average_rejects_zero_sum() -> None:
    with pytest.raises(ZeroDivisionError, match="Weights sum to zero"):
        geometric_evidence._weighted_transition_average(np.ones((2, 3)), np.zeros(2))


def test_transition_weighted_average_matches_numpy_for_strided_and_extreme_values() -> None:
    values = np.array([[1e100, -0.0, -1e-100], [-1e100, 0.0, 1e-100],
                       [3.0, -0.0, 5.0], [-4.0, 0.0, -6.0]])[::-1]
    weights = np.array([1e-200, 1.0, 3.0, 1e-100])[::-1]
    expected = np.average(values, axis=0, weights=weights)
    actual = geometric_evidence._weighted_transition_average(values, weights)
    np.testing.assert_array_equal(actual.view(np.uint8), expected.view(np.uint8))
