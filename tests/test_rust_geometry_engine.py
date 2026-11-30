"""Unit tests for native Rust geometry accelerator bridge (§38)."""
from __future__ import annotations

import numpy as np
import pytest

import scan2cad_recovery.rust_geometry as rust_geometry
from scan2cad_recovery.rust_geometry import (
    batch_nearest_indices_rust,
    batch_nearest_deviations_fast,
    compute_bounding_box_fast,
    compute_plane_deviations_fast,
    fit_cylinder_ransac_fast,
    fit_sphere_ransac_fast,
    is_rust_available,
    plane_ransac_fast,
    rust_version,
    unique_voxel_first_indices,
    voxel_downsample_fast,
)

pytestmark = pytest.mark.unit


def test_native_voxel_downsample_falls_back_when_library_unavailable(monkeypatch):
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    assert rust_geometry.voxel_downsample_rust(np.array([[0.0, 0.0, 0.0]]), 1.0) is None


def test_native_voxel_downsample_falls_back_when_abi_rejects(monkeypatch):
    from types import SimpleNamespace

    fake = SimpleNamespace(s2c_rust_voxel_version=lambda: 2, s2c_rust_voxel_downsample=lambda *_: -1)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: fake)
    assert rust_geometry.voxel_downsample_rust(np.array([[0.0, 0.0, 0.0]]), 1.0) is None


def test_native_voxel_downsample_falls_back_for_empty_native_output(monkeypatch):
    from types import SimpleNamespace

    fake = SimpleNamespace(s2c_rust_voxel_version=lambda: 2, s2c_rust_voxel_downsample=lambda *_: 0)
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: fake)
    assert rust_geometry.voxel_downsample_rust(np.array([[0.0, 0.0, 0.0]]), 1.0) is None


def test_native_voxel_downsample_matches_ordered_accumulation():
    rng = np.random.default_rng(20261202)
    points = rng.normal(size=(5000, 3)) + [1000000.0, -1000000.0, 0.0]
    points[:20] = points[20:40]
    output = rust_geometry.voxel_downsample_rust(points, 0.25)
    if output is None:
        pytest.skip("native voxel ABI unavailable")
    keys = np.floor(points / 0.25).astype(np.int64)
    _, inverse = np.unique(keys, axis=0, return_inverse=True)
    counts = np.bincount(inverse)
    expected = np.column_stack([np.bincount(inverse, weights=points[:, axis]) for axis in range(3)]) / counts[:, None]
    np.testing.assert_array_equal(output, expected)


def test_native_voxel_downsample_matches_numpy_at_voxel_boundaries():
    values = np.arange(-100, 101, dtype=np.float64) * 0.1
    values = np.r_[np.nextafter(values, -np.inf), values, np.nextafter(values, np.inf)]
    points = np.column_stack((values, values[::-1], np.zeros(len(values))))
    result = rust_geometry.voxel_downsample_rust(points, 0.1)
    if result is None:
        pytest.skip("native voxel ABI unavailable")
    _, inverse = np.unique(np.floor(points / 0.1).astype(np.int64), axis=0, return_inverse=True)
    counts = np.bincount(inverse)
    expected = np.column_stack([np.bincount(inverse, weights=points[:, axis]) for axis in range(3)]) / counts[:, None]
    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize("size", [1e-8, 0.001, 0.1, 1.3, 1e4])
@pytest.mark.parametrize("offset", [0.0, 1e8, -1e8])
def test_native_voxel_boundaries_multiple_scales(size, offset):
    rng = np.random.default_rng(20261202)
    coordinates = rng.integers(-3000, 3000, 2000) * size + offset
    values = np.r_[np.nextafter(coordinates, -np.inf), coordinates, np.nextafter(coordinates, np.inf)]
    points = np.column_stack((values, np.roll(values, 1), np.roll(values, 2)))
    result = rust_geometry.voxel_downsample_rust(points, size)
    if result is None:
        pytest.skip("native voxel ABI unavailable")
    _, inverse = np.unique(np.floor(points / size).astype(np.int64), axis=0, return_inverse=True)
    counts = np.bincount(inverse)
    expected = np.column_stack([np.bincount(inverse, weights=points[:, axis]) for axis in range(3)]) / counts[:, None]
    np.testing.assert_array_equal(result, expected)


def test_native_voxel_downsample_is_stable_across_concurrent_calls():
    from concurrent.futures import ThreadPoolExecutor

    rng = np.random.default_rng(20261202)
    clouds = [rng.normal(size=(6000, 3)) + [i * 100.0, -i * 20.0, i] for i in range(4)]
    expected = [rust_geometry.voxel_downsample_rust(cloud, 0.125) for cloud in clouds]
    if any(item is None for item in expected):
        pytest.skip("native voxel ABI unavailable")
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda index: rust_geometry.voxel_downsample_rust(clouds[index % 4], 0.125), range(12)))
    for index, result in enumerate(results):
        np.testing.assert_array_equal(result, expected[index % 4])


