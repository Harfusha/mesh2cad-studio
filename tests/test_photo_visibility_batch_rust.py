from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.unit


def test_batched_visibility_matches_scalar_raster_samples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import rust_geometry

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

    triangles_uv = np.asarray(
        [
            [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
            [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
            [[2.0, 2.0], [3.0, 2.0], [2.5, 3.0]],
        ],
        dtype=np.float64,
    )
    depths = np.asarray([[1.0] * 3, [2.0] * 3, [1.0] * 3], dtype=np.float64)
    occlusion = np.full(64 * 48, np.inf, dtype=np.float64)
    first = rust_geometry.rasterize_triangle_samples_rust(
        triangles_uv[0], depths[0], 64, 48, 2
    )
    if first is None:
        pytest.skip("Rust triangle raster export unavailable in the selected DLL")
    cells, sample_depths, _ = first
    occlusion[cells] = sample_depths

    result = rust_geometry.classify_triangle_visibility_batch_rust(
        triangles_uv, depths, 64, 48, 2, occlusion, 50_000
    )
    if result is None:
        pytest.skip("Rust visibility batch export unavailable in the selected DLL")
    total_checks, visible, hidden = result

    expected_visible = []
    expected_hidden = []
    expected_checks = 0
    for triangle_uv, triangle_depth in zip(triangles_uv, depths, strict=True):
        samples = rust_geometry.rasterize_triangle_samples_rust(
            triangle_uv, triangle_depth, 64, 48, 2
        )
        assert samples is not None
        cells, face_depths, checks = samples
        expected_checks += checks
        if not len(cells):
            expected_visible.append(False)
            expected_hidden.append(False)
            continue
        nearest = occlusion[cells]
        tolerance = np.maximum(1e-4, face_depths * 1e-4)
        expected_visible.append(
            bool(
                np.all(
                    np.isfinite(nearest) & (np.abs(face_depths - nearest) <= tolerance)
                )
            )
        )
        expected_hidden.append(
            bool(np.all(np.isfinite(nearest) & (face_depths > nearest + tolerance)))
        )

    assert total_checks == expected_checks
    np.testing.assert_array_equal(visible, expected_visible)
    np.testing.assert_array_equal(hidden, expected_hidden)
    assert visible.tolist() == [True, False, False]
    assert hidden.tolist() == [False, True, False]

    limited = rust_geometry.classify_triangle_visibility_batch_rust(
        triangles_uv[:1], depths[:1], 64, 48, 2, occlusion, 0
    )
    assert limited is not None and limited[0] > 0
