from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import torch

from scan2cad_recovery import gpu_metrology, rust_geometry
from scan2cad_recovery.photo_projection import _rasterize_triangle_samples
from scan2cad_recovery.triangle_distance import point_triangle_distance

pytestmark = pytest.mark.unit


def test_rust_triangle_depth_updates_match_numpy_rasterizer(monkeypatch):
    assert hasattr(rust_geometry, "rasterize_triangle_depth_into_rust")
    assert hasattr(rust_geometry, "rasterize_triangle_samples_rust")
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_rasterize_triangle_depth"):
        pytest.skip("Rust runtime DLL does not expose triangle depth rasterization yet")

    triangles = [
        (
            np.array([[0.12, 0.08], [0.92, 0.18], [0.24, 0.91]]),
            np.array([1.0, 2.0, 3.0]),
        ),
        (
            np.array([[0.24, 0.91], [0.92, 0.18], [0.12, 0.08]]),
            np.array([3.0, 2.0, 1.0]),
        ),
        (
            np.array([[0.4, 0.4], [0.4, 0.4], [0.4, 0.4]]),
            np.array([1.0, 1.0, 1.0]),
        ),
        (
            np.array([[-0.2, 0.2], [0.2, 0.2], [0.1, 1.2]]),
            np.array([0.5, 0.75, 1.25]),
        ),
    ]
    image_width, image_height, sample_step = 17, 13, 3
    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    expected = np.full(grid_width * grid_height, np.inf, dtype=np.float64)
    actual = expected.copy()
    expected[0] = actual[0] = 0.25

    for uv, depth in triangles:
        cells, depths, checks = _rasterize_triangle_samples(
            uv, depth, image_width, image_height, sample_step
        )
        rust_samples = rust_geometry.rasterize_triangle_samples_rust(
            uv, depth, image_width, image_height, sample_step
        )
        assert rust_samples is not None
        rust_cells, rust_depths, sample_checks = rust_samples
        assert sample_checks == checks
        np.testing.assert_array_equal(rust_cells, cells)
        np.testing.assert_array_equal(rust_depths, depths)
        np.minimum.at(expected, cells, depths)
        rust_checks = rust_geometry.rasterize_triangle_depth_into_rust(
            uv, depth, image_width, image_height, sample_step, actual
        )
        assert rust_checks == checks

    np.testing.assert_array_equal(actual, expected)

    aliased_uv = np.array([[0.1, 0.1], [0.9, 0.1], [0.1, 0.9]])
    aliased_output = aliased_uv.reshape(-1)
    before_alias_call = aliased_uv.copy()
    assert (
        rust_geometry.rasterize_triangle_depth_into_rust(
            aliased_uv, np.array([1.0, 2.0, 3.0]), 3, 2, 1, aliased_output
        )
        is None
    )
    np.testing.assert_array_equal(aliased_uv, before_alias_call)