def test_rust_version_and_availability() -> None:
    available = is_rust_available()
    assert available is True
    ver = rust_version()
    assert "Rust" in ver
    assert "Scan2CAD Native Geometry Core" in ver


def test_bounding_box_fast() -> None:
    pts = np.array([
        [0.0, 0.0, 0.0],
        [10.0, 20.0, 30.0],
        [-5.0, 5.0, 15.0],
    ], dtype=np.float64)

    res = compute_bounding_box_fast(pts)
    assert res["engine"] == "rust"
    assert res["min"] == [-5.0, 0.0, 0.0]
    assert res["max"] == [10.0, 20.0, 30.0]
    assert res["extents"] == [15.0, 20.0, 30.0]
    assert res["center"] == [2.5, 10.0, 15.0]


def test_voxel_downsample_fast() -> None:
    # Grid of points with small perturbations
    pts = np.array([
        [1.0, 1.0, 1.0],
        [1.1, 1.1, 1.1],
        [10.0, 10.0, 10.0],
        [10.05, 10.05, 10.05],
        [50.0, 50.0, 50.0],
    ], dtype=np.float64)

    down = voxel_downsample_fast(pts, voxel_size=2.0)
    assert len(down) == 3  # 3 distinct voxel clusters


def test_unique_voxel_first_indices_match_numpy_lexicographic_order() -> None:
    import scan2cad_recovery.rust_geometry as rust_geometry

    voxel_coords = np.array(
        [[1, 0, 0], [-1, 0, 0], [1, 0, 0], [0, -2, 1], [0, -2, 1]],
        dtype=np.int32,
    )

    assert hasattr(rust_geometry._get_rust_lib(), "s2c_rust_voxel_first_indices")
    indices = unique_voxel_first_indices(voxel_coords)

    np.testing.assert_array_equal(indices, [1, 3, 0])


def test_unique_voxel_first_indices_numpy_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import scan2cad_recovery.rust_geometry as rust_geometry

    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: None)
    coords = np.array([[0, 1, 0], [0, 1, 0], [-1, 0, 0]], dtype=np.int32)

    np.testing.assert_array_equal(unique_voxel_first_indices(coords), [2, 0])
    np.testing.assert_array_equal(
        unique_voxel_first_indices(np.empty((0, 3), dtype=np.int32)), []
    )


def test_packaged_rust_library_exposes_lod_kernel(monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    import scan2cad_recovery.rust_geometry as rust_geometry

    packaged_library = (
        Path(__file__).parents[1] / "scan2cad_recovery" / "scan2cad_geometry_core.dll"
    )
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: packaged_library)

    library = rust_geometry._get_rust_lib()

    assert library is not None
    assert hasattr(library, "s2c_rust_voxel_first_indices")
    np.testing.assert_array_equal(
        rust_geometry.unique_voxel_first_indices(
            np.array([[1, 0, 0], [-1, 0, 0]], dtype=np.int32)
        ),
        [1, 0],
    )


@pytest.mark.parametrize(
    "coords",
    [
        np.zeros((2, 2), dtype=np.int32),
        np.zeros((1, 3), dtype=np.float64),
        np.array([[np.iinfo(np.int32).max + 1, 0, 0]], dtype=np.int64),
    ],
)
def test_unique_voxel_first_indices_reject_invalid_input(coords: np.ndarray) -> None:
    with pytest.raises(ValueError):
        unique_voxel_first_indices(coords)


def test_voxel_downsample_is_deterministic_and_returns_centroids() -> None:
    pts = np.array([[0.10, 0.0, 0.0], [0.40, 0.0, 0.0], [-0.10, 0.0, 0.0]])

    first = voxel_downsample_fast(pts, voxel_size=1.0)
    second = voxel_downsample_fast(pts, voxel_size=1.0)

    np.testing.assert_allclose(first, [[-0.10, 0.0, 0.0], [0.25, 0.0, 0.0]])
    np.testing.assert_array_equal(first, second)


