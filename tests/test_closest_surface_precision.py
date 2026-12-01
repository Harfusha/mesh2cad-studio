from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery import scan_cleaning, triangle_distance

pytestmark = pytest.mark.unit


def test_cpu_fallback_preserves_small_triangle_interior_distance(monkeypatch):
    point = np.array(
        [[-0.05209958862559034, 0.05662648637578871, 0.026145473724910145]]
    )
    triangles = np.array(
        [
            [
                [-0.05209429934620857, 0.0559627003967762, 0.02662709914147854],
                [-0.05225279927253723, 0.056725699454545975, 0.025927899405360222],
                [-0.05231739953160286, 0.057381998747587204, 0.02661770023405552],
            ]
        ]
    )
    monkeypatch.setattr(
        scan_cleaning.rust_geometry, "point_triangle_distances_rust", lambda *_: None
    )
    distances, complete = scan_cleaning._closest_surface_distances(point, triangles)
    assert complete.tolist() == [True]
    assert distances[0] == pytest.approx(0.00012386179793275824, rel=0, abs=1e-15)


def test_batched_search_builds_one_tree_and_matches_unbatched(monkeypatch):
    rng = np.random.default_rng(42)
    triangles = rng.normal(size=(90, 3, 3))
    points = rng.normal(size=(130, 3))
    expected, expected_complete = scan_cleaning._closest_surface_distances(
        points, triangles
    )
    original = scan_cleaning.cKDTree
    builds = []

    def tree(*args, **kwargs):
        builds.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(scan_cleaning, "cKDTree", tree)
    actual, complete = scan_cleaning._closest_surface_distances(
        points, triangles, point_batch_size=64
    )
    assert len(builds) == 1
    np.testing.assert_array_equal(complete, expected_complete)
    np.testing.assert_array_equal(actual, expected)


@pytest.mark.parametrize("batch", [0, -1, True, 1.5])
def test_batched_search_rejects_invalid_batch_size(batch):
    with pytest.raises(ValueError, match="MESH_SAMPLING_BUDGET_INVALID"):
        scan_cleaning._closest_surface_distances(
            np.zeros((1, 3)), np.zeros((1, 3, 3)), point_batch_size=batch
        )


def test_vectorized_cpu_distances_match_scalar_for_scales_and_degenerate_faces():
    rng = np.random.default_rng(42)
    points = rng.normal(size=(500, 3))
    triangles = rng.normal(size=(500, 3, 3))
    scale = np.geomspace(1e-5, 1e5, len(points))
    points *= scale[:, None]
    triangles *= scale[:, None, None]
    triangles[:5, 1] = triangles[:5, 0]
    triangles[5:10, 2] = triangles[5:10, 0]
    expected = np.array(
        [
            triangle_distance.point_triangle_distance(p, t)
            for p, t in zip(points, triangles)
        ]
    )
    actual = triangle_distance.point_triangle_distances(points, triangles)
    np.testing.assert_allclose(actual, expected, rtol=1e-11, atol=1e-15)


def test_ambiguous_equality_is_not_certified_when_budget_ends(monkeypatch):
    monkeypatch.setattr(
        scan_cleaning.rust_geometry, "point_triangle_distances_rust", lambda *_: None
    )
    point = np.zeros((1, 3))
    triangles = np.repeat(np.array([[[1.0, 0.0, 0.0]] * 3]), 2, axis=0)
    distances, complete = scan_cleaning._closest_surface_distances(
        point, triangles, initial_neighbors=1, max_neighbors=1
    )
    np.testing.assert_array_equal(distances, [1.0])
    assert complete.tolist() == [False]


