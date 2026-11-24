"""Tests for deterministic geometric multi-primitive point cloud segmenter."""
from __future__ import annotations

import math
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
