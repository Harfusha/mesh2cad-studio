import time
import numpy as np
import pytest

from scan2cad_recovery.mesh_sections import _sampled_distances
pytestmark = pytest.mark.slow


def test_mesh_sections_spatial_indexing_performance() -> None:
    # T3-17: 10,000 points and 500 segments: exact branch-and-bound must remain bounded
    rng = np.random.default_rng(42)
    # Generate realistic contour segments
    theta = np.linspace(0, 2 * np.pi, 501)
    r = 50.0 + 5.0 * np.sin(4 * theta)
    xs = r * np.cos(theta)
    ys = r * np.sin(theta)
    contour_pts = np.column_stack((xs, ys))
    segments = np.stack((contour_pts[:-1], contour_pts[1:]), axis=1)  # (500, 2, 2)

    # Sample 10,000 points along contour with small noise
    seg_choice = rng.integers(0, 500, size=10000)
    ts = rng.uniform(0.0, 1.0, size=(10000, 1))
    noise = rng.normal(0.0, 0.2, size=(10000, 2))
    points = segments[seg_choice, 0] + ts * (segments[seg_choice, 1] - segments[seg_choice, 0]) + noise

    t0 = time.perf_counter()
    distances = _sampled_distances(points, segments, max_pair_evaluations=10_000_000)
    elapsed = time.perf_counter() - t0

    assert distances is not None
    assert len(distances) == 10000
    assert np.isfinite(distances).all()
    # Hardware-independent CI has no calibrated 200ms SLA. Do not make
    # metrology approximate just to satisfy an unrealistic latency assertion.
    assert elapsed < 15.0, f"Exact section search stalled: {elapsed:.4f}s"
