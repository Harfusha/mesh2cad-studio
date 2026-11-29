from __future__ import annotations

import numpy as np
import pytest
import torch

from scan2cad_recovery.adaptive.photogrammetry import (
    CameraParameters,
    PhotogrammetryEngine,
    _compute_visual_hull_cuda,
)

pytestmark = pytest.mark.unit


def _camera(distortion: np.ndarray, offset: float) -> CameraParameters:
    angle = offset / 100.0
    c, s = np.cos(angle), np.sin(angle)
    return CameraParameters(
        k_matrix=np.array(
            [[50.0, 0.0, 32.0], [0.0, 50.0, 32.0], [0.0, 0.0, 1.0]]
        ),
        dist_coeffs=distortion,
        r_mat=np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]]),
        t_vec=np.array([[offset], [0.0], [100.0]]),
        image_size=(64, 64),
    )


@pytest.mark.gpu
@pytest.mark.parametrize(
    "distortion",
    [
        np.zeros(4),
        np.array([0.05, -0.01, 0.001, -0.002, 0.005]),
        np.array([0.05, -0.01, 0.001, -0.002, 0.005, 0.001, 0.0005, -0.0002]),
    ],
)
def test_cuda_visual_hull_matches_opencv_for_supported_distortion(distortion):
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    axis = np.arange(-10.0, 11.0, 2.0, dtype=np.float32)
    grid = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), axis=-1).reshape(-1, 3)
    masks = []
    for center_x in (30, 34):
        mask = np.zeros((64, 64), dtype=np.uint8)
        mask[15:50, center_x - 12 : center_x + 12] = 255
        masks.append(mask)
    cameras = [_camera(distortion, offset) for offset in (-2.0, 2.0)]
    expected = PhotogrammetryEngine().compute_visual_hull(
        masks, cameras, ((-10, -10, -10), (10, 10, 10)), voxel_resolution_mm=2.0
    )
    actual = _compute_visual_hull_cuda(grid, masks, cameras)
    assert actual is not None
    assert np.array_equal(actual, expected)


def test_cuda_visual_hull_rejects_skewed_intrinsics():
    camera = _camera(np.zeros(5), 0.0)
    camera.k_matrix[0, 1] = 0.5
    points = np.zeros((20_000, 3), dtype=np.float32)
    assert _compute_visual_hull_cuda(
        points, [np.ones((64, 64), dtype=np.uint8) * 255] * 2, [camera, camera]
    ) is None


@pytest.mark.gpu
def test_cuda_visual_hull_falls_back_for_half_pixel_boundary():
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    camera = _camera(np.zeros(5), 0.0)
    points = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
    masks = [np.ones((64, 64), dtype=np.uint8) * 255] * 2
    assert _compute_visual_hull_cuda(points, masks, [camera, camera]) is None


def test_visual_hull_retains_cpu_fallback_when_cuda_probe_fails(monkeypatch):
    from scan2cad_recovery import gpu_runtime

    monkeypatch.setattr(gpu_runtime, "cuda_is_usable", lambda _torch: False)
    mask = np.ones((64, 64), dtype=np.uint8) * 255
    cameras = [_camera(np.zeros(5), -2.0), _camera(np.zeros(5), 2.0)]
    expected = PhotogrammetryEngine().compute_visual_hull(
        [mask, mask], cameras, ((-30, -30, -30), (30, 30, 30)), voxel_resolution_mm=2.0
    )
    actual = PhotogrammetryEngine().compute_visual_hull(
        [mask, mask], cameras, ((-30, -30, -30), (30, 30, 30)), voxel_resolution_mm=2.0
    )
    assert np.array_equal(actual, expected)
