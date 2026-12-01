from __future__ import annotations

import numpy as np
import pytest
import cv2
import runpy
import scipy.optimize
from scipy.optimize._numdiff import approx_derivative

from scan2cad_recovery.adaptive import photogrammetry
from scan2cad_recovery.adaptive.photogrammetry import _grouped_bundle_jacobian

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("seed", range(16))
@pytest.mark.parametrize("scale", [1e-120, 1.0, 1e100])
def test_grouped_jacobian_matches_dense_finite_differences(seed, scale):
    rng = np.random.default_rng(seed)
    free = seed % 5
    points = 1 + seed % 13
    slots = {10 + index: index for index in range(free)}
    views = rng.choice([-1, *slots], size=37)
    landmarks = rng.integers(0, points, size=len(views))
    # Repeated observations, the fixed anchor and unobserved parameters are intentional.
    views[1] = views[0]
    landmarks[1] = landmarks[0]
    x = rng.normal(size=free * 6 + points * 3)
    x[::5] = 0.0
    x[1::7] *= 1e8
    x *= scale

    def residual(value):
        cameras = value[:free * 6].reshape(free, 6)
        xyz = value[free * 6:].reshape(points, 3)[landmarks]
        camera = np.zeros((len(views), 6))
        for view, slot in slots.items():
            camera[views == view] = cameras[slot]
        u = np.sin(xyz[:, 0]) + camera[:, 0] + np.sin(camera[:, 2]) * xyz[:, 1]
        v = xyz[:, 2] + np.cos(camera[:, 3]) + camera[:, 5] * np.cos(xyz[:, 1])
        return np.column_stack((u, v)).ravel()

    expected = approx_derivative(residual, x, method="2-point")
    camera_slots = np.array([slots.get(int(view), -1) for view in views], dtype=np.int64)
    actual = _grouped_bundle_jacobian(residual, x, camera_slots, landmarks, free)
    np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))
    assert actual.flags.f_contiguous == expected.flags.f_contiguous


@pytest.mark.parametrize("view_count", [2, 3, 4])
def test_grouped_bundle_adjustment_matches_full_dense_reconstruction(monkeypatch, view_count):
    images, matrix = runpy.run_path("tests/test_w2_reconstruction_algorithms.py")["_render_textured_plane_views"]()
    height, width = images[-1].shape[:2]
    fourth = cv2.warpAffine(images[-1], np.float32([[1, 0, 3], [0, 1, -2]]), (width, height))
    images = (images + [fourth])[:view_count]
    original_solver = scipy.optimize.least_squares
    original_jacobian = photogrammetry._grouped_bundle_jacobian
    calls = []
    starts = []
    initial_residuals = []

    def observed(*args):
        calls.append(True)
        value = original_jacobian(*args)
        if view_count == 4:
            expected_jac = approx_derivative(args[0], args[1], method="2-point")
            np.testing.assert_array_equal(value.view(np.uint64), expected_jac.view(np.uint64))
        return value

    def dense_solver(fun, x0, *args, **kwargs):
        starts.append(x0.copy())
        initial_residuals.append(fun(x0).copy())
        kwargs.pop("jac", None)
        return original_solver(fun, x0, *args, **kwargs)

    def grouped_solver(fun, x0, *args, **kwargs):
        starts.append(x0.copy())
        initial_residuals.append(fun(x0).copy())
        return original_solver(fun, x0, *args, **kwargs)

    def reconstruct():
        cv2.setRNGSeed(20261203)
        engine = photogrammetry.PhotogrammetryEngine()
        engine._ensure_detectors()
        assert engine._sift.getNFeatures() == 2000
        return engine.reconstruct_unposed_multiview(images, matrix, min_inliers=10)

    monkeypatch.setattr(photogrammetry, "_grouped_bundle_jacobian", observed)
    monkeypatch.setattr(scipy.optimize, "least_squares", dense_solver)
    baseline = reconstruct()
    assert baseline.diagnostics.get("bundle_adjusted") is True
    assert calls == []
    monkeypatch.setattr(scipy.optimize, "least_squares", grouped_solver)
    actual = reconstruct()
    assert calls
    np.testing.assert_array_equal(starts[0], starts[1])
    np.testing.assert_array_equal(initial_residuals[0], initial_residuals[1])
    assert actual.status == baseline.status
    assert actual.diagnostics == baseline.diagnostics
    np.testing.assert_array_equal(actual.points_3d, baseline.points_3d)
    np.testing.assert_array_equal(actual.confidence, baseline.confidence)
    for left, right in zip(actual.camera_poses, baseline.camera_poses, strict=True):
        np.testing.assert_array_equal(left.r_mat, right.r_mat)
        np.testing.assert_array_equal(left.t_vec, right.t_vec)