def test_rust_triangle_depth_batch_matches_scalar_and_stops_at_budget(monkeypatch):
    assert hasattr(rust_geometry, "rasterize_triangles_depth_into_rust")
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_rasterize_triangles_depth"):
        pytest.skip(
            "Rust runtime DLL does not expose batched triangle rasterization yet"
        )

    triangles_uv = np.array(
        [
            [[0.12, 0.08], [0.92, 0.18], [0.24, 0.91]],
            [[0.2, 0.1], [0.7, 0.2], [0.1, 0.8]],
            [[0.4, 0.4], [0.4, 0.4], [0.4, 0.4]],
        ],
        dtype=np.float64,
    )
    triangle_depths = np.array(
        [[1.0, 2.0, 3.0], [0.5, 0.75, 1.25], [1.0, 1.0, 1.0]],
        dtype=np.float64,
    )
    width, height, step = 17, 13, 3
    cell_count = ((width + step - 1) // step) * ((height + step - 1) // step)
    expected = np.full(cell_count, np.inf, dtype=np.float64)
    checks = 0
    for uv, depths in zip(triangles_uv, triangle_depths, strict=True):
        scalar_checks = rust_geometry.rasterize_triangle_depth_into_rust(
            uv, depths, width, height, step, expected
        )
        assert scalar_checks is not None
        checks += scalar_checks

    actual = np.full(cell_count, np.inf, dtype=np.float64)
    assert (
        rust_geometry.rasterize_triangles_depth_into_rust(
            triangles_uv, triangle_depths, width, height, step, actual, 10_000
        )
        == checks
    )
    np.testing.assert_array_equal(actual, expected)

    budget_limited = np.full(cell_count, np.inf, dtype=np.float64)
    first_reference = np.full(cell_count, np.inf, dtype=np.float64)
    first_checks = rust_geometry.rasterize_triangle_depth_into_rust(
        triangles_uv[0], triangle_depths[0], width, height, step, first_reference
    )
    assert first_checks is not None and first_checks > 0
    expected_limited = first_reference.copy()
    second_checks = rust_geometry.rasterize_triangle_depth_into_rust(
        triangles_uv[1], triangle_depths[1], width, height, step, expected_limited
    )
    assert second_checks is not None and second_checks > 0
    limited_checks = rust_geometry.rasterize_triangles_depth_into_rust(
        triangles_uv,
        triangle_depths,
        width,
        height,
        step,
        budget_limited,
        first_checks,
    )
    assert limited_checks == first_checks + second_checks
    np.testing.assert_array_equal(budget_limited, expected_limited)


def test_rust_indexed_point_triangle_minima_match_paired_reference(monkeypatch):
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [2.0, 0.0, 1.0],
            [2.0, 0.0, 1.0],
            [2.0, 0.0, 1.0],
            [0.0, 0.0, 2.0],
            [1.0, 0.0, 2.0],
            [0.0, 1.0, 2.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [3, 4, 5], [6, 7, 8]], dtype=np.int64)
    points = np.array(
        [[0.25, 0.25, 1.0], [2.0, 2.0, 3.0], [0.5, 0.5, 0.0]],
        dtype=np.float64,
    )
    query_ids = np.array([0, 0, 1, 1, 2, 2], dtype=np.int64)
    face_ids = np.array([0, 2, 1, 0, 2, 1], dtype=np.int64)
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_indexed_point_triangle_minima"):
        pytest.skip("Rust runtime DLL does not expose indexed triangle minima yet")
    expected = np.full(len(points), np.inf, dtype=np.float64)
    paired = rust_geometry.point_triangle_distances_rust(
        points[query_ids], vertices[faces[face_ids]]
    )
    assert paired is not None
    np.minimum.at(expected, query_ids, paired)

    actual = np.full(len(points), np.inf, dtype=np.float64)
    assert rust_geometry.point_triangle_minima_indexed_rust(
        points, vertices, faces, query_ids, face_ids, actual
    )
    np.testing.assert_array_equal(actual, expected)

    invalid_query_ids = query_ids.copy()
    invalid_query_ids[-1] = len(points)
    before = actual.copy()
    assert not rust_geometry.point_triangle_minima_indexed_rust(
        points, vertices, faces, invalid_query_ids, face_ids, actual
    )
    np.testing.assert_array_equal(actual, before)


def test_cpu_deviation_uses_rust_paired_triangle_batch(monkeypatch):
    triangle = np.array(
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
        dtype=np.float64,
    )
    calls = []

    def rust_batch(points, triangles):
        calls.append((points.copy(), triangles.copy()))
        return np.full(len(points), 0.25, dtype=np.float64)

    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_rust",
        rust_batch,
        raising=False,
    )
    monkeypatch.setattr(
        rust_geometry, "point_triangle_minima_indexed_rust", lambda *_: None
    )
    result = gpu_metrology.GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
        np.array([[0.5, 0.5, 0.25], [0.75, 0.25, 0.5]]),
        triangle,
        np.array([[0, 1, 2]]),
    )

    np.testing.assert_allclose(result["distances"], [0.25, 0.25])
    assert len(calls) == 1
    assert calls[0][0].shape == (2, 3)
    assert calls[0][1].shape == (2, 3, 3)


def test_cpu_deviation_splits_native_batches_at_pair_budget(monkeypatch):
    triangle = np.array(
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
        dtype=np.float64,
    )
    calls = []

    def rust_batch(points, triangles):
        calls.append(len(points))
        return np.full(len(points), 0.25, dtype=np.float64)

    monkeypatch.setattr(gpu_metrology, "CPU_POINT_TRIANGLE_PAIR_BATCH_LIMIT", 1)
    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_rust",
        rust_batch,
        raising=False,
    )
    monkeypatch.setattr(
        rust_geometry, "point_triangle_minima_indexed_rust", lambda *_: None
    )
    result = gpu_metrology.GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
        np.array([[0.5, 0.5, 0.25], [0.75, 0.25, 0.5]]),
        triangle,
        np.array([[0, 1, 2]]),
    )

    np.testing.assert_allclose(result["distances"], [0.25, 0.25])
    assert calls == [1, 1]