def test_voxel_downsample_boundary_parity_rust_and_numpy(monkeypatch: pytest.MonkeyPatch) -> None:
    # Mandatory audit check: x = 0.29 and 0.30 mm, step 0.1 mm
    pts_mandatory = np.array([[0.29, 0.0, 0.0], [0.30, 0.0, 0.0]], dtype=np.float64)
    rust_res = voxel_downsample_fast(pts_mandatory, voxel_size=0.1)
    assert len(rust_res) == 1
    np.testing.assert_allclose(rust_res, [[0.295, 0.0, 0.0]])

    # Force fallback to verify numpy path produces identical centroid
    monkeypatch.setattr("scan2cad_recovery.rust_geometry._RUST_LIB", None)
    monkeypatch.setattr("scan2cad_recovery.rust_geometry._find_rust_library", lambda: None)
    numpy_res = voxel_downsample_fast(pts_mandatory, voxel_size=0.1)
    np.testing.assert_allclose(numpy_res, rust_res)

    # Comprehensive boundary values, positive and negative coordinates, multiple voxel steps
    test_coords = [
        -1.00, -0.999, -0.50, -0.30, -0.29, -0.10, -0.001,
        0.0, 0.001, 0.099, 0.10, 0.101, 0.29, 0.30, 0.301, 0.50, 0.999, 1.00
    ]
    grid_pts = np.array([[c, -c * 0.5, c * 1.5] for c in test_coords], dtype=np.float64)
    for step in [0.05, 0.1, 0.25, 0.5, 1.0]:
        # Reset monkeypatch to test Rust
        monkeypatch.undo()
        res_rust = voxel_downsample_fast(grid_pts, voxel_size=step)

        # Force numpy fallback
        monkeypatch.setattr("scan2cad_recovery.rust_geometry._RUST_LIB", None)
        monkeypatch.setattr("scan2cad_recovery.rust_geometry._find_rust_library", lambda: None)
        res_numpy = voxel_downsample_fast(grid_pts, voxel_size=step)

        assert len(res_rust) == len(res_numpy), f"Count mismatch for voxel size {step}"
        np.testing.assert_allclose(res_rust, res_numpy, atol=1e-12, rtol=1e-12, err_msg=f"Centroid mismatch for step {step}")


@pytest.mark.parametrize("points", [np.zeros((2, 6)), np.array([[0.0, np.nan, 0.0]])])
def test_voxel_downsample_rejects_invalid_points(points: np.ndarray) -> None:
    with pytest.raises(ValueError):
        voxel_downsample_fast(points, voxel_size=1.0)


@pytest.mark.parametrize("voxel_size", [0.0, -1.0, float("inf"), float("nan")])
def test_voxel_downsample_rejects_invalid_voxel_size(voxel_size: float) -> None:
    with pytest.raises(ValueError):
        voxel_downsample_fast(np.zeros((1, 3)), voxel_size=voxel_size)


def test_plane_ransac_fast() -> None:
    # Flat horizontal plane points at z = 5.0 with small noise
    rng = np.random.default_rng(42)
    x = rng.uniform(-10, 10, 50)
    y = rng.uniform(-10, 10, 50)
    z = np.full_like(x, 5.0)

    # Add 5 outliers
    pts = np.column_stack([x, y, z])
    outliers = np.array([[0, 0, 100.0], [5, 5, 200.0]])
    all_pts = np.vstack([pts, outliers])

    normal, d, inliers = plane_ransac_fast(all_pts, distance_threshold=0.1, max_iterations=50)
    assert inliers >= 50
    assert abs(abs(normal[2]) - 1.0) < 1e-3


def test_fallback_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    pts = np.array([[0.0, 1.0, 2.0], [10.0, 20.0, 30.0]], dtype=np.float64)

    # Disable Rust lib to force fallback
    monkeypatch.setattr("scan2cad_recovery.rust_geometry._RUST_LIB", None)
    monkeypatch.setattr("scan2cad_recovery.rust_geometry._find_rust_library", lambda: None)

    assert is_rust_available() is False
    res = compute_bounding_box_fast(pts)
    assert res["engine"] == "numpy"
    assert res["min"] == [0.0, 1.0, 2.0]
    assert res["max"] == [10.0, 20.0, 30.0]


def test_cylinder_ransac_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    pts_list = []
    for z in [0.0, 5.0, 10.0, 15.0]:
        for deg in [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]:
            rad = np.radians(deg)
            pts_list.append([6.0 * np.cos(rad), 6.0 * np.sin(rad), z])
    pts = np.array(pts_list, dtype=np.float64)

    cyl = fit_cylinder_ransac_fast(pts, distance_threshold=0.1, max_iterations=50)
    assert cyl is not None
    assert abs(cyl["radius"] - 6.0) < 0.2
    assert abs(abs(cyl["axis"][2]) - 1.0) < 0.2
    assert cyl["inlier_count"] >= 30

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    fallback = fit_cylinder_ransac_fast(pts, distance_threshold=0.1, max_iterations=50)
    assert fallback is not None
    assert abs(fallback["radius"] - 6.0) < 0.2
    assert abs(abs(fallback["axis"][2]) - 1.0) < 0.2
    assert fallback["inlier_count"] >= 30


