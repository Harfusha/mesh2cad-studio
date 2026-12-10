from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.adaptive.backends.surface_backends import _solve_cell_qef
from scan2cad_recovery.rust_geometry import solve_cell_qef_batch_rust

pytestmark = pytest.mark.unit


def test_rust_qef_batch_matches_numpy_for_rank_and_clamp_cases() -> None:
    rng = np.random.default_rng(20261129)
    cells = []
    for count in [1, 2, 3, 4, 8, 12] * 8:
        points = rng.uniform(-0.6, 0.6, size=(count, 6))[:, ::2]
        normals = rng.normal(size=(count, 6))[:, ::2]
        if count == 2:
            normals[:] = [0.0, 0.0, 1.0]
        bounds = (np.full(3, -0.2), np.full(3, 0.2))
        cells.append((points, normals, *bounds))

    expected = np.vstack(
        [_solve_cell_qef(points, normals, c_min, c_max) for points, normals, c_min, c_max in cells]
    )
    actual = solve_cell_qef_batch_rust(cells)
    if actual is None:
        pytest.skip("Rust QEF ABI is not built in this environment")

    assert actual.shape == (len(cells), 3)
    np.testing.assert_allclose(actual, expected, rtol=1e-7, atol=1e-7)


def test_rust_qef_batch_rejects_malformed_cells() -> None:
    valid = (np.zeros((1, 3)), np.ones((1, 3)), np.zeros(3), np.ones(3))
    malformed = (np.zeros((2, 3)), np.ones((1, 3)), np.zeros(3), np.ones(3))
    assert solve_cell_qef_batch_rust([valid, malformed]) is None

    nonfinite = (np.array([[np.nan, 0.0, 0.0]]), np.ones((1, 3)), np.zeros(3), np.ones(3))
    assert solve_cell_qef_batch_rust([nonfinite]) is None

    inverted_bounds = (np.zeros((1, 3)), np.ones((1, 3)), np.ones(3), np.zeros(3))
    assert solve_cell_qef_batch_rust([inverted_bounds]) is None
