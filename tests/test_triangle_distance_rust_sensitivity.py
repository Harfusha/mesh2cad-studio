from __future__ import annotations

import os
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import rust_geometry, triangle_distance


pytestmark = pytest.mark.unit


def _sensitive_cases():
    points = np.array(
        [[0.2, 0.2, 1.0], [0.8, 0.4e-9, 1e-12], [0.5, 0.5, 1.0]],
        dtype=np.float64,
    )
    triangles = np.array(
        [
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1e-9, 0.0]],
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
        ],
        dtype=np.float64,
    )
    return points, triangles


def test_safe_adapter_uses_native_sensitivity_mask_without_rescanning(monkeypatch):
    points, triangles = _sensitive_cases()
    expected = triangle_distance.point_triangle_distances(points, triangles)
    mask = np.array([False, True, True])
    native = expected.copy()
    native[mask] = -1.0
    combined_calls = []
    fallback_sizes = []

    def combined(queries, faces):
        combined_calls.append((len(queries), len(faces)))
        return native.copy(), mask.copy()

    def old_native(*_args):
        pytest.fail("safe adapter called the legacy native kernel")

    reference = triangle_distance.point_triangle_distances

    def fallback(queries, faces):
        fallback_sizes.append(len(queries))
        return reference(queries, faces)

    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_with_sensitivity_rust",
        combined,
        raising=False,
    )
    monkeypatch.setattr(rust_geometry, "point_triangle_distances_rust", old_native)
    monkeypatch.setattr(triangle_distance, "point_triangle_distances", fallback)

    actual = triangle_distance.point_triangle_distances_safe(points, triangles)

    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)
    assert combined_calls == [(3, 3)]
    assert fallback_sizes == [2]


def test_safe_adapter_falls_back_to_legacy_native_when_mask_abi_is_absent(monkeypatch):
    points, triangles = _sensitive_cases()
    expected = triangle_distance.point_triangle_distances(points, triangles)
    mask = np.array([False, True, True])
    fallback_sizes = []

    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_with_sensitivity_rust",
        lambda *_args: None,
        raising=False,
    )
    monkeypatch.setattr(
        rust_geometry,
        "point_triangle_distances_rust",
        lambda _queries, _faces: expected.copy(),
    )
    reference = triangle_distance.point_triangle_distances

    def fallback(queries, faces):
        fallback_sizes.append(len(queries))
        return reference(queries, faces)

    monkeypatch.setattr(triangle_distance, "point_triangle_distances", fallback)

    actual = triangle_distance.point_triangle_distances_safe(points, triangles)

    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)
    assert fallback_sizes == [2]


def test_optional_mask_adapter_handles_legacy_library_without_symbol(monkeypatch):
    points, triangles = _sensitive_cases()
    legacy_library = SimpleNamespace(s2c_rust_point_triangle_distances=object())
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: legacy_library)

    assert rust_geometry.point_triangle_distances_with_sensitivity_rust(
        points, triangles
    ) is None


def test_rust_mask_abi_matches_safe_reference_for_degenerate_cases(monkeypatch):
    points, triangles = _sensitive_cases()
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    library = rust_geometry._get_rust_lib()
    if library is None or not hasattr(
        library, "s2c_rust_point_triangle_distances_with_sensitivity"
    ):
        pytest.skip("optional Rust point-triangle sensitivity ABI is unavailable")

    result = rust_geometry.point_triangle_distances_with_sensitivity_rust(
        points, triangles
    )
    assert result is not None
    distances, sensitive = result
    expected = triangle_distance.point_triangle_distances(points, triangles)

    np.testing.assert_array_equal(sensitive, [False, True, True])
    np.testing.assert_allclose(
        distances[~sensitive], expected[~sensitive], rtol=1e-12, atol=1e-12
    )
    actual_safe = triangle_distance.point_triangle_distances_safe(points, triangles)
    np.testing.assert_allclose(actual_safe, expected, rtol=1e-12, atol=1e-12)


def test_rust_mask_matches_threshold_and_overflow_classification(monkeypatch):
    eps = np.finfo(np.float64).eps
    tiny = np.finfo(np.float64).tiny
    below, at, above = np.sqrt(eps) * np.array([0.99, 1.0, 1.01])
    points = np.array(
        [
            [0.2, 0.2, 1.0],
            [0.8, below / 2.0, 1e-12],
            [0.8, at / 2.0, 1e-12],
            [0.8, above / 2.0, 1e-12],
            [1e150, 5e134, 1e134],
        ],
        dtype=np.float64,
    )
    triangles = np.array(
        [
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, below, 0.0]],
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, at, 0.0]],
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, above, 0.0]],
            [[0.0, 0.0, 0.0], [1e150, 0.0, 0.0], [1e150, 1e135, 0.0]],
        ],
        dtype=np.float64,
    )
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    library = rust_geometry._get_rust_lib()
    if library is None or not hasattr(
        library, "s2c_rust_point_triangle_distances_with_sensitivity"
    ):
        pytest.skip("optional Rust point-triangle sensitivity ABI is unavailable")

    result = rust_geometry.point_triangle_distances_with_sensitivity_rust(
        points, triangles
    )
    assert result is not None
    distances, sensitive = result
    ab = triangles[:, 1] - triangles[:, 0]
    ac = triangles[:, 2] - triangles[:, 0]
    with np.errstate(over="ignore", invalid="ignore"):
        normal = np.cross(ab, ac)
        normal_sq = np.einsum("ij,ij->i", normal, normal)
        edge_product = np.einsum("ij,ij->i", ab, ab) * np.einsum(
            "ij,ij->i", ac, ac
        )
        expected_sensitive = (
            ~np.isfinite(normal_sq)
            | ~np.isfinite(edge_product)
            | (normal_sq <= eps * np.maximum(edge_product, tiny))
        )
    expected_distances = triangle_distance.point_triangle_distances(
        points, triangles
    )

    np.testing.assert_array_equal(expected_sensitive, [False, True, True, False, True])
    np.testing.assert_array_equal(sensitive, expected_sensitive)
    np.testing.assert_allclose(
        distances[~sensitive], expected_distances[~sensitive], rtol=1e-12, atol=1e-12
    )
    actual_safe = triangle_distance.point_triangle_distances_safe(points, triangles)
    np.testing.assert_allclose(actual_safe, expected_distances, rtol=1e-12, atol=1e-12)


def test_rust_mask_abi_preserves_parallel_order_for_large_batch(monkeypatch):
    count = 65_536
    points = np.tile([0.25, 0.25, 0.125], (count, 1)).astype(np.float64)
    triangles = np.tile(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        (count, 1, 1),
    ).astype(np.float64)
    sensitive_ids = np.arange(0, count, 97)
    triangles[sensitive_ids, 2] = [1.0, 1e-9, 0.0]
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    library = rust_geometry._get_rust_lib()
    if library is None or not hasattr(
        library, "s2c_rust_point_triangle_distances_with_sensitivity"
    ):
        pytest.skip("optional Rust point-triangle sensitivity ABI is unavailable")

    result = rust_geometry.point_triangle_distances_with_sensitivity_rust(
        points, triangles
    )
    assert result is not None
    distances, sensitive = result
    expected = triangle_distance.point_triangle_distances(points, triangles)
    expected_sensitive = np.zeros(count, dtype=bool)
    expected_sensitive[sensitive_ids] = True

    np.testing.assert_allclose(distances, expected, rtol=1e-12, atol=1e-12)
    np.testing.assert_array_equal(sensitive, expected_sensitive)
