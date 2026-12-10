"""Tests for feature-aware preview LOD preserving small holes and thin walls (S2C-324 / T3-21)."""
from __future__ import annotations

import numpy as np
import pytest
import inspect

from scan2cad_recovery.viewer_preview import (
    sample_point_cloud_feature_aware,
    sample_mesh_for_viewer,
)
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("count,cpus,expected", [(2999, 8, 1), (3000, 8, 4), (5000, 2, 2), (5000, None, 1)])
def test_preview_parallel_neighbors_preserve_output(monkeypatch, count, cpus, expected):
    import scan2cad_recovery.viewer_preview as module

    rng = np.random.default_rng(42)
    points = rng.integers(-20, 21, size=(count, 3)).astype(np.float64)
    original = module.cKDTree
    observed = []

    class ObservedTree:
        def __init__(self, value):
            self.tree = original(value)

        def query(self, value, *, k, workers=1):
            if k == 15:
                observed.append(workers)
            return self.tree.query(value, k=k, workers=workers)

    monkeypatch.setattr(module, "cKDTree", ObservedTree)
    monkeypatch.setattr(module.os, "cpu_count", lambda: 1)
    reference = module.sample_point_cloud_feature_aware(points, max_points=500)
    monkeypatch.setattr(module.os, "cpu_count", lambda: cpus)
    result = module.sample_point_cloud_feature_aware(points, max_points=500)
    assert observed == [1, expected]
    assert result == reference


