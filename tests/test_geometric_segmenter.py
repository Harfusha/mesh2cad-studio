"""Tests for deterministic geometric multi-primitive point cloud segmenter."""
from __future__ import annotations

import math
import inspect
import textwrap
import types
import numpy as np
import pytest

from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter

pytestmark = pytest.mark.unit


def test_geometric_segmenter_empty():
    seg = GeometricPointSegmenter()
    res = seg.segment(np.empty((0, 3)))
    assert res["point_count"] == 0
    assert len(res["labels"]) == 0
    assert res["primitives_count"] == 0


def test_geometric_segmenter_plane_and_cylinder():
    # Generate synthetic plane (z=0, 100 points)
    np.random.seed(42)
    x = np.random.uniform(-50, 50, 150)
    y = np.random.uniform(-50, 50, 150)
    z = np.zeros(150)
    plane_pts = np.column_stack([x, y, z])

    # Generate synthetic cylinder (radius=10, center=(0,0), height 0 to 40, 100 points)
    theta = np.random.uniform(0, 2 * math.pi, 100)
    cyl_x = 10.0 * np.cos(theta)
    cyl_y = 10.0 * np.sin(theta)
    cyl_z = np.random.uniform(0, 40, 100)
    cyl_pts = np.column_stack([cyl_x, cyl_y, cyl_z])

    pts = np.vstack([plane_pts, cyl_pts])
    seg = GeometricPointSegmenter(distance_threshold_mm=0.5, min_inliers=20)
    res = seg.segment(pts)

    assert res["point_count"] == 250
    assert res["primitives_count"] >= 2
    types = [p["type"] for p in res["primitives"]]
    assert "PLANE" in types
    assert "CYLINDER" in types
    assert res["confidence"] > 0.5


def test_geometric_segmenter_validation_errors():
    seg = GeometricPointSegmenter()
    with pytest.raises(ValueError, match="POINTS_MUST_HAVE_SHAPE_N_BY_3"):
        seg.segment(np.array([1.0, 2.0]))
    with pytest.raises(ValueError, match="NONFINITE_COORDINATES_IN_POINT_CLOUD"):
        seg.segment(np.array([[1.0, 2.0, np.nan]]))


def test_geometric_segmenter_is_repeatable_without_global_rng_state():
    source_rng = np.random.default_rng(731)
    x_y = source_rng.uniform(-10.0, 10.0, (500, 2))
    z = 0.01 * np.sum(x_y**2, axis=1) + source_rng.normal(0.0, 0.01, len(x_y))
    points = np.column_stack([x_y, z])

    segmenter = GeometricPointSegmenter(distance_threshold_mm=0.03, min_inliers=15)
    np.random.seed(123)
    expected_global_random = np.random.random()
    np.random.seed(123)
    first = segmenter.segment(points)
    observed_global_random = np.random.random()
    second = segmenter.segment(points)

    assert first["primitives"] == second["primitives"]
    assert observed_global_random == expected_global_random


def test_plane_ransac_scalar_cross_preserves_numpy_results_and_rng():
    import scan2cad_recovery.geometric_segmenter as module

    source = textwrap.dedent(inspect.getsource(GeometricPointSegmenter._fit_plane_ransac))
    start = source.index("norm = np.array(\n")
    end = source.index("\n        norm_len =", start)
    namespace = dict(vars(module))
    exec(compile(source[:start] + "norm = np.cross(v1, v2)" + source[end:], module.__file__, "exec"), namespace)
    baseline = namespace["_fit_plane_ransac"]
    generator = np.random.default_rng(20261202)
    planar = generator.normal(size=(500, 3))
    planar[:, 2] *= 0.02
    cases = [planar, generator.normal(size=(300, 3)), np.zeros((50, 3)), np.column_stack([np.arange(30), np.zeros((30, 2))])]
    segmenter = GeometricPointSegmenter(distance_threshold_mm=0.03, min_inliers=15)
    for points in cases:
        for seed in range(5):
            old_rng, new_rng = np.random.default_rng(seed), np.random.default_rng(seed)
            expected = baseline(segmenter, points, old_rng)
            actual = segmenter._fit_plane_ransac(points, new_rng)
            assert all(np.array_equal(a, b) for a, b in zip(expected, actual))
            assert old_rng.bit_generator.state == new_rng.bit_generator.state
    current = segmenter.segment(planar)
    segmenter._fit_plane_ransac = types.MethodType(baseline, segmenter)
    assert segmenter.segment(planar) == current


@pytest.mark.parametrize("kind", ["plane"])
def test_ransac_deferred_indices_match_previous_selection_and_rng(kind):
    import scan2cad_recovery.geometric_segmenter as module

    method = getattr(GeometricPointSegmenter, f"_fit_{kind}_ransac")
    source = textwrap.dedent(inspect.getsource(method))
    indent = "        " if kind == "plane" else "            "
    distances = "dists" if kind == "plane" else "dists_2d"
    current = (f"mask = {distances} <= self.distance_threshold\n"
               f"{indent}if np.count_nonzero(mask) > len(best_inliers):\n"
               f"{indent}    best_inliers = np.flatnonzero(mask)")
    previous = (f"inliers = np.where({distances} <= self.distance_threshold)[0]\n"
                f"{indent}if len(inliers) > len(best_inliers):\n"
                f"{indent}    best_inliers = inliers")
    assert source.count(current) == 1
    namespace = dict(vars(module))
    exec(compile(source.replace(current, previous), module.__file__, "exec"), namespace)
    baseline = namespace[f"_fit_{kind}_ransac"]
    rng = np.random.default_rng(970)
    angles = np.linspace(0, 2 * np.pi, 500, endpoint=False)
    cylinder = np.column_stack((10 * np.cos(angles), 10 * np.sin(angles), rng.uniform(-5, 5, len(angles))))
    cases = [cylinder, rng.normal(size=(500, 3)), np.zeros((50, 3)), np.tile(cylinder[:5], (50, 1))]
    for threshold in (0.0, 0.05, 100.0):
        segmenter = GeometricPointSegmenter(distance_threshold_mm=threshold)
        for points in cases:
            for seed in range(5):
                old_rng, new_rng = np.random.default_rng(seed), np.random.default_rng(seed)
                expected, actual = baseline(segmenter, points, old_rng), method(segmenter, points, new_rng)
                assert np.array_equal(expected[0], actual[0])
                if kind == "plane":
                    assert np.array_equal(expected[1], actual[1])
                else:
                    assert expected[1] == actual[1]
                assert old_rng.bit_generator.state == new_rng.bit_generator.state
