"""Synthetic-only dense Quest stereo review tests (not measured accuracy)."""
from __future__ import annotations

from io import BytesIO
from typing import Any
import numpy as np
import numpy.typing as npt
import pytest
from PIL import Image

from scan2cad_recovery.quest_dense_preview import dense_review_points
from scan2cad_recovery.quest_capture_region import CaptureRegion
from scan2cad_recovery.quest_live import _merge_review_stereo

pytestmark = pytest.mark.unit


def _pose(x: float = 0., z: float = 0.) -> list[list[float]]:
    return [[1., 0., 0., x], [0., 1., 0., 0.],
            [0., 0., 1., z], [0., 0., 0., 1.]]


def _frame(x: float, *, fx: float = 500.) -> dict[str, Any]:
    return {
        "timestamp_us": 1_800_000_000_000_000,
        "camera_to_stage": _pose(x),
        "object_to_stage": _pose(z=.6),
        "intrinsics": {
            "fx": fx, "fy": fx, "cx": 320., "cy": 240.,
            "width": 640, "height": 480,
        },
    }


def _jpeg(image: npt.NDArray[np.uint8]) -> bytes:
    buffer = BytesIO()
    Image.fromarray(image).save(buffer, format="JPEG", quality=94)
    return buffer.getvalue()


def test_dense_two_eye_checked_stereo_recovers_unverified_planar_points() -> None:
    pytest.importorskip("cv2")
    random = np.random.default_rng(123)
    left = random.integers(0, 256, (480, 640), dtype=np.uint8)
    right = np.zeros_like(left)
    right[:, :-50] = left[:, 50:]
    result = dense_review_points(
        _frame(-.03), _frame(.03), _jpeg(left), _jpeg(right))
    assert result["status"] == "EXPERIMENTAL_DENSE_STEREO_POINTS", result
    assert 300 <= result["point_count"] <= 1400
    assert result["certified"] is False
    assert result["geometry_changed"] is False
    assert result["coordinate_frame"] == "UNITY_OBJECT_LOCAL_MM"
    assert "NO_OBJECT_SEGMENTATION" in result["warnings"]
    points = np.asarray(result["xyz_mm"]).reshape((-1, 3))
    assert abs(float(np.median(points[:, 2]))) < 10
    assert np.quantile(abs(points[:, 2]), .95) < 10


def test_dense_crop_preserves_geometry_and_three_dimensional_depth_limit() -> None:
    pytest.importorskip("cv2")
    rng = np.random.default_rng(42)
    left = rng.integers(0, 256, (480, 640), dtype=np.uint8)
    right = np.zeros_like(left)
    right[:, :-50] = left[:, 50:]
    arguments = _frame(-.03), _frame(.03), _jpeg(left), _jpeg(right)
    area = {"mode": "box", "box_to_stage": _pose(.08, .6), "half_size_m": [.09, .07, .04]}
    response = dense_review_points(*arguments, region=CaptureRegion.parse(area))
    assert response["status"] == "EXPERIMENTAL_DENSE_STEREO_POINTS"
    points = np.reshape(response["xyz_mm"], (-1, 3))
    assert np.all(np.abs(points[:, 0] - 80) <= 90)
    assert np.all(np.abs(points[:, 1]) <= 70)
    assert np.quantile(np.abs(points[:, 2]), .95) < 10
    far = {**area, "box_to_stage": _pose(.08, .85)}
    rejected = dense_review_points(*arguments, region=CaptureRegion.parse(far))
    assert rejected["point_count"] == 0


@pytest.mark.parametrize("change,reason", [
    ({"timestamp_us": 1_800_000_000_100_000}, "DENSE_NOT_SYNCHRONIZED"),
    ({"camera_to_stage": _pose(.6)}, "DENSE_CAMERA_BASELINE_INVALID"),
    ({"object_to_stage": _pose(z=.75)}, "DENSE_OBJECT_MOVED"),
])
def test_dense_stereo_rejects_unsafe_metadata(
    change: dict[str, Any], reason: str
) -> None:
    pytest.importorskip("cv2")
    blank = _jpeg(np.full((480, 640), 128, dtype=np.uint8))
    right = {**_frame(.03), **change}
    result = dense_review_points(_frame(-.03), right, blank, blank)
    assert result["status"] == "PREVIEW_UNAVAILABLE"
    assert result["reason"] == reason
    assert result["xyz_mm"] == []


def test_dense_stereo_rejects_textureless_scene() -> None:
    pytest.importorskip("cv2")
    blank = _jpeg(np.full((480, 640), 128, dtype=np.uint8))
    result = dense_review_points(_frame(-.03), _frame(.03), blank, blank)
    assert result["status"] == "PREVIEW_UNAVAILABLE"
    assert result["point_count"] == 0
    assert result["reason"] == "DENSE_DEPTH_NOT_RELIABLE"


def test_sparse_dense_merge_is_bounded_deduplicated_and_never_certifies() -> None:
    sparse = {
        "status": "EXPERIMENTAL_STEREO_POINTS",
        "xyz_mm": [float(v) for i in range(1100) for v in (i * .1, 1., 3.)],
        "warnings": ["NOT_METROLOGY"], "certified": False,
    }
    dense = {
        "status": "EXPERIMENTAL_DENSE_STEREO_POINTS",
        "xyz_mm": [float(v) for i in range(1400) for v in (i * .13, 1., 3.)],
        "point_count": 1400, "raw_eligible_pixels": 1400,
        "warnings": ["NO_OBJECT_SEGMENTATION"], "certified": False,
    }
    merged = _merge_review_stereo(sparse, dense)
    assert merged["point_count"] <= 1800
    assert len(merged["xyz_mm"]) == 3 * merged["point_count"]
    assert merged["certified"] is False
    assert merged["geometry_changed"] is False
    assert "NO_OBJECT_SEGMENTATION" in merged["warnings"]
    assert merged["method"] == "ORB_FEATURES_AND_RECTIFIED_SGBM_REVIEW_ONLY"


def test_merge_does_not_override_unreliable_sparse_stereo() -> None:
    sparse = {"status": "PREVIEW_UNAVAILABLE", "xyz_mm": []}
    dense = {
        "status": "EXPERIMENTAL_DENSE_STEREO_POINTS",
        "xyz_mm": [0, 0, 0], "point_count": 1,
    }
    assert _merge_review_stereo(sparse, dense) is sparse
