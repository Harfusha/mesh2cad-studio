"""Tests for neural_point_segmenter (Pillar 22)."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.neural_point_segmenter import (
    NeuralPointSegmenter,
    segment_point_cloud,
)

pytestmark = pytest.mark.unit


def _make_plane(n: int = 100) -> np.ndarray:
    rng = np.random.default_rng(42)
    x = rng.uniform(-10, 10, n)
    y = rng.uniform(-10, 10, n)
    z = np.zeros(n)
    return np.stack([x, y, z], axis=1).astype(np.float32)


def _make_cylinder(n: int = 150) -> np.ndarray:
    rng = np.random.default_rng(43)
    theta = rng.uniform(0, 2 * math.pi, n)
    z = rng.uniform(-20, 20, n)
    r = 10.0
    return np.stack([r * np.cos(theta), r * np.sin(theta), z], axis=1).astype(np.float32)


def test_segmenter_empty():
    seg = NeuralPointSegmenter()
    res = seg.segment(np.empty((0, 3), dtype=np.float32))
    assert len(res["labels"]) == 0
    assert len(res["class_names"]) == 0
    assert res["point_count"] == 0


def test_nonempty_segmentation_fails_closed_without_weights():
    with pytest.raises(RuntimeError, match="NEURAL_MODEL_WEIGHTS_UNAVAILABLE"):
        segment_point_cloud(_make_plane(120))


def test_segmenter_cylinder():
    with pytest.raises(RuntimeError, match="NEURAL_MODEL_WEIGHTS_UNAVAILABLE"):
        segment_point_cloud(_make_cylinder(120))


def test_segmenter_hybrid_part():
    plane = _make_plane(60)
    cyl = _make_cylinder(60)
    combined = np.vstack([plane, cyl])
    with pytest.raises(RuntimeError, match="NEURAL_MODEL_WEIGHTS_UNAVAILABLE"):
        segment_point_cloud(combined)


def test_segmenter_geometric_fallback():
    from scan2cad_recovery.neural_point_segmenter import segment_point_cloud_geometric
    plane = _make_plane(60)
    cyl = _make_cylinder(60)
    combined = np.vstack([plane, cyl])
    res = segment_point_cloud_geometric(combined)
    assert res["method"] == "DETERMINISTIC_GEOMETRIC_RANSAC"
    assert res["point_count"] == 120
    assert res["primitives_count"] >= 1
