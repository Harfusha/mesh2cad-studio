from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.quest_capture import CaptureError
from scan2cad_recovery.quest_capture_region import CaptureRegion

pytestmark = pytest.mark.unit


def test_box_limits_search_and_excludes_background() -> None:
    cv2 = pytest.importorskip("cv2")
    frame = np.array([[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0.6], [0, 0, 0, 1]])
    region = CaptureRegion.parse(
        {
            "mode": "box",
            "box_to_stage": frame.ravel().tolist(),
            "half_size_m": [0.11, 0.05, 0.06],
        }
    )
    camera = np.array([[480, 0, 320, 0], [0, -480, 240, 0], [0, 0, 1, 0]])
    roi = region.project(cv2, camera, 640, 480)
    assert roi is not None
    x0, y0, x1, y1 = roi.bounds
    assert x0 < 320 < x1 and y0 < 240 < y1
    assert (x1 - x0) * (y1 - y0) < 0.1 * 640 * 480
    assert region.contains(
        np.array([[0, 0, 0.6], [0.08, 0, 0.6], [0, 0, 1.1]])
    ).tolist() == [True, False, False]
    assert region.project(cv2, camera * -1, 640, 480) is None


def test_region_rejects_non_rigid_or_unbounded_input() -> None:
    data: dict[str, object] = {
        "mode": "box",
        "box_to_stage": np.eye(4).ravel().tolist(),
        "half_size_m": [0.1, 0.15, 0.12],
    }
    invalid_regions: list[dict[str, object]] = [
        {"half_size_m": [0.1, 99, 0.1]},
        {"mode": "infinite"},
        {"mode": "rectangle"},
        {"box_to_stage": (np.eye(4) * 2).ravel().tolist()},
    ]
    for bad in invalid_regions:
        with pytest.raises(CaptureError, match="QUEST_CAPTURE_REGION_INVALID"):
            CaptureRegion.parse({**data, **bad})
