"""Tests for neural_sdf_completer (Pillar 23)."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.neural_sdf_completer import (
    NeuralSDFCompleter,
    reconstruct_watertight_sdf,
)

pytestmark = pytest.mark.unit


def _make_hollow_box_with_hole(n: int = 300) -> np.ndarray:
    """Creates points on 5 faces of a cube (one face missing/hole)."""
    rng = np.random.default_rng(42)
    pts = []
    # 5 faces of [-10, 10]^3 box (top Z=+10 face omitted)
    for _ in range(n):
        face = rng.integers(0, 5)
        p = rng.uniform(-10, 10, 3)
        if face == 0:
            p[0] = -10.0
        elif face == 1:
            p[0] = 10.0
        elif face == 2:
            p[1] = -10.0
        elif face == 3:
            p[1] = 10.0
        elif face == 4:
            p[2] = -10.0
        pts.append(p)
    return np.array(pts, dtype=np.float64)


def test_sdf_reconstruct_basic():
    pts = _make_hollow_box_with_hole(200)
    res = reconstruct_watertight_sdf(pts, grid_resolution=16)
    assert res["status"] == "REVIEW_REQUIRED"
    assert res["review_reason"] == "INFERRED_SURFACE_UNVALIDATED"
    assert res["model_available"] is False
    assert res["vertex_count"] > 0
    assert res["face_count"] > 0
    assert res["volume_mm3"] is None or res["volume_mm3"] > 0.0
    assert res["surface_area_mm2"] > 0.0


def test_sdf_insufficient_points():
    with pytest.raises(ValueError, match="INSUFFICIENT_POINTS"):
        reconstruct_watertight_sdf(np.zeros((5, 3)))


def test_sdf_device_telemetry():
    pts = _make_hollow_box_with_hole(100)
    completer = NeuralSDFCompleter(grid_resolution=12)
    res = completer.reconstruct(pts)
    assert res["device"] == "cpu"


def test_sdf_rejects_nonfinite_input():
    points = _make_hollow_box_with_hole(30)
    points[0, 0] = np.nan
    with pytest.raises(ValueError, match="NONFINITE_COORDINATES_IN_POINT_CLOUD"):
        reconstruct_watertight_sdf(points)