def test_large_absolute_coordinates_are_centered_before_search(monkeypatch):
    monkeypatch.setattr(
        scan_cleaning.rust_geometry, "point_triangle_distances_rust", lambda *_: None
    )
    point = np.array([[1e9, 0.0, 0.0]])
    centers = np.array(
        [[1e9 + 1.0, 0.0, 0.0], [1e9 + 1.0 + 2e-6, 0.0, 0.0], [1e9 + 2.0, 0.0, 0.0]]
    )
    triangles = np.repeat(centers[:, None, :], 3, axis=1)
    distances, complete = scan_cleaning._closest_surface_distances(
        point, triangles, initial_neighbors=2, max_neighbors=2
    )
    np.testing.assert_array_equal(distances, [1.0])
    assert complete.tolist() == [True]


def test_cpu_pair_distances_reject_unrepresentable_values():
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        with pytest.raises(ValueError, match="POINT_TRIANGLE_NUMERIC_RANGE"):
            triangle_distance.point_triangle_distances(
                np.array([[1e308, 1e308, 1e308]]), np.zeros((1, 3, 3))
            )


def test_segment_distance_avoids_rounding_back_into_large_global_coordinates():
    origin = np.array([1e9, 1e9, 1e9])
    point = origin + np.array([0.3, 0.8, 0.2])
    triangle = origin + np.array([[0.0, 0.0, 0.0], [1.0, 0.7, 0.3], [0.0, 0.0, 0.0]])
    expected = triangle_distance.point_triangle_distance(
        point - origin, triangle - origin
    )
    assert triangle_distance.point_triangle_distance(point, triangle) == pytest.approx(
        expected, rel=0, abs=1e-14
    )
    assert triangle_distance.point_triangle_distances(
        point[None, :], triangle[None, :, :]
    )[0] == pytest.approx(expected, rel=0, abs=1e-14)
    nondegenerate = origin + np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.7, 0.3], [0.0, 1.0, 0.0]]
    )
    expected_mesh = triangle_distance.point_triangle_distance(
        point - origin, nondegenerate - origin
    )
    distances, complete = scan_cleaning._closest_surface_distances(
        point[None, :], nondegenerate[None, :, :]
    )
    assert complete.tolist() == [True]
    assert distances[0] == pytest.approx(expected_mesh, rel=0, abs=1e-14)


def test_skinny_triangle_interior_is_not_treated_as_a_segment(monkeypatch):
    point = np.array([[0.8, 0.4e-9, 1e-12]])
    triangle = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1e-9, 0.0]]])
    monkeypatch.setattr(
        scan_cleaning.rust_geometry, "point_triangle_distances_rust", lambda *_: None
    )
    assert triangle_distance.point_triangle_distance(
        point[0], triangle[0]
    ) == pytest.approx(1e-12, rel=0, abs=1e-20)
    assert triangle_distance.point_triangle_distances(point, triangle)[
        0
    ] == pytest.approx(1e-12, rel=0, abs=1e-20)
    distances, complete = scan_cleaning._closest_surface_distances(point, triangle)
    assert complete.tolist() == [True]
    assert distances[0] == pytest.approx(1e-12, rel=0, abs=1e-20)
    monkeypatch.setattr(
        scan_cleaning.rust_geometry,
        "point_triangle_distances_rust",
        lambda *_: np.array([4.0000124999804687e-10]),
    )
    corrected, complete = scan_cleaning._closest_surface_distances(point, triangle)
    assert complete.tolist() == [True]
    assert corrected[0] == pytest.approx(1e-12, rel=0, abs=1e-20)


def test_skinny_triangle_with_actual_native_runtime():
    lib = scan_cleaning.rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_point_triangle_distances"):
        pytest.skip("candidate native ABI unavailable")
    point = np.array([[0.8, 0.4e-9, 1e-12]])
    triangle = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1e-9, 0.0]]])
    assert (
        scan_cleaning.rust_geometry.point_triangle_distances_rust(point, triangle)
        is not None
    )
    distances, complete = scan_cleaning._closest_surface_distances(point, triangle)
    assert complete.tolist() == [True]
    assert distances[0] == pytest.approx(1e-12, rel=0, abs=1e-20)
