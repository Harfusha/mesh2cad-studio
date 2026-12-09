from __future__ import annotations

import cv2
import numpy as np
import pytest

from scan2cad_recovery.adaptive.backends.cad_backends import (
    _BOX_CORNER_SIGNS,
    _render_box_silhouette_mask,
)
from scan2cad_recovery.adaptive.photogrammetry import CameraParameters

pytestmark = pytest.mark.unit


def test_vectorized_box_corners_and_cached_camera_rotation_keep_exact_mask() -> None:
    center = np.array([0.25, -0.5, 1.0], dtype=np.float64)
    dims = np.array([16.0, 10.0, 6.0], dtype=np.float64)
    rotation = cv2.Rodrigues(np.array([0.1, -0.2, 0.05]))[0]
    camera = CameraParameters(
        k_matrix=np.array([[200.0, 0.0, 80.0], [0.0, 200.0, 60.0], [0.0, 0.0, 1.0]]),
        dist_coeffs=np.zeros(5),
        r_mat=rotation,
        t_vec=np.array([[0.0], [0.0], [45.0]]),
    )
    reference_corners = np.array(
        [
            [center[0] + sx * dims[0] * 0.5, center[1] + sy * dims[1] * 0.5, center[2] + sz * dims[2] * 0.5]
            for sx in (-1, 1)
            for sy in (-1, 1)
            for sz in (-1, 1)
        ],
        dtype=np.float64,
    )
    np.testing.assert_array_equal(center + _BOX_CORNER_SIGNS * (dims * 0.5), reference_corners)

    without_cache = _render_box_silhouette_mask(center, dims, camera, 120, 160)
    with_cache = _render_box_silhouette_mask(
        center, dims, camera, 120, 160, cv2.Rodrigues(camera.r_mat)[0]
    )
    assert without_cache is not None and with_cache is not None
    np.testing.assert_array_equal(with_cache, without_cache)
