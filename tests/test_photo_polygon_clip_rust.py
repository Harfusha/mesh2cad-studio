from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def _select_release_dll(
    monkeypatch: pytest.MonkeyPatch, rust_geometry: ModuleType
) -> None:
    release_dll = (
        Path(__file__).resolve().parents[1]
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if release_dll.is_file():
        monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: release_dll)
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)


def test_batched_rust_image_clipping_matches_python_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery.photo_projection import _clip_polygon_to_image
    from scan2cad_recovery import rust_geometry

    _select_release_dll(monkeypatch, rust_geometry)

    polygons = np.asarray(
        [
            [[0.2, 0.2], [0.8, 0.2], [0.5, 0.8], [np.nan, np.nan]],
            [[-0.4, 0.2], [0.6, 0.1], [0.7, 0.9], [-0.1, 0.8]],
            [[0.1, -0.3], [0.9, 0.4], [0.2, 1.2], [np.nan, np.nan]],
            [[-0.5, -0.5], [-0.2, -0.4], [-0.4, -0.1], [np.nan, np.nan]],
            [[0.0, 0.0], [1.2, 0.0], [1.2, 1.2], [0.0, 1.2]],
        ],
        dtype=np.float64,
    )
    depths = np.asarray(
        [
            [2.0, 3.0, 5.0, np.nan],
            [2.0, 4.0, 6.0, 3.0],
            [1.5, 2.5, 4.5, np.nan],
            [2.0, 3.0, 4.0, np.nan],
            [1.0, 2.0, 3.0, 4.0],
        ],
        dtype=np.float64,
    )
    counts = np.asarray([3, 4, 3, 3, 4], dtype=np.int32)

    result = rust_geometry.clip_polygons_to_image_rust(polygons, depths, counts)
    if result is None:
        pytest.skip("Rust clipping export unavailable in the selected geometry DLL")
    rust_uv, rust_depths, rust_counts = result

    assert np.all((rust_counts >= 0) & (rust_counts <= 8))
    assert rust_counts[3] == 0
    for index, count in enumerate(counts):
        expected_uv, expected_depth = _clip_polygon_to_image(
            polygons[index, :count], depths[index, :count]
        )
        actual_count = int(rust_counts[index])
        assert actual_count == len(expected_uv)
        np.testing.assert_allclose(
            rust_uv[index, :actual_count], expected_uv, rtol=0.0, atol=1e-14
        )
        np.testing.assert_allclose(
            rust_depths[index, :actual_count], expected_depth, rtol=1e-14, atol=0.0
        )


def test_fused_clip_raster_matches_separate_pass_and_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import rust_geometry

    _select_release_dll(monkeypatch, rust_geometry)
    polygons = np.asarray(
        [
            [[0.2, 0.2], [0.8, 0.2], [0.5, 0.8], [np.nan, np.nan]],
            [[-0.4, 0.2], [0.6, 0.1], [0.7, 0.9], [-0.1, 0.8]],
            [[-0.5, -0.5], [-0.2, -0.4], [-0.4, -0.1], [np.nan, np.nan]],
        ],
        dtype=np.float64,
    )
    depths = np.asarray(
        [[2.0, 3.0, 5.0, np.nan], [2.0, 4.0, 6.0, 3.0], [2.0, 3.0, 4.0, np.nan]],
        dtype=np.float64,
    )
    counts = np.asarray([3, 4, 3], dtype=np.int32)
    clipped = rust_geometry.clip_polygons_to_image_rust(polygons, depths, counts)
    if clipped is None:
        pytest.skip("Rust clipping export unavailable in the selected geometry DLL")
    clipped_uv, clipped_depths, clipped_counts = clipped

    triangles_uv = []
    triangles_depths = []
    for index, count in enumerate(clipped_counts):
        for fan in range(1, int(count) - 1):
            triangles_uv.append(clipped_uv[index, [0, fan, fan + 1]])
            triangles_depths.append(clipped_depths[index, [0, fan, fan + 1]])
    triangle_uv_array = np.asarray(triangles_uv, dtype=np.float64)
    triangle_depth_array = np.asarray(triangles_depths, dtype=np.float64)
    expected = np.full(64 * 24, np.inf, dtype=np.float64)
    expected_checks = rust_geometry.rasterize_triangles_depth_into_rust(
        triangle_uv_array,
        triangle_depth_array,
        64,
        48,
        2,
        expected,
        50_000,
    )
    assert expected_checks is not None

    actual = np.full_like(expected, np.inf)
    actual_checks = rust_geometry.clip_rasterize_polygons_to_image_rust(
        polygons, depths, counts, 64, 48, 2, actual, 50_000
    )
    if actual_checks is None:
        pytest.skip("Fused Rust clipping/raster export unavailable in the selected DLL")
    assert actual_checks == expected_checks
    np.testing.assert_array_equal(actual, expected)

    budget = expected_checks - 1
    expected_limited = np.full_like(expected, np.inf)
    expected_overrun = rust_geometry.rasterize_triangles_depth_into_rust(
        triangle_uv_array,
        triangle_depth_array,
        64,
        48,
        2,
        expected_limited,
        budget,
    )
    actual_limited = np.full_like(expected, np.inf)
    actual_overrun = rust_geometry.clip_rasterize_polygons_to_image_rust(
        polygons, depths, counts, 64, 48, 2, actual_limited, budget
    )
    assert actual_overrun is not None
    assert actual_overrun == expected_overrun
    assert actual_overrun > budget
    np.testing.assert_array_equal(actual_limited, expected_limited)