@pytest.mark.parametrize("count, roi, fraction, full", [
    (1000, None, 0.0, False),
    (30000, None, 0.35, False),
    (60000, {"min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5]}, 0.35, False),
    (60000, {"min": [-10, -10, -10], "max": [10, 10, 10]}, 0.35, True),
    (199999, None, 0.0, False),
    (200000, {"min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5]}, 0.35, False),
])
def test_feature_sampling_bulk_mask_matches_previous_selection(count, roi, fraction, full):
    import scan2cad_recovery.viewer_preview as module

    source = inspect.getsource(module.sample_point_cloud_feature_aware)
    current = ("available = np.ones(n, dtype=bool)\n"
               "        available[np.fromiter(selected_indices, dtype=np.intp)] = False\n"
               "        bulk_candidates = np.flatnonzero(available)\n"
               "        if len(bulk_candidates):")
    previous = ("bulk_candidates = sorted(list(set(range(n)) - selected_indices))\n"
                "        if bulk_candidates:")
    assert source.count(current) == 1
    namespace = dict(vars(module))
    exec(compile(source.replace(current, previous), module.__file__, "exec"), namespace)
    baseline = namespace["sample_point_cloud_feature_aware"]
    points = np.random.default_rng(42).normal(size=(count, 3))
    arguments = {"max_points": 300, "roi_box": roi, "feature_fraction": fraction, "full_fidelity_roi": full}
    assert module.sample_point_cloud_feature_aware(points, **arguments) == baseline(points, **arguments)


@pytest.mark.parametrize("count, extent, full", [
    (1000, 0.0, False),
    (10000, 0.5, False),
    (10000, 10.0, True),
    (60000, 0.5, False),
    (60000, 10.0, True),
])
def test_feature_sampling_roi_arrays_match_previous_selection(count, extent, full):
    import scan2cad_recovery.viewer_preview as module

    source = inspect.getsource(module.sample_point_cloud_feature_aware)
    replacements = {
        "roi_indices = np.empty(0, dtype=np.int64)": "roi_indices = set()",
        "roi_indices = np.flatnonzero(roi_mask)": "roi_indices = set(int(i) for i in np.flatnonzero(roi_mask))",
        (
            "if roi_mask is not None and roi_indices.size:\n"
            "                # The saved ROI indices still define the user-selected region.\n"
            "                roi_mask[strided] = True\n"
            "                eval_idx_map = np.flatnonzero(roi_mask).astype(np.int64, copy=False)"
        ): (
            "if roi_indices:\n"
            "                roi_arr = np.array(sorted(roi_indices), dtype=np.int64)\n"
            "                eval_idx_map = np.unique(np.concatenate([strided, roi_arr])).astype(np.int64)"
        ),
        "if roi_applied and roi_indices.size:": "if roi_applied and roi_indices:",
        "roi_candidates = roi_indices": "roi_candidates = sorted(list(roi_indices))",
    }
    for current, previous in replacements.items():
        assert source.count(current) == 1
        source = source.replace(current, previous)
    namespace = dict(vars(module))
    exec(compile(source, module.__file__, "exec"), namespace)
    baseline = namespace["sample_point_cloud_feature_aware"]
    points = np.random.default_rng(42).normal(size=(count, 3))
    options = {"max_points": 300, "roi_box": {"min": [-extent] * 3, "max": [extent] * 3}, "full_fidelity_roi": full}
    assert module.sample_point_cloud_feature_aware(points, **options) == baseline(points, **options)


def test_large_roi_feature_analysis_uses_ordered_mask_without_sort(monkeypatch: pytest.MonkeyPatch) -> None:
    import scan2cad_recovery.viewer_preview as module

    points = np.random.default_rng(42).uniform(-1, 1, size=(50_257, 3))
    roi = {"min": [-0.8, -1.0, -1.0], "max": [0.8, 1.0, 1.0]}
    expected_roi = np.flatnonzero(np.abs(points[:, 0]) <= 0.8)
    expected_feature_indices = np.union1d(
        np.linspace(0, len(points) - 1, 50_000, dtype=np.int64), expected_roi,
    )
    original_tree = module.cKDTree
    analyzed_sizes = []

    def observed_tree(data, *args, **kwargs):
        analyzed_sizes.append(len(data))
        if len(data) >= 50_000:
            np.testing.assert_array_equal(data, points[expected_feature_indices])
        return original_tree(data, *args, **kwargs)

    class NumPyWithoutSort:
        def __getattr__(self, name):
            if name == "unique":
                raise AssertionError("large ROI feature analysis must not sort its evaluation indices")
            return getattr(np, name)

    monkeypatch.setattr(module, "cKDTree", observed_tree)
    monkeypatch.setattr(module, "np", NumPyWithoutSort())
    cache = {}
    for budget in (250, 500):
        actual = module.sample_point_cloud_feature_aware(
            points, max_points=budget, roi_box=roi, _analysis_cache=cache,
        )
        assert actual == module.sample_point_cloud_feature_aware(points, max_points=budget, roi_box=roi)
        np.testing.assert_array_equal(cache["features"][1], expected_roi)
    assert analyzed_sizes.count(len(expected_feature_indices)) == 3


def test_lod_pyramid_reuses_feature_analysis_without_changing_levels(monkeypatch):
    import scan2cad_recovery.viewer_preview as module

    points = np.random.default_rng(42).normal(size=(60_000, 3))
    levels = [500, 1000, 2000]
    expected_levels = []
    persistent = set()
    for index, budget in enumerate(levels):
        result = module.sample_point_cloud_feature_aware(points, max_points=budget, seed=42 + index)
        persistent.update(result["preserved_feature_ids"])
        result["lod_level"] = index
        result["persistent_feature_count"] = len(persistent)
        expected_levels.append(result)
    expected = {"levels": expected_levels, "level_count": len(levels),
                "total_source_points": len(points), "total_persistent_features": len(persistent)}
    original_tree = module.cKDTree
    analyzed_sizes = []

    def observed_tree(data, *args, **kwargs):
        analyzed_sizes.append(len(data))
        return original_tree(data, *args, **kwargs)

    monkeypatch.setattr(module, "cKDTree", observed_tree)
    assert module.build_lod_pyramid(points, levels=levels) == expected
    assert analyzed_sizes.count(50_000) == 1


@pytest.mark.parametrize("roi", [None, {"min": [-0.5] * 3, "max": [0.5] * 3}, {"min": [-10] * 3, "max": [10] * 3}])
def test_lod_pyramid_cache_matches_independent_levels_with_roi_and_identity(roi):
    import scan2cad_recovery.viewer_preview as module

    points = np.random.default_rng(42).normal(size=(5_000, 3))
    levels = [10_000, 300, 1_000]
    expected_levels = []
    features = set()
    for index, budget in enumerate(sorted(levels)):
        value = module.sample_point_cloud_feature_aware(points, max_points=budget, roi_box=roi, seed=7 + index)
        features.update(value["preserved_feature_ids"])
        value["lod_level"] = index
        value["persistent_feature_count"] = len(features)
        expected_levels.append(value)
    expected = {"levels": expected_levels, "level_count": len(levels),
                "total_source_points": len(points), "total_persistent_features": len(features)}
    assert module.build_lod_pyramid(points, levels=levels, roi_box=roi, seed=7) == expected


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
