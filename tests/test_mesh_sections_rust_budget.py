from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import mesh_sections, rust_geometry

pytestmark = pytest.mark.unit


def test_small_2d_section_pair_budget_uses_exact_rust_minima(monkeypatch):
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_point_segment_distances_2d"):
        pytest.skip("Rust runtime DLL does not expose 2D point-to-segment minima yet")

    rng = np.random.default_rng(20261130)
    points = rng.random((512, 2))
    segments = rng.random((128, 2, 2))
    segments[0, 1] = segments[0, 0]
    segments[1, 1] = segments[1, 0] + [1e-15, 0.0]
    rust_result = rust_geometry.point_segment_distances_2d_rust(points, segments)
    assert rust_result is not None

    calls = []
    native = rust_geometry.point_segment_distances_2d_rust

    def observed_rust(points_arg, segments_arg):
        calls.append((points_arg.shape, segments_arg.shape))
        return native(points_arg, segments_arg)

    monkeypatch.setattr(rust_geometry, "point_segment_distances_2d_rust", observed_rust)
    actual = mesh_sections._sampled_distances(points, segments, 65_536)
    assert calls == [((512, 2), (128, 2, 2))]
    np.testing.assert_array_equal(actual, rust_result)

    calls.clear()
    mesh_sections._sampled_distances(points, segments, 65_535)
    assert calls == []

    monkeypatch.setattr(
        rust_geometry, "point_segment_distances_2d_rust", lambda *_: None
    )
    fallback = mesh_sections._sampled_distances(points, segments, 65_536)
    np.testing.assert_array_equal(fallback, rust_result)


def test_medium_2d_section_pair_budget_uses_rust_with_exact_parity(monkeypatch):
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_point_segment_distances_2d"):
        pytest.skip("Rust runtime DLL does not expose 2D point-to-segment minima yet")

    rng = np.random.default_rng(20261201)
    points = rng.uniform(-1.0, 1.0, (257, 2))
    segments = rng.uniform(-1.0, 1.0, (256, 2, 2))
    native = rust_geometry.point_segment_distances_2d_rust
    expected = native(points, segments)
    assert expected is not None

    monkeypatch.setattr(
        rust_geometry, "point_segment_distances_2d_rust", lambda *_: None
    )
    aabb = mesh_sections._sampled_distances(points, segments, 1_000_000)
    np.testing.assert_array_equal(aabb, expected)

    calls = []

    def observed_rust(points_arg, segments_arg):
        calls.append((points_arg.shape, segments_arg.shape))
        return native(points_arg, segments_arg)

    monkeypatch.setattr(rust_geometry, "point_segment_distances_2d_rust", observed_rust)
    actual = mesh_sections._sampled_distances(points, segments, 1_000_000)
    assert calls == [((257, 2), (256, 2, 2))]
    np.testing.assert_array_equal(actual, aabb)


def test_parallel_rust_segment_distance_ffi_is_reentrant_and_exact(monkeypatch):
    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if test_library:
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
        monkeypatch.setattr(
            rust_geometry, "_find_rust_library", lambda: Path(test_library)
        )
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_point_segment_distances_2d"):
        pytest.skip("Rust runtime DLL does not expose 2D point-to-segment minima yet")

    rng = np.random.default_rng(20261130)
    points = rng.random((2048, 2))
    segments = rng.random((128, 2, 2))
    native = rust_geometry.point_segment_distances_2d_rust
    expected = native(points, segments)
    assert expected is not None

    with monkeypatch.context() as patch:
        patch.setattr(
            rust_geometry, "point_segment_distances_2d_rust", lambda *_: None
        )
        fallback = mesh_sections._sampled_distances(points, segments, 262_144)
    np.testing.assert_array_equal(fallback, expected)

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(native, points, segments) for _ in range(4)]
    for future in futures:
        np.testing.assert_array_equal(future.result(), expected)
