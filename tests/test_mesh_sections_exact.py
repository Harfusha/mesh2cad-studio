"""Reproduction and regression tests for exact mesh sections and spatial segment queries (§S2C-407, §S2C-417)."""
import heapq
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery import mesh_sections
pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_r10_mesh_sections_long_segment_counterexample():
    """R-10 (§S2C-407): 1300 queries at (-500, 0.1), one long segment [-1000,0]->[1000,0], 20 short segments near (-500, 30).
    Pair count 1300 * 21 = 27300 enters KDTree branch.
    The exact minimum distance is 0.1 mm (not 29.9 mm).
    """
    points = np.full((1300, 2), [-500.0, 0.1], dtype=np.float64)

    # Long segment along y=0 from x=-1000 to x=1000
    long_seg = np.array([[[-1000.0, 0.0], [1000.0, 0.0]]], dtype=np.float64)

    # 20 short segments clustered around (-500, 30)
    short_segs = []
    for i in range(20):
        x = -500.0 + (i - 10) * 0.5
        y = 30.0
        short_segs.append([[x, y], [x + 0.4, y + 0.1]])
    short_segs = np.array(short_segs, dtype=np.float64)

    all_segments = np.vstack([long_seg, short_segs])
    assert len(points) * len(all_segments) == 27300

    dists = mesh_sections._sampled_distances(points, all_segments, max_pair_evaluations=100_000)
    assert dists is not None

    # The actual distance to the long segment is 0.1 mm
    np.testing.assert_allclose(dists, 0.1, atol=1e-5, err_msg="KDTree branch missed long segment; expected 0.1 mm")


def test_r11_random_exact_segment_distances_vs_brute_force():
    """R-11: Property-based test comparing fast segment distances against brute-force baseline."""
    rng = np.random.default_rng(42)

    # 500 query points
    pts = rng.uniform(-100, 100, size=(500, 2))

    # 100 segments with mixed lengths: some very short, some very long
    seg_starts = rng.uniform(-100, 100, size=(100, 2))
    # Half long segments (up to 200 mm), half short (up to 2 mm)
    lengths = np.where(rng.random(100) > 0.5, rng.uniform(50, 200, 100), rng.uniform(0.1, 2.0, 100))
    angles = rng.uniform(0, 2 * np.pi, 100)
    seg_ends = seg_starts + np.column_stack([lengths * np.cos(angles), lengths * np.sin(angles)])
    segments = np.stack([seg_starts, seg_ends], axis=1)

    assert len(pts) * len(segments) == 50_000

    # Brute-force calculation directly
    starts = segments[:, 0]
    ends = segments[:, 1]
    dirs = ends - starts
    sq_lens = np.maximum(np.einsum("ij,ij->i", dirs, dirs), 1e-18)

    brute_dists = np.empty(len(pts), dtype=np.float64)
    for i, pt in enumerate(pts):
        offsets = pt[None, :] - starts
        proj = np.clip(np.einsum("se,se->s", offsets, dirs) / sq_lens, 0.0, 1.0)
        closest = starts + proj[:, None] * dirs
        brute_dists[i] = np.min(np.linalg.norm(pt[None, :] - closest, axis=1))

    # Run _sampled_distances
    computed_dists = mesh_sections._sampled_distances(pts, segments, max_pair_evaluations=1_000_000)
    assert computed_dists is not None

    np.testing.assert_allclose(computed_dists, brute_dists, atol=1e-9, err_msg="Computed distances deviate from brute force")