def test_cpu_deviation_chunks_oversized_single_query(monkeypatch):
    triangle = np.array(
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
        dtype=np.float64,
    )
    calls = []

    def rust_batch(points, triangles):
        calls.append(len(points))
        return np.full(len(points), 0.25, dtype=np.float64)

    monkeypatch.setattr(gpu_metrology, "CPU_POINT_TRIANGLE_PAIR_BATCH_LIMIT", 1)
    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_rust",
        rust_batch,
        raising=False,
    )
    monkeypatch.setattr(
        rust_geometry, "point_triangle_minima_indexed_rust", lambda *_: None
    )
    result = gpu_metrology.GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
        np.array([[0.5, 0.5, 0.25]]),
        triangle,
        np.array([[0, 1, 2], [0, 1, 2]]),
    )

    np.testing.assert_allclose(result["distances"], [0.25])
    assert calls == [1, 1]


def test_cpu_deviation_keeps_python_fallback_when_rust_is_unavailable(monkeypatch):
    triangle = np.array(
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
        dtype=np.float64,
    )
    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_rust",
        lambda *_: None,
        raising=False,
    )
    result = gpu_metrology.GPUMetrologyInspector(
        device=torch.device("cpu")
    ).compute_deviation(np.array([[0.5, 0.5, 0.25]]), triangle, np.array([[0, 1, 2]]))

    np.testing.assert_allclose(result["distances"], [0.25])


def test_cpu_deviation_uses_native_abi_when_candidate_library_is_available(monkeypatch):
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if not test_library:
        pytest.skip("candidate Rust DLL was not supplied")
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: Path(test_library))
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [0.0, 2.0, 0.0],
            [5.0, 0.0, 0.0],
            [7.0, 0.0, 0.0],
            [5.0, 2.0, 0.0],
        ],
        dtype=np.float64,
    )
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    point = np.array([[0.5, 0.5, 0.25]], dtype=np.float64)

    result = gpu_metrology.GPUMetrologyInspector(
        device=torch.device("cpu")
    ).compute_deviation(point, vertices, faces)
    expected = min(point_triangle_distance(point[0], vertices[face]) for face in faces)

    assert result["execution_backend"] == "cpu"
    np.testing.assert_allclose(result["distances"], [expected], rtol=1e-12, atol=1e-12)


def test_rust_point_triangle_batch_matches_degenerate_and_region_cases(monkeypatch):
    triangles = np.array(
        [
            [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
            [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
            [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
            [[1e-9, 0.0, 0.0], [0.0, 1e-9, 0.0], [0.0, 0.0, 1e-9]],
        ],
        dtype=np.float64,
    )
    points = np.array(
        [
            [0.5, 0.5, 3.0],
            [2.0, 2.0, 0.0],
            [-1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 0.0, 0.0],
        ],
        dtype=np.float64,
    )
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    actual = rust_geometry.point_triangle_distances_rust(points, triangles)
    if actual is None:
        pytest.skip("Rust point-triangle ABI is unavailable")
    expected = np.array(
        [
            point_triangle_distance(point, triangle)
            for point, triangle in zip(points, triangles)
        ]
    )

    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)


def test_rust_point_triangle_large_batch_preserves_parallel_output_order(monkeypatch):
    count = 65_536
    indices = np.arange(count, dtype=np.float64)
    x = indices % 97
    y = indices % 53
    points = np.column_stack((x + 0.25, y + 0.25, np.full(count, 0.125)))
    triangles = np.empty((count, 3, 3), dtype=np.float64)
    triangles[:, 0] = np.column_stack((x, y, np.zeros(count)))
    triangles[:, 1] = np.column_stack((x + 1.0, y, np.zeros(count)))
    triangles[:, 2] = np.column_stack((x, y + 1.0, np.zeros(count)))

    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    distances = rust_geometry.point_triangle_distances_rust(points, triangles)

    assert distances is not None
    np.testing.assert_array_equal(distances, np.full(count, 0.125))
