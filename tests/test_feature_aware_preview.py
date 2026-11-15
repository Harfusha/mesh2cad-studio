"""Tests for feature-aware preview LOD preserving small holes and thin walls (S2C-324 / T3-21)."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.viewer_preview import (
    sample_point_cloud_feature_aware,
    sample_mesh_for_viewer,
)
pytestmark = pytest.mark.unit


@pytest.fixture
def plate_with_hole_and_thin_wall() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fixture with a 100x100mm plate, a small 2mm radius hole, and a 0.5mm thin wall."""
    rng = np.random.default_rng(123)
    # 1. Main plate surface: 10,000 points
    n_plate = 10_000
    px = rng.uniform(-50, 50, n_plate)
    py = rng.uniform(-50, 50, n_plate)
    pz = rng.uniform(0, 5, n_plate)

    # Exclude points inside 2mm hole
    r_sq = px**2 + py**2
    valid_plate = r_sq >= 4.0
    plate_pts = np.column_stack([px[valid_plate], py[valid_plate], pz[valid_plate]])

    # 2. Hole rim points (small hole r=2mm): 250 points
    theta = np.linspace(0, 2 * np.pi, 250, endpoint=False)
    hx = 2.0 * np.cos(theta)
    hy = 2.0 * np.sin(theta)
    hz = rng.uniform(0, 5, 250)
    hole_pts = np.column_stack([hx, hy, hz])

    # 3. Thin wall (0.5mm thick, 10mm high): 250 points
    wx = rng.uniform(-20, 20, 250)
    wy = rng.uniform(25.0, 25.5, 250)
    wz = rng.uniform(5.0, 15.0, 250)
    thin_wall_pts = np.column_stack([wx, wy, wz])

    all_pts = np.vstack([plate_pts, hole_pts, thin_wall_pts])
    return all_pts, hole_pts, thin_wall_pts


def test_feature_aware_lod_preserves_hole_and_thin_wall(plate_with_hole_and_thin_wall):
    """Verify that decimation to 1,000 points retains hole rim and thin wall points."""
    all_pts, hole_pts, thin_wall_pts = plate_with_hole_and_thin_wall
    total_pts = len(all_pts)

    res = sample_point_cloud_feature_aware(all_pts, max_points=1000, feature_fraction=0.35)
    sampled = np.asarray(res["display_points"])

    assert res["display_point_count"] == 1000
    assert res["sampling_method"] == "FEATURE_AWARE_LOD"
    assert res["feature_points_preserved"] > 0

    # Bounds must be strictly preserved via coordinate extrema
    assert np.allclose(sampled.min(axis=0), all_pts.min(axis=0), atol=1e-4)
    assert np.allclose(sampled.max(axis=0), all_pts.max(axis=0), atol=1e-4)

    # Check retention of small hole rim points (within 0.1mm of r=2.0, z in [0, 5])
    rad = np.sqrt(sampled[:, 0]**2 + sampled[:, 1]**2)
    hole_detected = np.sum((rad >= 1.8) & (rad <= 2.2) & (sampled[:, 2] <= 5.0))
    # Feature-aware sampling should capture substantial hole rim points
    assert hole_detected >= 20, f"Expected >= 20 hole points, found {hole_detected}"

    # Check retention of thin wall points (y in [25.0, 25.5], z > 5.0)
    wall_detected = np.sum((sampled[:, 1] >= 24.9) & (sampled[:, 1] <= 25.6) & (sampled[:, 2] > 5.0))
    assert wall_detected >= 15, f"Expected >= 15 thin wall points, found {wall_detected}"


def test_reference_detail_viewport_roi(plate_with_hole_and_thin_wall):
    """Verify that specifying an ROI focuses high point density into that viewport."""
    all_pts, hole_pts, _ = plate_with_hole_and_thin_wall

    roi = {"min": [-4.0, -4.0, -1.0], "max": [4.0, 4.0, 6.0]}
    res = sample_point_cloud_feature_aware(all_pts, max_points=500, roi_box=roi)
    sampled = np.asarray(res["display_points"])

    assert res["roi_applied"] is True
    assert res["roi_points_preserved"] > 0

    # Points inside ROI should make up a large fraction of the budget
    in_roi = np.all((sampled >= roi["min"]) & (sampled <= roi["max"]), axis=1)
    roi_sampled_count = np.sum(in_roi)
    assert roi_sampled_count >= 100, f"Expected >= 100 points in ROI viewport, got {roi_sampled_count}"


def test_feature_aware_sampling_scale_invariance():
    """Verify that feature-aware sampling is invariant to geometric scale."""
    rng = np.random.default_rng(99)
    pts = rng.uniform(-10, 10, (2000, 3))
    # Add hole
    theta = np.linspace(0, 2 * np.pi, 100, endpoint=False)
    pts = np.vstack([pts, np.column_stack([np.cos(theta), np.sin(theta), np.zeros(100)])])

    res1 = sample_point_cloud_feature_aware(pts, max_points=300, seed=42)
    res2 = sample_point_cloud_feature_aware(pts * 2.5, max_points=300, seed=42)

    p1 = np.asarray(res1["display_points"])
    p2 = np.asarray(res2["display_points"])
    assert np.allclose(p1 * 2.5, p2, atol=1e-4)


def test_mesh_feature_aware_sampling():
    """Verify that mesh preview sampling includes feature-aware weighting."""
    # Create simple mesh
    verts = np.array([
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0],
        [10.0, 10.0, 0.0],
        [0.0, 10.0, 0.0],
        [0.1, 0.1, 0.0],
    ])
    faces = np.array([
        [0, 1, 4],
        [1, 2, 4],
        [2, 3, 4],
        [3, 0, 4],
    ])
    res = sample_mesh_for_viewer(verts, faces, seed=123, max_display_faces=4, max_display_points=50)
    assert res["display_sampling"] == "FEATURE_AWARE_TRIANGLE_SAMPLE"
    assert len(res["display_points"]) == 50
    assert len(res["display_faces"]) == 4
