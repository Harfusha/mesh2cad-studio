"""Parity checks for the fused Rust stereo left-right validation kernel."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive import photogrammetry
from scan2cad_recovery.gpu_scheduler import GPUScheduler

pytestmark = pytest.mark.unit


def test_cuda_stereo_lr_requires_an_admitted_task(monkeypatch):
    monkeypatch.setattr(GPUScheduler, "task_backend", staticmethod(lambda: None))
    result = photogrammetry._stereo_lr_consistency_cuda(
        np.ones((1, 1), dtype=np.float32),
        np.ones((1, 1), dtype=np.float32),
        num_disparities=16,
        lr_tolerance=2.0,
        min_disp=0.5,
    )
    assert result is None


def test_rust_stereo_lr_kernel_matches_numpy_reference(monkeypatch):
    kernel = getattr(rust_geometry, "stereo_lr_consistency_rust", None)
    assert callable(kernel), "Rust stereo LR kernel must be exposed through the bridge"

    rust_library = (
        rust_geometry._ROOT
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if not rust_library.is_file():
        pytest.skip("release Rust geometry library is not built")
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: rust_library)
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_STEREO_RUST_LIB", None)

    left = np.array(
        [[np.nan, np.inf, -np.inf, -1.5, 0.5, 1.5, 2.5, 100.0]], dtype=np.float32
    )
    right = np.array([[1.0, 2.0, 3.0, 1.5, 1.0, 1.5, 2.5, 0.0]], dtype=np.float32)
    expected_yy = np.broadcast_to(np.arange(left.shape[0])[:, None], left.shape).copy()
    with np.errstate(invalid="ignore"):
        xr = np.round(np.arange(left.shape[1])[None, :] - left).astype(np.int32)
    inside = (xr >= 0) & (xr < left.shape[1])
    expected_xr = np.clip(xr, 0, left.shape[1] - 1)
    matched = right[expected_yy, expected_xr]
    expected_error = np.abs(left - matched)
    expected_valid = (
        np.isfinite(left)
        & (left > 0.5)
        & (left < 16.0)
        & inside
        & (matched > 0.0)
        & (expected_error <= 2.0)
    )

    actual = kernel(
        left,
        right,
        num_disparities=16,
        lr_tolerance=2.0,
        min_disp=0.5,
    )
    assert actual is not None
    actual_valid, actual_error, actual_yy, actual_xr = actual
    np.testing.assert_array_equal(actual_valid, expected_valid)
    np.testing.assert_array_equal(actual_error, expected_error)
    np.testing.assert_array_equal(actual_yy, expected_yy)
    np.testing.assert_array_equal(actual_xr, expected_xr)


def test_stereo_pipeline_uses_rust_kernel_when_available(monkeypatch):
    rust_library = (
        rust_geometry._ROOT
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if not rust_library.is_file():
        pytest.skip("release Rust geometry library is not built")
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: rust_library)
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_STEREO_RUST_LIB", None)
    calls = []
    native = rust_geometry.stereo_lr_consistency_rust

    def spy(*args, **kwargs):
        calls.append(True)
        return native(*args, **kwargs)

    monkeypatch.setattr(rust_geometry, "stereo_lr_consistency_rust", spy)
    rng = np.random.default_rng(173)
    gray1 = rng.integers(0, 256, (96, 192), dtype=np.uint8)
    gray2 = np.zeros_like(gray1)
    gray2[:, :-16] = gray1[:, 16:]
    result = photogrammetry.compute_stereo_disparity_with_lr_check(
        gray1, gray2, num_disparities=32, block_size=5
    )

    assert calls == [True]
    assert result[0].shape == gray1.shape
    assert result[1].shape == gray1.shape


def test_stereo_loader_does_not_search_other_builds_when_primary_lacks_export(monkeypatch, tmp_path):
    loaded_paths = []

    class TrackingCDLLMeta(type):
        def __instancecheck__(cls, instance):
            return False

    class TrackingCDLL(metaclass=TrackingCDLLMeta):
        def __new__(cls, path):
            loaded_paths.append(path)
            return object()

    monkeypatch.setattr(rust_geometry, "_STEREO_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: object())
    monkeypatch.setattr(rust_geometry, "_ROOT", tmp_path)
    monkeypatch.setattr(rust_geometry.ctypes, "CDLL", TrackingCDLL)

    result = rust_geometry.stereo_lr_consistency_rust(
        np.ones((2, 2), dtype=np.float32), np.ones((2, 2), dtype=np.float32),
        num_disparities=1, lr_tolerance=1.0, min_disp=0.0,
    )

    assert result is None
    assert loaded_paths == []


@pytest.mark.gpu
def test_cuda_stereo_lr_kernel_matches_numpy_under_admission():
    kernel = getattr(photogrammetry, "_stereo_lr_consistency_cuda", None)
    assert callable(kernel), "CUDA stereo LR kernel must be available"
    if not GPUScheduler.is_gpu_available():
        pytest.skip("CUDA is unavailable")

    rng = np.random.default_rng(781)
    left = rng.uniform(0.0, 63.0, (720, 1280)).astype(np.float32)
    right = rng.uniform(-1.0, 63.0, (720, 1280)).astype(np.float32)
    left[0, :8] = [np.nan, np.inf, -np.inf, -1.5, 0.5, 1.5, 2.5, 100.0]
    expected_yy = np.broadcast_to(np.arange(left.shape[0])[:, None], left.shape).copy()
    with np.errstate(invalid="ignore"):
        xr = np.round(np.arange(left.shape[1])[None, :] - left).astype(np.int32)
    in_bounds = (xr >= 0) & (xr < left.shape[1])
    expected_xr = np.clip(xr, 0, left.shape[1] - 1)
    matched = right[expected_yy, expected_xr]
    expected_error = np.abs(left - matched)
    expected_valid = (
        np.isfinite(left)
        & (left > 0.5)
        & (left < 64.0)
        & in_bounds
        & (matched > 0.0)
        & (expected_error <= 2.0)
    )

    with GPUScheduler().lease_vram(512, client="stereo-lr-test") as backend:
        if backend != "cuda":
            pytest.skip(f"CUDA lease unavailable; selected {backend}")
        actual = kernel(left, right, num_disparities=64, lr_tolerance=2.0, min_disp=0.5)
    assert actual is not None
    for got, want in zip(
        actual, (expected_valid, expected_error, expected_yy, expected_xr), strict=True
    ):
        np.testing.assert_array_equal(got, want)


@pytest.mark.gpu
def test_large_stereo_dispatch_uses_cuda_under_admission(monkeypatch):
    if not GPUScheduler.is_gpu_available():
        pytest.skip("CUDA is unavailable")
    shape = (720, 1280)
    disparity = np.full(shape, 8 * 16, dtype=np.int16)

    class Matcher:
        def compute(self, *_args):
            return disparity

    monkeypatch.setattr(
        photogrammetry,
        "_require_cv2",
        lambda: SimpleNamespace(StereoSGBM_create=lambda **_kwargs: Matcher()),
    )
    native = photogrammetry._stereo_lr_consistency_cuda
    calls = []

    def spy(*args, **kwargs):
        calls.append(True)
        return native(*args, **kwargs)

    monkeypatch.setattr(photogrammetry, "_stereo_lr_consistency_cuda", spy)
    gray = np.zeros(shape, dtype=np.uint8)
    with GPUScheduler().lease_vram(512, client="stereo-lr-dispatch-test") as backend:
        if backend != "cuda":
            pytest.skip(f"CUDA lease unavailable; selected {backend}")
        result = photogrammetry.compute_stereo_disparity_with_lr_check(gray, gray)

    assert calls == [True]
    assert result[1][:, :8].sum() == 0
    assert result[1][:, 8:].all()
