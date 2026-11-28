"""Tests for 2D sketch constraint regularization and CSG feature inversion."""

from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.cad_sketcher import (
    compile_sketch_to_cadquery,
    regularize_sketch_entities,
    slice_and_reconstruct_sketch,
)

pytestmark = pytest.mark.unit


def test_regularize_cardinal_lines():
    # Line slightly tilted (1.5 degrees off horizontal)
    raw_line = {
        "type": "LINE",
        "start": [0.0, 0.0],
        "end": [50.0, 1.3],  # angle ~1.49 deg
    }
    regularized = regularize_sketch_entities([raw_line], tolerance_angle_deg=3.0)
    assert len(regularized) == 1
    line = regularized[0]
    assert line.get("constraint") == "CARDINAL_SNAPPED"
    # Should be horizontal: dy == 0
    assert line["start"][1] == pytest.approx(line["end"][1], abs=1e-3)
    assert abs(line["direction"][1]) < 1e-3


def test_regularize_concentric_circles():
    # Two circles with centers slightly offset (0.15 mm apart)
    c1 = {"type": "CIRCLE", "center": [10.0, 10.0], "radius": 4.98}
    c2 = {"type": "CIRCLE", "center": [10.1, 10.05], "radius": 8.02}

    regularized = regularize_sketch_entities(
        [c1, c2], tolerance_dist_mm=0.3, snap_standards=True
    )
    circ1 = next(c for c in regularized if abs(c["radius"] - 5.0) < 0.1)
    circ2 = next(c for c in regularized if abs(c["radius"] - 8.0) < 0.1)

    # Concentric constraint applied: both centers identical
    assert circ1["center"] == circ2["center"]
    assert circ1.get("constraint") == "CONCENTRIC"
    assert circ2.get("constraint") == "CONCENTRIC"

    # Radius snapped to standard nominals (5.0 and 8.0 mm)
    assert circ1["radius"] == 5.0
    assert circ2["radius"] == 8.0


def test_regularize_line_endpoints_coincidence():
    # Two lines with a small gap (0.1 mm) at their vertex
    l1 = {"type": "LINE", "start": [0.0, 0.0], "end": [20.0, 0.0]}
    l2 = {"type": "LINE", "start": [20.1, 0.0], "end": [20.1, 20.0]}

    regularized = regularize_sketch_entities([l1, l2], tolerance_dist_mm=0.25)
    lines = [e for e in regularized if e["type"] == "LINE"]
    assert len(lines) == 2
    # End of l1 and start of l2 should be coincident
    assert lines[0]["end"] == lines[1]["start"]


def test_slice_and_reconstruct_sketch_end_to_end():
    # Synthetic box point cloud (30x30x20 mm)
    rng = np.random.default_rng(42)
    x = rng.uniform(-15, 15, 200)
    y = rng.uniform(-15, 15, 200)
    z = rng.uniform(-10, 10, 200)
    pts = np.column_stack([x, y, z])

    # Slice at XY plane (z=0)
    reconstructed = slice_and_reconstruct_sketch(
        pts,
        plane_point=(0.0, 0.0, 0.0),
        plane_normal=(0.0, 0.0, 1.0),
        depth_mm=8.0,
        regularize=True,
    )

    assert reconstructed["is_solid"] is True
    assert reconstructed["volume_mm3"] > 100.0
    assert len(reconstructed["step_bytes"]) > 500
    assert "result.polyline" in reconstructed["python_code"]
