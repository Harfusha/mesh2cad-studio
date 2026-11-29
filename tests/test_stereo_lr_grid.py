"""Regression checks for stereo left-right consistency indexing."""

from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.adaptive.photogrammetry import (
    compute_stereo_disparity_with_lr_check,
)

pytestmark = pytest.mark.unit


def _meshgrid_reference(
    gray1, gray2, num_disparities, block_size, lr_tolerance, min_disp
):
    import cv2

    h, w = gray1.shape[:2]
    n_disp = max(16, (int(num_disparities) // 16) * 16)
    matcher = cv2.StereoSGBM_create(
        minDisparity=0,
        numDisparities=n_disp,
        blockSize=int(block_size),
        P1=8 * int(block_size) ** 2,
        P2=32 * int(block_size) ** 2,
        disp12MaxDiff=1,
        uniquenessRatio=10,
        speckleWindowSize=100,
        speckleRange=32,
    )
    disp_l = matcher.compute(gray1, gray2).astype(np.float32) / 16.0
    disp_r = (
        matcher.compute(
            np.ascontiguousarray(gray2[:, ::-1]),
            np.ascontiguousarray(gray1[:, ::-1]),
        ).astype(np.float32)[:, ::-1]
        / 16.0
    )
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    xr = np.round(xx - disp_l).astype(np.int32)
    in_x = (xr >= 0) & (xr < w)
    xr_clamped = np.clip(xr, 0, w - 1)
    disp_r_matched = disp_r[yy, xr_clamped]
    lr_err = np.abs(disp_l - disp_r_matched)
    valid_lr = (
        np.isfinite(disp_l)
        & (disp_l > min_disp)
        & (disp_l < float(n_disp))
        & in_x
        & (disp_r_matched > 0.0)
        & (lr_err <= lr_tolerance)
    )
    return disp_l, valid_lr, lr_err, yy, xr_clamped


def test_lr_check_avoids_full_coordinate_meshgrid_without_changing_results(monkeypatch):
    rng = np.random.default_rng(418)
    gray1 = rng.integers(0, 256, (96, 192), dtype=np.uint8)
    gray2 = np.zeros_like(gray1)
    gray2[:, :-16] = gray1[:, 16:]
    expected = _meshgrid_reference(gray1, gray2, 32, 5, 2.0, 0.5)

    def reject_meshgrid(*args, **kwargs):
        pytest.fail("stereo LR indexing must not materialize two full coordinate grids")

    monkeypatch.setattr(np, "meshgrid", reject_meshgrid)
    actual = compute_stereo_disparity_with_lr_check(
        gray1,
        gray2,
        num_disparities=32,
        block_size=5,
        lr_tolerance=2.0,
        min_disp=0.5,
    )

    for got, want in zip(actual, expected):
        assert got.dtype == want.dtype
        np.testing.assert_array_equal(got, want)
    assert actual[3].flags.c_contiguous and actual[3].flags.writeable