def test_plane_deviations_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    pts = np.array([
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 2.5],
        [0.0, 0.0, -1.5],
    ], dtype=np.float64)

    devs, stats = compute_plane_deviations_fast(pts, np.array([0.0, 0.0, 1.0]), 0.0)
    assert np.allclose(devs, [0.0, 2.5, -1.5])
    assert stats["min"] == -1.5
    assert stats["max"] == 2.5

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    fallback_devs, fallback_stats = compute_plane_deviations_fast(
        pts, np.array([0.0, 0.0, 1.0]), 0.0
    )
    np.testing.assert_array_equal(fallback_devs, devs)
    assert fallback_stats == stats


def test_sphere_ransac_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    pts_list = []
    center = np.array([5.0, -2.0, 3.0])
    r = 8.0
    for deg_lat in [-60.0, -30.0, 0.0, 30.0, 60.0]:
        for deg_lon in [0.0, 60.0, 120.0, 180.0, 240.0, 300.0]:
            lat = np.radians(deg_lat)
            lon = np.radians(deg_lon)
            d = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
            pts_list.append(center + r * d)
    pts = np.array(pts_list, dtype=np.float64)

    sphere = fit_sphere_ransac_fast(pts, distance_threshold=0.1, max_iterations=50)
    assert sphere is not None
    assert abs(sphere["radius"] - 8.0) < 0.2
    assert np.allclose(sphere["center"], center, atol=0.2)
    assert sphere["inlier_count"] >= 25

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    fallback = fit_sphere_ransac_fast(pts, distance_threshold=0.1, max_iterations=50)
    assert fallback is not None
    assert abs(fallback["radius"] - 8.0) < 0.2
    assert np.allclose(fallback["center"], center, atol=0.2)
    assert fallback["inlier_count"] >= 25


def test_batch_nearest_deviations_fast() -> None:
    ref_pts = np.array([
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0],
        [0.0, 10.0, 0.0],
    ], dtype=np.float64)
    query_pts = np.array([
        [0.0, 0.0, 1.0],
        [10.0, 2.0, 0.0],
    ], dtype=np.float64)

    dists, summary = batch_nearest_deviations_fast(query_pts, ref_pts, tolerance=1.5)
    assert np.allclose(dists, [1.0, 2.0], atol=1e-4)
    assert abs(summary["min_deviation_mm"] - 1.0) < 1e-4
    assert abs(summary["max_deviation_mm"] - 2.0) < 1e-4
    assert summary["inlier_count"] == 1
    assert summary["inlier_percent"] == 50.0


def test_batch_nearest_indices_rust_matches_scipy_when_native_available():
    from scipy.spatial import cKDTree

    rng = np.random.default_rng(20261130)
    ref_pts = rng.normal(size=(500, 3))
    ref_pts[1] = ref_pts[0]
    query_pts = rng.normal(size=(300, 3))
    query_pts[0] = ref_pts[0]

    native = batch_nearest_indices_rust(query_pts, ref_pts)
    if native is None:
        pytest.skip("Rust nearest-index ABI is unavailable")
    distances, indices = native
    expected_distances, expected_indices = cKDTree(ref_pts).query(query_pts, workers=1)
    np.testing.assert_allclose(distances, expected_distances, rtol=1e-12, atol=1e-12)
    np.testing.assert_array_equal(indices, expected_indices)


def test_large_nearest_batches_skip_slower_rust_index(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = np.random.default_rng(20261129)
    query_pts = rng.normal(size=(32, 3))
    ref_pts = rng.normal(size=(1001, 3))

    def unexpected_rust_load():
        pytest.fail("large nearest batches should use the faster SciPy index")

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", unexpected_rust_load)
    dists, summary = batch_nearest_deviations_fast(query_pts, ref_pts, tolerance=0.25)

    assert dists.shape == (len(query_pts),)
    assert summary["total_points"] == len(query_pts)


def test_batch_nearest_scipy_fallback_matches_native(monkeypatch: pytest.MonkeyPatch) -> None:
    query_pts = np.array([[0.0, 0.0, 1.0], [10.0, 2.0, 0.0]])
    ref_pts = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]])
    native_dists, native_summary = batch_nearest_deviations_fast(
        query_pts, ref_pts, tolerance=1.5
    )

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    scipy_dists, scipy_summary = batch_nearest_deviations_fast(
        query_pts, ref_pts, tolerance=1.5
    )

    np.testing.assert_allclose(scipy_dists, native_dists, rtol=1e-12, atol=1e-12)
    assert scipy_summary == native_summary
