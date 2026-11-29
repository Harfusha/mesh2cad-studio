from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.rust_geometry import farthest_point_sample_indices_rust

pytestmark = pytest.mark.unit


def _python_indices(points: np.ndarray, count: int) -> np.ndarray:
    center = np.mean(points, axis=0)
    nearest_sq = np.einsum("ij,ij->i", points - center, points - center)
    selected = np.empty(count, dtype=np.int64)
    current = int(np.argmax(nearest_sq))
    for index in range(count):
        selected[index] = current
        delta = points - points[current]
        nearest_sq = np.minimum(nearest_sq, np.einsum("ij,ij->i", delta, delta))
        current = int(np.argmax(nearest_sq))
    return selected


@pytest.mark.parametrize("count", [1, 7, 1200])
def test_rust_farthest_point_indices_match_numpy_selection(count):
    rng = np.random.default_rng(412)
    points = rng.normal(size=(2400, 3))
    expected = _python_indices(points, count)

    actual = farthest_point_sample_indices_rust(points, count)

    assert actual is not None
    np.testing.assert_array_equal(actual, expected)


def test_rust_farthest_point_indices_keep_first_tie_and_repeat_degenerate_point():
    points = np.zeros((4, 3), dtype=np.float64)

    actual = farthest_point_sample_indices_rust(points, 7)

    assert actual is not None
    np.testing.assert_array_equal(actual, np.zeros(7, dtype=np.int64))


def test_registration_sampler_keeps_numpy_fallback(monkeypatch):
    import scan2cad_recovery.multiscan_registration as registration

    points = np.random.default_rng(31).normal(size=(25, 3))
    monkeypatch.setattr(
        registration, "farthest_point_sample_indices_rust", lambda *_: None
    )

    actual = registration._farthest_point_sample(points, 9)

    np.testing.assert_array_equal(actual, points[_python_indices(points, 9)])


@pytest.mark.parametrize(
    ("points", "count"),
    [
        (np.zeros((0, 3)), 1),
        (np.zeros((4, 2)), 1),
        (np.array([[0.0, 0.0, np.nan]]), 1),
        (np.zeros((4, 3)), 0),
    ],
)
def test_rust_farthest_point_indices_reject_invalid_inputs(points, count):
    assert farthest_point_sample_indices_rust(points, count) is None
