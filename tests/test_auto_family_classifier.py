"""Unit tests for autonomous zero-shot mechanical family classifier."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.auto_family_classifier import classify_scan_geometry

pytestmark = pytest.mark.unit


def _synth_shaft(n: int = 1200) -> np.ndarray:
    """Stepped shaft elongated along X with 2 radial steps."""
    rng = np.random.default_rng(101)
    pts = []
    # Step 1: length 50, radius 10
    n1 = n // 2
    x1 = rng.uniform(0, 50, size=n1)
    t1 = rng.uniform(0, 2 * math.pi, size=n1)
    pts.append(np.column_stack([x1, 10.0 * np.cos(t1), 10.0 * np.sin(t1)]))
    # Step 2: length 40, radius 18
    n2 = n - n1
    x2 = rng.uniform(50, 90, size=n2)
    t2 = rng.uniform(0, 2 * math.pi, size=n2)
    pts.append(np.column_stack([x2, 18.0 * np.cos(t2), 18.0 * np.sin(t2)]))
    return np.vstack(pts)


def _synth_flange(n: int = 1500) -> np.ndarray:
    """Circular flange disk: D_outer = 100, D_bore = 30, thickness = 12."""
    rng = np.random.default_rng(102)
    pts = []
    # Annular planar faces at z = 0 and z = 12
    for z in (0.0, 12.0):
        n_face = n // 3
        r = np.sqrt(rng.uniform(15.0**2, 50.0**2, size=n_face))
        theta = rng.uniform(0, 2 * math.pi, size=n_face)
        pts.append(np.column_stack([r * np.cos(theta), r * np.sin(theta), np.full(n_face, z)]))
    # Outer cylinder
    n_cyl = n - 2 * (n // 3)
    theta_c = rng.uniform(0, 2 * math.pi, size=n_cyl)
    z_c = rng.uniform(0, 12.0, size=n_cyl)
    pts.append(np.column_stack([50.0 * np.cos(theta_c), 50.0 * np.sin(theta_c), z_c]))
    return np.vstack(pts)


def _synth_plate(n: int = 1000) -> np.ndarray:
    """Flat plate 100x60x5."""
    rng = np.random.default_rng(103)
    x = rng.uniform(0, 100, size=n)
    y = rng.uniform(0, 60, size=n)
    z = rng.uniform(0, 5, size=n)
    return np.column_stack([x, y, z])


def _synth_l_bracket(n: int = 1200) -> np.ndarray:
    """L-bracket with arm_x = 60, arm_z = 50, width = 30, thickness = 6."""
    rng = np.random.default_rng(104)
    pts = []
    # Arm X: x in [0, 60], z in [0, 6], y in [0, 30]
    n1 = n // 2
    pts.append(np.column_stack([
        rng.uniform(0, 60, size=n1),
        rng.uniform(0, 30, size=n1),
        rng.uniform(0, 6, size=n1),
    ]))
    # Arm Z: x in [0, 6], z in [6, 50], y in [0, 30]
    n2 = n - n1
    pts.append(np.column_stack([
        rng.uniform(0, 6, size=n2),
        rng.uniform(0, 30, size=n2),
        rng.uniform(6, 50, size=n2),
    ]))
    return np.vstack(pts)


def test_classify_stepped_shaft():
    pts = _synth_shaft()
    res = classify_scan_geometry(pts)
    assert res["status"] == "CLASSIFIED"
    assert res["predicted_family"] == "STEPPED_ROTARY_SHAFT"
    assert res["confidence"] > 0.60
    assert "stupňovité přechody" in res["rationale"]


def test_classify_circular_flange():
    pts = _synth_flange()
    res = classify_scan_geometry(pts)
    assert res["status"] == "CLASSIFIED"
    assert res["predicted_family"] == "CIRCULAR_FLANGE_BOLT_CIRCLE"
    assert res["confidence"] > 0.60


def test_classify_flat_plate():
    pts = _synth_plate()
    res = classify_scan_geometry(pts)
    assert res["status"] == "CLASSIFIED"
    assert res["predicted_family"] == "PLATE_FOUR_HOLES"
    assert res["confidence"] > 0.60


def test_classify_l_bracket():
    pts = _synth_l_bracket()
    res = classify_scan_geometry(pts)
    assert res["status"] == "CLASSIFIED"
    assert res["predicted_family"] == "ANGLE_BRACKET_L"
    assert res["confidence"] > 0.50


def test_classify_invalid_inputs():
    with pytest.raises(ValueError, match="POINTS_MUST_BE_AT_LEAST_30"):
        classify_scan_geometry(np.zeros((10, 3)))

    bad = np.ones((50, 3))
    bad[5, 1] = np.nan
    with pytest.raises(ValueError, match="NONFINITE_COORDINATES"):
        classify_scan_geometry(bad)
