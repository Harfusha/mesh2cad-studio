from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def _python_reference(coords, axes, resolution):
    width = resolution - 1
    cells = {}
    for edge_id, (axis, coord) in enumerate(zip(axes, coords)):
        other_axes = [index for index in (0, 1, 2) if index != axis]
        ix, iy, iz = map(int, coord)
        for first_offset in (0, -1):
            for second_offset in (0, -1):
                cell = [ix, iy, iz]
                cell[other_axes[0]] += first_offset
                cell[other_axes[1]] += second_offset
                x, y, z = cell
                if 0 <= x < width and 0 <= y < width and 0 <= z < width:
                    key = (x * width + y) * width + z
                    cells.setdefault(key, []).append(edge_id)
    keys = np.asarray(list(cells), dtype=np.int32)
    offsets = np.r_[0, np.cumsum([len(edges) for edges in cells.values()])].astype(np.int32)
    edge_ids = np.asarray([edge for edges in cells.values() for edge in edges], dtype=np.int32)
    return keys, offsets, edge_ids


def test_rust_qef_edge_cell_groups_match_python_order_and_boundary_filtering():
    from scan2cad_recovery.rust_geometry import qef_edge_cell_groups_rust

    rng = np.random.default_rng(20261129)
    resolution = 8
    axes = rng.integers(0, 3, size=320, dtype=np.int32)
    coords = rng.integers(0, resolution, size=(len(axes), 3), dtype=np.int32)
    coords[np.arange(len(axes)), axes] = rng.integers(0, resolution - 1, len(axes))
    coords[:6] = [[0, 0, 0], [0, 6, 7], [7, 0, 6], [6, 7, 0], [0, 3, 3], [6, 6, 6]]
    axes[:6] = [0, 1, 2, 0, 1, 2]
    expected = _python_reference(coords, axes, resolution)

    actual = qef_edge_cell_groups_rust(coords, axes, resolution)

    if actual is None:
        pytest.skip("Rust edge-grouping ABI is not built")
    for actual_array, expected_array in zip(actual, expected):
        np.testing.assert_array_equal(actual_array, expected_array)


def test_rust_qef_edge_cell_groups_reject_malformed_inputs():
    from scan2cad_recovery.rust_geometry import qef_edge_cell_groups_rust

    assert qef_edge_cell_groups_rust(np.zeros((2, 2)), np.zeros(2), 8) is None
    assert qef_edge_cell_groups_rust(np.zeros((2, 3)), np.zeros(1), 8) is None
    assert qef_edge_cell_groups_rust(np.zeros((2, 3)), np.full(2, 3), 8) is None
    assert qef_edge_cell_groups_rust(np.zeros((2, 3)), np.zeros(2), 1) is None
    assert qef_edge_cell_groups_rust(np.array([[2**40, 0, 0]]), np.array([0]), 8) is None
    assert qef_edge_cell_groups_rust(np.zeros((1, 3)), np.array([0]), 2**31 - 1) is None
    assert qef_edge_cell_groups_rust(np.zeros((1, 3)), np.array([2**40]), 8) is None


def test_rust_qef_face_emission_matches_python_order_orientation_and_missing_cells():
    from scan2cad_recovery.rust_geometry import qef_dual_contouring_faces_rust

    resolution = 5
    width = resolution - 1
    coords = np.array(
        [[2, 2, 2], [1, 2, 2], [2, 1, 2], [2, 2, 1], [0, 1, 1]],
        dtype=np.int32,
    )
    axes = np.array([0, 1, 2, 0, 2], dtype=np.int32)
    negative = np.array([True, False, True, False, True])
    vertex_ids = np.arange(width**3, dtype=np.int32)
    vertex_ids[[0, 5, 21]] = -1

    expected = []
    for (ix, iy, iz), axis, u_neg in zip(coords, axes, negative):
        if axis == 0:
            if iy == 0 or iz == 0:
                continue
            cells = [(ix, iy - 1, iz - 1), (ix, iy, iz - 1), (ix, iy, iz), (ix, iy - 1, iz)]
        elif axis == 1:
            if ix == 0 or iz == 0:
                continue
            cells = [(ix - 1, iy, iz - 1), (ix - 1, iy, iz), (ix, iy, iz), (ix, iy, iz - 1)]
        else:
            if ix == 0 or iy == 0:
                continue
            cells = [(ix - 1, iy - 1, iz), (ix, iy - 1, iz), (ix, iy, iz), (ix - 1, iy, iz)]
        q = [vertex_ids[(x * width + y) * width + z] for x, y, z in cells]
        if any(index < 0 for index in q):
            continue
        i0, i1, i2, i3 = map(int, q)
        expected.extend(
            [(i0, i1, i2), (i0, i2, i3)]
            if u_neg
            else [(i0, i2, i1), (i0, i3, i2)]
        )

    actual = qef_dual_contouring_faces_rust(
        coords, axes, negative, vertex_ids, resolution
    )
    if actual is None:
        pytest.skip("compiled Rust DLL lacks QEF face-emission ABI")
    np.testing.assert_array_equal(actual, np.asarray(expected, dtype=np.int32))


