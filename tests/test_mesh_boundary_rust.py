from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry
from scan2cad_recovery import auto_cleaning

pytestmark = pytest.mark.unit


def test_rust_boundary_successors_keep_python_edge_and_loop_order(monkeypatch):
    points = np.zeros((9, 3), dtype=np.float64)
    faces = np.array(
        [
            [0, 1, 4],
            [0, 4, 3],
            [1, 2, 5],
            [1, 5, 4],
            [3, 4, 7],
            [3, 7, 6],
            [4, 5, 8],
            [4, 8, 7],
        ],
        dtype=np.int64,
    )
    dispatch = auto_cleaning.mesh_boundary_successors_fast
    monkeypatch.setattr(auto_cleaning, "mesh_boundary_successors_fast", lambda *_: None)
    expected = auto_cleaning.find_mesh_boundary_loops(points, faces)
    monkeypatch.setattr(auto_cleaning, "mesh_boundary_successors_fast", dispatch)
    expected_order = [0, 3, 1, 2, 7, 6, 5, 8]
    actual = rust_geometry.mesh_boundary_successors_fast(faces, len(points))
    assert actual is not None
    successors, order = actual
    assert order.tolist() == expected_order
    assert auto_cleaning.find_mesh_boundary_loops(points, faces) == expected


def test_rust_boundary_bridge_falls_back_for_invalid_or_unavailable_native(monkeypatch):
    faces = np.array([[0, 1, 4]], dtype=np.int64)
    assert rust_geometry.mesh_boundary_successors_fast(faces, 4) is None
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    assert rust_geometry.mesh_boundary_successors_fast(faces, 5) is None
