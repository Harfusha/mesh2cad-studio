from __future__ import annotations

import numpy as np
import pytest
from scipy.spatial import cKDTree

from scan2cad_recovery.adaptive.backends import surface_backends

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_batched_local_normal_kernel_matches_per_point_covariance(dtype):
    points = np.random.default_rng(187).normal(size=(256, 3)).astype(dtype)
    neighbors = cKDTree(points).query(points, k=12)[1]
    expected = np.empty_like(points)
    for index, row in enumerate(neighbors):
        centered = points[row] - points[row].mean(axis=0)
        expected[index] = np.linalg.eigh(np.cov(centered.T))[1][:, 0]

    actual = surface_backends._estimate_local_normals(points, neighbors)

    agreement = np.abs(np.einsum("ij,ij->i", expected, actual))
    angles = np.degrees(np.arccos(np.clip(agreement, 0.0, 1.0)))
    assert np.isfinite(actual).all()
    np.testing.assert_allclose(np.linalg.norm(actual, axis=1), 1.0, atol=1e-12)
    tolerance = 0.05 if dtype is np.float32 else 1e-4
    assert np.max(angles) <= tolerance
