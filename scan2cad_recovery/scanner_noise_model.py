"""Realistic optical 3D scanner noise model (Creality / Revopoint / EinScan style).

Simulates non-Gaussian surface jitter, grazing angle degradation,
specular dropouts, and structured light line-scan striping.
"""

from __future__ import annotations

import math
from typing import Any
import numpy as np


def apply_realistic_scanner_noise(
    points: np.ndarray,
    normals: np.ndarray | None = None,
    base_sigma_mm: float = 0.05,
    grazing_angle_penalty: bool = True,
    specular_dropout_rate: float = 0.02,
    striping_amplitude_mm: float = 0.02,
    striping_wavelength_mm: float = 5.0,
    random_seed: int | None = 42,
) -> dict[str, Any]:
    """Applies realistic optical scanner artifacts to clean point cloud.

    Args:
        points: (N, 3) float array of 3D point coordinates.
        normals: Optional (N, 3) float array of surface normal unit vectors.
        base_sigma_mm: Base standard deviation of sensor noise along line of sight.
        grazing_angle_penalty: Whether noise escalates on surfaces facing away from sensor (Z axis).
        specular_dropout_rate: Fraction of points dropped due to specular glare or low reflectivity.
        striping_amplitude_mm: Amplitude of structured-light / laser line triangulation ripple.
        striping_wavelength_mm: Spatial wavelength of the striping pattern in mm.
        random_seed: Seed for reproducible noise generation.

    Returns:
        Dict with "noisy_points", "dropped_indices", "applied_sigma_mean", "point_count".
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("points must be (N, 3) array")
    n_pts = len(pts)
    if n_pts == 0:
        return {
            "noisy_points": pts,
            "dropped_indices": [],
            "applied_sigma_mean": 0.0,
            "point_count": 0,
        }

    rng = np.random.default_rng(random_seed)

    # 1. Base noise with grazing angle penalty
    sensor_dir = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    if normals is not None and grazing_angle_penalty:
        n_arr = np.asarray(normals, dtype=np.float64)
        cos_theta = np.abs(np.clip(n_arr @ sensor_dir, -1.0, 1.0))
        # Grazing angle penalty: noise increases as cos(theta) -> 0, capped at 4x
        sigma_scale = 1.0 / np.clip(cos_theta, 0.25, 1.0)
    else:
        sigma_scale = np.ones(n_pts, dtype=np.float64)

    effective_sigmas = base_sigma_mm * sigma_scale
    noise = rng.normal(0.0, 1.0, size=(n_pts, 3)) * effective_sigmas[:, np.newaxis]

    noisy = pts + noise

    # 2. Line-scan / structured-light triangulation ripple along Y axis
    if striping_amplitude_mm > 0.0 and striping_wavelength_mm > 0.0:
        freq = 2.0 * math.pi / striping_wavelength_mm
        ripple = striping_amplitude_mm * np.sin(freq * pts[:, 1])
        noisy[:, 2] += ripple

    # 3. Specular dropouts
    dropped_mask = np.zeros(n_pts, dtype=bool)
    if specular_dropout_rate > 0.0:
        dropout_probs = rng.uniform(0.0, 1.0, size=n_pts)
        if normals is not None:
            # High specular reflection occurs when normal points directly at sensor
            cos_align = np.abs(
                np.clip(np.asarray(normals, dtype=np.float64) @ sensor_dir, -1.0, 1.0)
            )
            prob_threshold = specular_dropout_rate * (1.0 + 2.0 * (cos_align**4))
            dropped_mask = dropout_probs < prob_threshold
        else:
            dropped_mask = dropout_probs < specular_dropout_rate

    surviving_points = noisy[~dropped_mask]
    dropped_indices = np.where(dropped_mask)[0].tolist()

    return {
        "noisy_points": surviving_points,
        "dropped_indices": dropped_indices,
        "applied_sigma_mean": float(np.mean(effective_sigmas)),
        "point_count": len(surviving_points),
        "original_count": n_pts,
    }
