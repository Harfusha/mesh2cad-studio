from __future__ import annotations
import numpy as np
import pytest

pytestmark = pytest.mark.unit


def test_skin_mask_detects_skin_and_rejects_metal():
    from scan2cad_recovery.hand_segmentation import create_skin_mask

    # Synthetic skin pixel (BGR): B=100, G=130, R=190
    skin_img = np.full((50, 50, 3), (100, 130, 190), dtype=np.uint8)
    mask = create_skin_mask(skin_img)
    assert np.all(mask == 255)

    # Synthetic grey metal pixel (BGR): B=150, G=150, R=150
    metal_img = np.full((50, 50, 3), (150, 150, 150), dtype=np.uint8)
    mask_metal = create_skin_mask(metal_img)
    assert np.all(mask_metal == 0)


def test_filter_hand_points_strips_skin_and_far_points():
    from scan2cad_recovery.hand_segmentation import filter_hand_points

    xyz = np.array([
        [0.0, 0.0, 0.0],      # object center
        [10.0, 10.0, 10.0],   # object point
        [50.0, 50.0, 50.0],   # skin point
        [500.0, 0.0, 0.0],    # far background point (>300mm)
    ], dtype=np.float64)

    # Mask where index 2 is skin
    skin_mask = np.zeros((100, 100), dtype=np.uint8)
    skin_mask[50, 50] = 255
    uv = np.array([[10, 10], [20, 20], [50, 50], [90, 90]], dtype=np.int32)
    clean_xyz, _ = filter_hand_points(xyz, uv_pixels=uv, skin_mask=skin_mask, envelope_radius_mm=300.0)
    assert clean_xyz.shape[0] == 2
    assert np.allclose(clean_xyz[0], [0, 0, 0])
    assert np.allclose(clean_xyz[1], [10, 10, 10])


def test_filter_hand_points_preserves_rgb_when_provided():
    from scan2cad_recovery.hand_segmentation import filter_hand_points

    xyz = np.array([[0.0, 0.0, 0.0], [500.0, 0.0, 0.0]], dtype=np.float64)
    rgb = np.array([[255, 0, 0], [0, 255, 0]], dtype=np.uint8)
    clean_xyz, clean_rgb = filter_hand_points(xyz, rgb=rgb, envelope_radius_mm=100.0)
    assert clean_xyz.shape == (1, 3)
    assert clean_rgb is not None
    assert clean_rgb.shape == (1, 3)
    assert np.all(clean_rgb[0] == [255, 0, 0])
