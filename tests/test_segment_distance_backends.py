import numpy as np
import pytest

from scan2cad_recovery import mesh_sections, rust_geometry

pytestmark = pytest.mark.unit


def test_small_2d_segment_distances_use_rust_when_available(monkeypatch):
    points = np.array([[1.0, 0.0], [3.0, 4.0], [10.0, 0.0]])
    segments = np.array(
        [
            [[0.0, 0.0], [2.0, 0.0]],
            [[3.0, 4.0], [3.0, 4.0]],
            [[9.0, 0.0], [9.0, 3.0]],
        ]
    )
    calls = []

    def rust_distances(query_points, query_segments):
        calls.append((query_points.copy(), query_segments.copy()))
        return np.array([0.0, 0.0, 1.0])

    monkeypatch.setattr(
        rust_geometry,
        "point_segment_distances_2d_rust",
        rust_distances,
        raising=False,
    )

    distances = mesh_sections._sampled_distances(points, segments, 9)

    np.testing.assert_array_equal(distances, [0.0, 0.0, 1.0])
    assert len(calls) == 1


def test_small_2d_segment_distances_check_budget_before_rust(monkeypatch):
    def unexpected_native(*args):
        raise AssertionError("over-budget input must fail before native dispatch")

    monkeypatch.setattr(
        rust_geometry,
        "point_segment_distances_2d_rust",
        unexpected_native,
        raising=False,
    )
    points = np.zeros((4, 2))
    segments = np.zeros((2, 2, 2))

    assert mesh_sections._sampled_distances(points, segments, 7) is None


def test_small_2d_segment_distances_fall_back_when_rust_is_unavailable(monkeypatch):
    monkeypatch.setattr(rust_geometry, "point_segment_distances_2d_rust", lambda *_: None)
    points = np.array([[1.0, 0.0], [3.0, 4.0], [10.0, 0.0]])
    segments = np.array(
        [
            [[0.0, 0.0], [2.0, 0.0]],
            [[3.0, 4.0], [3.0, 4.0]],
            [[9.0, 0.0], [9.0, 3.0]],
        ]
    )

    np.testing.assert_array_equal(
        mesh_sections._sampled_distances(points, segments, 9), [0.0, 0.0, 1.0]
    )


def test_rust_segment_wrapper_fails_closed_without_new_abi(monkeypatch):
    points = np.array([[1.0, 0.0]])
    segments = np.array([[[0.0, 0.0], [2.0, 0.0]]])
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: object())

    assert rust_geometry.point_segment_distances_2d_rust(points, segments) is None


