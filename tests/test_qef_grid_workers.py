from __future__ import annotations

import os

import numpy as np
import pytest
import scipy.spatial

from scan2cad_recovery.adaptive.backends import surface_backends

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "resolution,cpus,size,expected",
    [
        (16, 16, 3072, 1),
        (24, 16, 3072, 2),
        (32, 16, 3072, 4),
        (32, 1, 3072, 1),
        (32, 16, 64, 1),
    ],
)
def test_qef_grid_worker_policy_preserves_mesh(
    monkeypatch, resolution, cpus, size, expected
):
    rng = np.random.default_rng(42)
    points = rng.normal(size=(size, 3))
    points /= np.linalg.norm(points, axis=1, keepdims=True)
    original = scipy.spatial.KDTree
    observed = []
    force_serial = False

    class ObservedTree(original):
        def query(self, x, *args, **kwargs):
            if len(x) == resolution**3:
                observed.append(kwargs.get("workers", 1))
                if force_serial:
                    kwargs["workers"] = 1
            return super().query(x, *args, **kwargs)

    monkeypatch.setattr(scipy.spatial, "KDTree", ObservedTree)
    monkeypatch.setattr(os, "cpu_count", lambda: cpus)
    parallel = surface_backends.run_qef_dual_contouring(points, points, resolution)
    force_serial = True
    serial = surface_backends.run_qef_dual_contouring(points, points, resolution)
    assert observed == [expected, expected]
    np.testing.assert_array_equal(parallel.vertices, serial.vertices)
    np.testing.assert_array_equal(parallel.faces, serial.faces)
