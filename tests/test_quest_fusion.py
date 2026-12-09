"""Multi-view object-local evidence fusion tests: bounded, deterministic, unverified."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.quest_fusion import BoundedReviewFusion

pytestmark = pytest.mark.unit


def _points(xstart: float, count: int = 10) -> list[float]:
    return [float(v) for i in range(count) for v in (xstart + 3*i, 0., 0.)]


def test_review_fusion_accumulates_multiple_views_and_deduplicates() -> None:
    fusion = BoundedReviewFusion(max_points=50)
    assert fusion.add(_points(0)) == 10
    assert fusion.add(_points(0)) == 0
    assert fusion.add(_points(80)) == 10
    assert fusion.point_count == 20
    assert fusion.views_with_points == 3
    assert fusion.total_samples == 30
    output = np.asarray(fusion.snapshot()).reshape((-1, 3))
    assert output.shape == (20, 3)
    assert np.max(output[:, 0]) > 80
    assert np.min(output[:, 0]) == 0
    assert len(fusion.snapshot()) == 60


def test_review_fusion_memory_cap_retains_multiple_camera_view_regions() -> None:
    fusion = BoundedReviewFusion(max_points=200)
    a = [float(v) for i in range(1000)
         for v in (float((i % 100) * 3 - 150), float(i // 100 * 3 - 50), 0.)]
    b = [float(v) for i in range(1000)
         for v in (float((i % 100) * 3 - 150), float(i // 100 * 3 + 50), 10.)]
    # The input API limits each pair, not the lifetime number of points.
    fusion.add(a)
    before = fusion.snapshot()
    fusion.add(b)
    assert fusion.point_count == 200
    assert len(fusion.snapshot()) == 600
    assert fusion.snapshot() != before
    coords = np.asarray(fusion.snapshot()).reshape((-1, 3))
    assert (coords[:, 2] == 0).any()
    assert (coords[:, 2] == 10).any()


def test_review_fusion_results_are_deterministic_under_input_order_changes() -> None:
    a, b = _points(10), _points(120)
    first = BoundedReviewFusion(max_points=8)
    second = BoundedReviewFusion(max_points=8)
    first.add(a)
    first.add(b)
    second.add(b)
    second.add(a)
    assert first.snapshot() == second.snapshot()


@pytest.mark.parametrize("bad", [
    [0., 1.], [float("nan"), 0, 0], [0, 0, 401],
    [0, float("inf"), 0], [0., 0., 0.] * 2401,
])
def test_review_fusion_rejects_unbounded_or_invalid_evidence(bad: list[float]) -> None:
    with pytest.raises(ValueError, match="REVIEW_FUSION_INPUT_INVALID"):
        BoundedReviewFusion().add(bad)


def test_review_fusion_hash_collision_keeps_same_voxel_regardless_of_camera_order() -> None:
    """Valid 2mm voxels (-1,199,0) and (1,-199,0) collide in 32-bit XOR hash."""
    a = [-2., 398., 0.]
    b = [2., -398., 0.]
    fwd = BoundedReviewFusion(max_points=1)
    rev = BoundedReviewFusion(max_points=1)
    fwd.add(a)
    fwd.add(b)
    rev.add(b)
    rev.add(a)
    assert fwd.snapshot() == rev.snapshot() == a
