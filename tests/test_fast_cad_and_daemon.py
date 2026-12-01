"""Tests for fast CAD parallel engine and warm daemon worker."""
from __future__ import annotations

import cadquery as cq
import numpy as np
import pytest

from scan2cad_recovery.fast_cad_engine import (
    aabb_intersects,
    build_compound_features_fast,
    make_box_primitive,
)
from scan2cad_recovery.daemon_worker import WarmDaemonWorker

pytestmark = pytest.mark.unit


def test_aabb_intersection_logic():
    box1 = (0.0, 0.0, 0.0, 10.0, 10.0, 10.0)
    box2 = (5.0, 5.0, 5.0, 15.0, 15.0, 15.0)  # Overlapping
    box3 = (20.0, 20.0, 20.0, 30.0, 30.0, 30.0)  # Disjoint

    assert aabb_intersects(box1, box2) is True
    assert aabb_intersects(box1, box3) is False


def test_build_compound_features_fast_with_pruning():
    base = make_box_primitive(100.0, 100.0, 20.0)  # Box [-50, 50] x [-50, 50] x [0, 20]
    init_vol = base.Volume()

    tools = [
        # Inside cut: cylinder at (0, 0)
        {"type": "CYLINDER", "radius": 10.0, "height": 30.0, "origin": [0.0, 0.0, -5.0]},
        # Outside tool far away at (200, 200) -> should be pruned!
        {"type": "CYLINDER", "radius": 5.0, "height": 30.0, "origin": [200.0, 200.0, -5.0]},
    ]

    res = build_compound_features_fast(base, tools, prune_non_intersecting=True)
    assert res["valid"] is True
    assert res["applied_count"] == 1
    assert res["pruned_count"] == 1
    assert res["final_volume_mm3"] < init_vol
    expected_vol = init_vol - np.pi * (10.0**2) * 20.0
    assert res["final_volume_mm3"] == pytest.approx(expected_vol, rel=1e-3)


def test_warm_daemon_worker_classification():
    worker = WarmDaemonWorker(worker_id="test-daemon-01")

    # Generate synthetic shaft points
    rng = np.random.default_rng(101)
    x = rng.uniform(0, 100, size=500)
    theta = rng.uniform(0, 2 * np.pi, size=500)
    pts = np.column_stack([x, 15.0 * np.cos(theta), 15.0 * np.sin(theta)])

    job = {"type": "CLASSIFY", "points": pts.tolist()}
    res = worker.handle_job(job)

    assert res["status"] == "SUCCESS"
    assert res["worker_id"] == "test-daemon-01"
    assert res["job_type"] == "CLASSIFY"
    assert res["result"]["predicted_family"] == "STEPPED_ROTARY_SHAFT"
    assert res["elapsed_ms"] < 500.0  # Warm execution is fast
    assert worker.jobs_processed == 1


def test_warm_daemon_worker_standardize():
    worker = WarmDaemonWorker(worker_id="test-daemon-02")
    job = {
        "type": "STANDARDIZE",
        "family": "PLATE_FOUR_HOLES",
        "parameters": {"hole_diameter": 8.85, "thickness": 9.88},
    }
    res = worker.handle_job(job)
    assert res["status"] == "SUCCESS"
    assert res["result"]["standardized_parameters"]["hole_diameter"] == 9.0  # ISO 273 M8 medium
    assert res["result"]["standardized_parameters"]["thickness"] == 10.0  # EN 10051 stock plate
    assert worker.jobs_processed == 1


def test_failed_feature_is_not_valid_success():
    base = make_box_primitive(20., 20., 20.)
    result = build_compound_features_fast(base, [{"id": "missing", "type": "UNKNOWN"}])
    assert result["geometry_valid"] is True
    assert result["valid"] is False
    assert result["failed_count"] == 1
    assert result["feature_results"][0]["status"] == "FAILED"
