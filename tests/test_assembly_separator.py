"""Tests for assembly_separator (Pillar 29)."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.assembly_separator import (
    AssemblySeparator,
    segment_assembly_scan,
)

pytestmark = pytest.mark.unit


def _make_sphere(center: tuple[float, float, float], radius: float = 10.0, n: int = 50) -> np.ndarray:
    rng = np.random.default_rng(42)
    phi = rng.uniform(0, 2 * math.pi, n)
    costheta = rng.uniform(-1, 1, n)
    theta = np.arccos(costheta)
    x = radius * np.sin(theta) * np.cos(phi) + center[0]
    y = radius * np.sin(theta) * np.sin(phi) + center[1]
    z = radius * np.cos(theta) + center[2]
    return np.stack([x, y, z], axis=1).astype(np.float64)


def test_segment_assembly_two_disjoint_bodies():
    # Body 1 at (0, 0, 0), Body 2 at (100, 0, 0)
    b1 = _make_sphere((0.0, 0.0, 0.0), radius=5.0, n=60)
    b2 = _make_sphere((100.0, 0.0, 0.0), radius=5.0, n=60)
    combined = np.vstack([b1, b2])

    res = segment_assembly_scan(combined, cluster_tolerance_mm=5.0)
    assert res["status"] == "ASSEMBLY_SEGMENTED"
    assert res["body_count"] == 2
    assert res["bodies"][0]["point_count"] == 60
    assert res["bodies"][1]["point_count"] == 60
    assert "BODY_01" == res["bodies"][0]["body_id"]
    assert "BODY_02" == res["bodies"][1]["body_id"]


def test_segment_assembly_single_body():
    pts = _make_sphere((0.0, 0.0, 0.0), radius=5.0, n=50)
    res = segment_assembly_scan(pts, cluster_tolerance_mm=5.0)
    assert res["body_count"] == 1


def test_segment_assembly_empty():
    res = segment_assembly_scan(np.empty((0, 3)), cluster_tolerance_mm=2.0)
    assert res["status"] == "INSUFFICIENT_POINTS"
    assert res["body_count"] == 0


def test_segment_assembly_disconnected_points_distinguish_unknown_segmentation():
    # Finding 35: 40 isolated points 10 mm apart with cluster tolerance 1 mm
    # None of the isolated points meet min_body_points (30).
    pts = np.zeros((40, 3), dtype=np.float64)
    pts[:, 0] = np.arange(40) * 10.0  # 0, 10, 20, ... 390 mm
    res = segment_assembly_scan(pts, cluster_tolerance_mm=1.0, min_body_points=30)
    assert res["status"] == "SEGMENTATION_UNKNOWN"
    assert res["body_count"] == 0
    assert len(res["bodies"]) == 0
    assert (res["body_labels"] == -1).all()


def test_rust_connected_components_match_radius_partition_and_size_order():
    from scan2cad_recovery.rust_geometry import connected_components_fast

    points = np.array(
        [
            [-2.0, 0.0, 0.0],
            [-1.5, 0.0, 0.0],
            [-1.5, 0.0, 0.0],
            [10.0, 0.0, 0.0],
            [10.0, 0.5, 0.0],
            [30.0, 0.0, 0.0],
        ]
    )
    labels = connected_components_fast(points, 0.5, 2)
    if labels is None:
        pytest.skip("Native Rust connected-components symbol is not built")
    assert labels.tolist() == [0, 0, 0, 1, 1, -1]


def test_assembly_segmentation_retains_python_fallback(monkeypatch):
    from scan2cad_recovery import rust_geometry

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    points = np.vstack(
        [
            _make_sphere((0.0, 0.0, 0.0), radius=5.0, n=60),
            _make_sphere((100.0, 0.0, 0.0), radius=5.0, n=60),
        ]
    )
    result = AssemblySeparator(cluster_tolerance_mm=5.0).segment_assembly(points)
    assert result["body_count"] == 2
    assert [body["point_count"] for body in result["bodies"]] == [60, 60]