def test_rust_qef_face_emission_rejects_malformed_shapes():
    from scan2cad_recovery.rust_geometry import qef_dual_contouring_faces_rust

    assert qef_dual_contouring_faces_rust(
        np.zeros((2, 2)), np.zeros(2), np.zeros(2), np.zeros(8), 3
    ) is None
    assert qef_dual_contouring_faces_rust(
        np.zeros((1, 3)), np.zeros(1), np.zeros(1), np.zeros(7), 3
    ) is None


def test_rust_grouped_qef_matches_existing_batch_solver():
    from scan2cad_recovery.rust_geometry import (
        qef_cell_grouped_rust,
        solve_cell_qef_batch_rust,
    )

    rng = np.random.default_rng(20261129)
    resolution = 4
    width = resolution - 1
    points = rng.normal(size=(12, 3))
    normals = rng.normal(size=(12, 3))
    edge_ids = np.array([0, 2, 5, 1, 3, 4, 7, 9], dtype=np.int32)
    offsets = np.array([0, 3, 6, 8], dtype=np.int32)
    cell_keys = np.array([0, 17, 25], dtype=np.int64)
    origin = np.array([-1.0, 2.0, -3.0])
    cell_size = np.array([0.2, 0.3, 0.4])
    margin = 0.02 * cell_size
    coords = np.column_stack(
        (cell_keys // (width * width), cell_keys // width % width, cell_keys % width)
    )
    bounds = [
        (
            origin + coord * cell_size + margin,
            origin + coord * cell_size + cell_size - margin,
        )
        for coord in coords
    ]
    cells = [
        (
            points[edge_ids[offsets[i] : offsets[i + 1]]],
            normals[edge_ids[offsets[i] : offsets[i + 1]]],
            *bounds[i],
        )
        for i in range(len(cell_keys))
    ]
    expected = solve_cell_qef_batch_rust(cells)
    actual = qef_cell_grouped_rust(
        points, normals, cell_keys, offsets, edge_ids, origin, cell_size, margin, resolution
    )
    if actual is None:
        pytest.skip("compiled Rust DLL lacks grouped QEF ABI")
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)


def test_rust_grouped_qef_rejects_malformed_inputs():
    from scan2cad_recovery.rust_geometry import qef_cell_grouped_rust

    args = (
        np.zeros((2, 3)),
        np.zeros((2, 3)),
        np.array([0]),
        np.array([0, 2]),
        np.array([0, 1]),
        np.zeros(3),
        np.ones(3),
        np.full(3, 0.02),
        3,
    )
    assert qef_cell_grouped_rust(np.zeros((2, 2)), *args[1:]) is None
    assert qef_cell_grouped_rust(*args[:3], np.array([0, 1]), *args[4:]) is None


def test_dual_contouring_uses_the_rust_edge_grouping_result(monkeypatch):
    from scan2cad_recovery.adaptive.backends import surface_backends
    from scan2cad_recovery.rust_geometry import qef_edge_cell_groups_rust

    axis = np.linspace(-1.0, 1.0, 9)
    points, normals = [], []
    for normal_axis in range(3):
        other_axes = [index for index in range(3) if index != normal_axis]
        for sign in (-1.0, 1.0):
            grid_a, grid_b = np.meshgrid(axis, axis, indexing="ij")
            face = np.zeros((grid_a.size, 3), dtype=np.float64)
            face[:, normal_axis] = sign
            face[:, other_axes[0]] = grid_a.ravel()
            face[:, other_axes[1]] = grid_b.ravel()
            points.append(face)
            normals.append(np.tile(np.eye(3)[normal_axis] * sign, (len(face), 1)))
    points, normals = np.vstack(points), np.vstack(normals)
    calls = []

    def spy(coords, axes, resolution):
        calls.append((len(coords), resolution))
        return qef_edge_cell_groups_rust(coords, axes, resolution)

    monkeypatch.setattr(surface_backends, "qef_edge_cell_groups_rust", spy, raising=False)
    mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=16)

    assert calls and calls[0][0] > 0
    assert mesh.is_watertight
    monkeypatch.setattr(surface_backends, "qef_edge_cell_groups_rust", lambda *_: None)
    monkeypatch.setattr(surface_backends, "qef_dual_contouring_faces_rust", lambda *_: None)
    fallback_mesh = surface_backends.run_qef_dual_contouring(points, normals, resolution=16)
    np.testing.assert_array_equal(mesh.vertices, fallback_mesh.vertices)
    np.testing.assert_array_equal(mesh.faces, fallback_mesh.faces)