def test_small_segment_distance_path_is_exact_and_budgeted(monkeypatch):
    points = np.array([[1.0, 0.0, 0.0], [3.0, 4.0, 0.0], [10.0, 0.0, 0.0]])
    segments = np.array(
        [
            [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
            [[3.0, 4.0, 1.0], [3.0, 4.0, 1.0]],
            [[9.0, 0.0, 0.0], [9.0, 3.0, 0.0]],
        ]
    )

    def unexpected_tree(*args, **kwargs):
        raise AssertionError("small segment sets should use the exact vectorized path")

    monkeypatch.setattr(heapq, "heappop", unexpected_tree)
    distances = mesh_sections._sampled_distances(
        points, segments, max_pair_evaluations=9
    )

    np.testing.assert_allclose(distances, [0.0, 1.0, 1.0], atol=1e-12)
    assert mesh_sections._sampled_distances(points, segments, max_pair_evaluations=8) is None


def test_mesh_sections_translation_rotation_invariance():
    """R-11: Rigid transformation invariance of segment distances."""
    points = np.array([[0.0, 5.0], [10.0, 5.0], [25.0, 0.0]], dtype=np.float64)
    segments = np.array([
        [[0.0, 0.0], [20.0, 0.0]],
        [[20.0, 0.0], [20.0, 20.0]],
    ], dtype=np.float64)

    d1 = mesh_sections._sampled_distances(points, segments, max_pair_evaluations=100_000)

    # Apply translation [100, -200] and 90 deg rotation
    R = np.array([[0.0, -1.0], [1.0, 0.0]])
    t = np.array([100.0, -200.0])

    points_rot = (points @ R.T) + t
    seg_starts_rot = (segments[:, 0] @ R.T) + t
    seg_ends_rot = (segments[:, 1] @ R.T) + t
    segments_rot = np.stack([seg_starts_rot, seg_ends_rot], axis=1)

    d2 = mesh_sections._sampled_distances(points_rot, segments_rot, max_pair_evaluations=100_000)
    np.testing.assert_allclose(d1, d2, atol=1e-8)


def test_audit5_exact_long_segment_occluded_by_dense_short_segments():
    """The nearest *segment* can have none of the 32 nearest sample points."""
    query = np.repeat(np.array([[10.0, 0.0]], dtype=np.float64), 128, axis=0)
    long_segment = np.array([[[0.0, 0.0], [1_000_000.0, 0.0]]])
    nearby = np.array([
        [[10.0 + i * 0.0001, 1.0], [10.0 + i * 0.0001, 1.01]]
        for i in range(69)
    ])
    all_segments = np.concatenate([long_segment, nearby])
    measured = mesh_sections._sampled_distances(query, all_segments, 100_000)
    assert measured is not None
    np.testing.assert_allclose(measured, 0.0, atol=1e-12)


def test_audit5_exact_segment_budget_exceeded_never_returns_approximate_value():
    query = np.zeros((1000, 2), dtype=np.float64)
    segments = np.array([[[i * 10.0, 0.0], [i * 10.0 + 1.0, 0.0]]
                         for i in range(100)], dtype=np.float64)
    assert mesh_sections._sampled_distances(query, segments, 1) is None


def test_audit7_subnanometre_segment_is_not_clamped_to_zero_length():
    # Old 1e-18 denominator floor converted a 1e-10 mm line segment
    # into a nearly point-like primitive, violating exactness.
    points = np.array([[5e-11, 0.0], [1e-10, 2e-11]])
    segments = np.array([[[0.0, 0.0], [1e-10, 0.0]]])
    result = mesh_sections._sampled_distances(points, segments, 100)
    assert result is not None
    np.testing.assert_allclose(result, [0.0, 2e-11], atol=1e-20)


def test_audit7_zero_length_segments_are_handled_as_points():
    points = np.array([[1., 1.], [1., 5.]])
    segments = np.array([[[1., 2.], [1., 2.]], [[100., 100.], [100., 100.]]])
    result = mesh_sections._sampled_distances(points, segments, 100)
    np.testing.assert_allclose(result, [1., 3.], atol=1e-12)


def test_audit7_unreasonably_small_sample_spacing_fails_closed():
    segments = np.array([[[0., 0.], [10., 0.]]])
    result = mesh_sections._sample_segments(segments, spacing_mm=1e-300, max_samples=1000)
    assert result is None


def test_audit7_tiny_spacing_with_zero_length_segment_is_still_bounded():
    segments = np.array([[[1., 1.], [1., 1.]]])
    result = mesh_sections._sample_segments(segments, spacing_mm=1e-300, max_samples=10)
    assert result is not None
    assert result.shape == (2, 2)
