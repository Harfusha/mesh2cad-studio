"""Statistical outlier removal behind the legacy denoiser API."""

from __future__ import annotations

from typing import Any

import numpy as np


class LearnedDenoiser:
    """Compatibility API; no trained neural weights are bundled or applied."""

    def __init__(
        self,
        noise_scale: float = 0.5,
        n_refine_passes: int = 2,
        outlier_rejection_sigma: float = 3.0,
    ) -> None:
        self.noise_scale = noise_scale
        self.n_refine_passes = n_refine_passes
        self.outlier_rejection_sigma = outlier_rejection_sigma
        self._device = "cpu"

    def _statistical_outlier_removal(self, points: np.ndarray) -> np.ndarray:
        if len(points) < 10:
            return points
        from scipy.spatial import cKDTree  # type: ignore[import-untyped]

        tree = cKDTree(points)
        k = min(16, len(points) - 1)
        distances, _ = tree.query(points, k=k + 1)
        mean_distances = distances[:, 1:].mean(axis=1)
        sigma = float(mean_distances.std())
        if sigma < 1e-9:
            return points
        mask = (
            mean_distances
            < mean_distances.mean() + self.outlier_rejection_sigma * sigma
        )
        return points[mask] if np.any(mask) else points

    def denoise(
        self,
        points: np.ndarray,
        return_meta: bool = False,
    ) -> np.ndarray | tuple[np.ndarray, dict[str, Any]]:
        pts = np.asarray(points, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3:
            raise ValueError("POINTS_MUST_HAVE_SHAPE_N_BY_3")
        if not np.isfinite(pts).all():
            raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

        cleaned = self._statistical_outlier_removal(pts)
        if not return_meta:
            return cleaned
        return cleaned, {
            "n_input": len(pts),
            "n_outliers_removed": len(pts) - len(cleaned),
            "n_output": len(cleaned),
            "n_refine_passes": 0,
            "device": self._device,
            "method": "statistical_outlier_removal",
            "model_available": False,
        }

    def simulate_and_denoise(
        self,
        clean_points: np.ndarray,
        noise_std: float | None = None,
    ) -> dict[str, Any]:
        clean = np.asarray(clean_points, dtype=np.float32)
        rng = np.random.default_rng(0)
        noisy = clean + rng.normal(
            0, self.noise_scale if noise_std is None else noise_std, clean.shape
        ).astype(np.float32)
        denoised = self.denoise(noisy)
        assert isinstance(denoised, np.ndarray)
        from scipy.spatial import cKDTree  # type: ignore[import-untyped]

        clean_tree = cKDTree(clean)
        noisy_to_clean, _ = clean_tree.query(noisy)
        rmse_input = float(np.sqrt(np.mean(noisy_to_clean**2)))
        if len(denoised) > 0:
            denoised_to_clean, _ = clean_tree.query(denoised)
            denoised_tree = cKDTree(denoised)
            clean_to_denoised, _ = denoised_tree.query(clean)
            rmse_output = float(
                np.sqrt(
                    0.5
                    * (
                        float(np.mean(denoised_to_clean**2))
                        + float(np.mean(clean_to_denoised**2))
                    )
                )
            )
        else:
            rmse_output = float("inf")
        return {
            "rmse_input": rmse_input,
            "rmse_output": rmse_output,
            "improvement_pct": (rmse_input - rmse_output)
            / max(rmse_input, 1e-12)
            * 100.0,
            "denoised": denoised,
            "device": self._device,
            "method": "statistical_outlier_removal",
            "model_available": False,
        }


def denoise_point_cloud(
    points: np.ndarray,
    noise_scale: float = 0.5,
    n_passes: int = 2,
    outlier_sigma: float = 3.0,
) -> np.ndarray:
    """Run deterministic statistical outlier removal through the legacy API."""
    result = LearnedDenoiser(noise_scale, n_passes, outlier_sigma).denoise(points)
    assert isinstance(result, np.ndarray)
    return result
