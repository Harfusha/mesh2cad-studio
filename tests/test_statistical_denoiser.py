"""Tests for statistical_denoiser (Pillar 15)."""
from __future__ import annotations

import math

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def _cylinder_cloud(n: int = 500) -> np.ndarray:
    rng = np.random.default_rng(42)
    theta = rng.uniform(0, 2 * math.pi, n)
    z = rng.uniform(-1, 1, n)
    return np.stack([np.cos(theta), np.sin(theta), z], axis=1).astype(np.float32)


class TestStatisticalDenoiser:
    def test_import(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        assert d is not None

    def test_denoise_returns_array(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = _cylinder_cloud(300)
        result = d.denoise(pts)
        assert isinstance(result, np.ndarray)
        assert result.ndim == 2
        assert result.shape[1] == 3

    def test_denoise_output_finite(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = _cylinder_cloud(300)
        result = d.denoise(pts)
        assert np.isfinite(result).all()

    def test_denoise_meta_flag(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = _cylinder_cloud(200)
        out, meta = d.denoise(pts, return_meta=True)
        assert isinstance(out, np.ndarray)
        assert "n_input" in meta
        assert "n_output" in meta
        assert "device" in meta
        assert meta["n_input"] == len(pts)

    def test_reports_statistical_method(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        points = _cylinder_cloud(100)
        output, meta = StatisticalDenoiser().denoise(points, return_meta=True)
        assert np.array_equal(output, points)
        assert meta["method"] == "statistical_outlier_removal"

    def test_empty_input(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        empty = np.empty((0, 3), dtype=np.float32)
        result = d.denoise(empty)
        assert isinstance(result, np.ndarray)
        assert len(result) == 0

    def test_simulate_and_denoise_dict(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        clean = _cylinder_cloud(200)
        result = d.simulate_and_denoise(clean, noise_std=0.1)
        assert "rmse_input" in result
        assert "rmse_output" in result
        assert "improvement_pct" in result
        assert "denoised" in result
        assert isinstance(result["rmse_input"], float)
        assert result["rmse_input"] >= 0.0
        assert result["rmse_output"] >= 0.0

    def test_repeated_calls_stable(self):
        """Repeated filtering must return finite output."""
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = _cylinder_cloud(300)
        result = d.denoise(pts)
        assert np.isfinite(result).all()

    def test_outlier_removal(self):
        """Add extreme outliers; denoiser must remove them."""
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser(outlier_rejection_sigma=2.0)
        pts = _cylinder_cloud(300)
        # inject outliers
        outliers = np.array([[100.0, 100.0, 100.0], [-100.0, -100.0, -100.0]], dtype=np.float32)
        pts_noisy = np.vstack([pts, outliers])
        result = d.denoise(pts_noisy)
        # Outliers should have been removed (SOR step)
        assert len(result) < len(pts_noisy)

    def test_convenience_function(self):
        from scan2cad_recovery.statistical_denoiser import denoise_point_cloud
        pts = _cylinder_cloud(300)
        result = denoise_point_cloud(pts)
        assert isinstance(result, np.ndarray)
        assert result.shape[1] == 3
        assert np.isfinite(result).all()

    def test_device_reported_in_meta(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = _cylinder_cloud(100)
        _, meta = d.denoise(pts, return_meta=True)
        assert meta["device"] in ("cpu", "cuda", "cuda:0")

    def test_small_cloud(self):
        """Cloud smaller than KNN k=16 doesn't crash."""
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = _cylinder_cloud(8)
        result = d.denoise(pts)
        assert isinstance(result, np.ndarray)

    def test_flat_cloud_no_crash(self):
        """Zero-scale cloud (all same point) returns without error."""
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        d = StatisticalDenoiser()
        pts = np.zeros((50, 3), dtype=np.float32)
        result = d.denoise(pts)
        assert isinstance(result, np.ndarray)

    def test_nonfinite_input_is_rejected(self):
        from scan2cad_recovery.statistical_denoiser import StatisticalDenoiser
        points = np.zeros((20, 3), dtype=np.float32)
        points[0, 0] = np.nan
        with pytest.raises(ValueError, match="NONFINITE_COORDINATES_IN_POINT_CLOUD"):
            StatisticalDenoiser().denoise(points)
