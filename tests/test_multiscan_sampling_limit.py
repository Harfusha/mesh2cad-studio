"""Regression tests for the balanced multi-scan point limit."""

from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.multiscan_workflow import _balanced_multiscan_points

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("scan_count,limit", [(3, 5), (3, 1), (7, 10), (8, 15)])
def test_balanced_sampling_respects_limit_with_remainder(scan_count, limit):
    points = np.column_stack((np.arange(20, dtype=float), np.zeros((20, 2))))
    rows = [{"points": points + [0, index, 0]} for index in range(scan_count)]
    sampled, meta = _balanced_multiscan_points(
        rows, [np.eye(4)] * scan_count, max_points=limit, prefer_gpu=False
    )
    counts = meta["sampled_point_counts"]
    assert len(sampled) == limit == sum(counts)
    assert max(counts) - min(counts) <= 1


def test_balanced_sampling_redistributes_small_scan_quota():
    points = np.column_stack((np.arange(20, dtype=float), np.zeros((20, 2))))
    rows = [{"points": points[:2]}, {"points": points}, {"points": points}]
    sampled, meta = _balanced_multiscan_points(rows, [np.eye(4)] * 3, max_points=10, prefer_gpu=False)
    assert len(sampled) == 10
    assert meta["sampled_point_counts"] == [2, 4, 4]


def test_balanced_sampling_limit_with_numpy_fallback(monkeypatch):
    from scan2cad_recovery import multiscan_workflow

    monkeypatch.setattr(multiscan_workflow, "voxel_downsample_rust", lambda *_: None)
    rng = np.random.default_rng(20261204)
    rows = [{"points": rng.normal(size=(1_000, 3))} for _ in range(3)]
    sampled, meta = _balanced_multiscan_points(rows, [np.eye(4)] * 3, max_points=500, prefer_gpu=False)
    assert len(sampled) == 500
    assert meta["sampled_point_counts"] == [167, 167, 166]


def test_balanced_sampling_caps_all_small_remainders():
    points = np.column_stack((np.arange(5, dtype=float), np.zeros((5, 2))))
    for scan_count in range(2, 9):
        rows = [{"points": points} for _ in range(scan_count)]
        for limit in range(1, scan_count * 2 + 1):
            sampled, meta = _balanced_multiscan_points(
                rows, [np.eye(4)] * scan_count, max_points=limit, prefer_gpu=False
            )
            assert len(sampled) <= limit
            assert sum(meta["sampled_point_counts"]) == len(sampled)


@pytest.mark.slow
def test_seven_large_scans_respect_default_limit_and_are_repeatable():
    rng = np.random.default_rng(20261204)
    rows = [{"points": rng.normal(size=(70_000, 3)) + [index * 100, 0, 0]} for index in range(7)]
    transforms = [np.eye(4) for _ in rows]
    sampled, meta = _balanced_multiscan_points(rows, transforms, prefer_gpu=False)
    repeated, repeated_meta = _balanced_multiscan_points(rows, transforms, prefer_gpu=False)

    assert meta["input_point_counts"] == [70_000] * 7
    assert len(sampled) == 480_000 == sum(meta["sampled_point_counts"])
    assert sorted(meta["sampled_point_counts"]) == [68_571] * 4 + [68_572] * 3
    np.testing.assert_array_equal(sampled, repeated)
    assert meta == repeated_meta
