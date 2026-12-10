import os
from pathlib import Path

import numpy as np
import pytest

import scan2cad_recovery.adaptive.evidence_map as evidence_map_module
from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _load_test_geometry_library(monkeypatch):
    library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    if library:
        from scan2cad_recovery import rust_geometry

        path = Path(library).resolve(strict=True)
        monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: path)
        monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)



def _observation(points, observation_id="rust-aggregate"):
    return Observation(
        id=observation_id,
        asset_hash=f"{observation_id}-hash",
        source_kind="FERRET_SCAN",
        samples=points,
    )


def test_measured_ingest_uses_native_welford_and_matches_python(monkeypatch):
    pattern = np.array(
        [[0.25, 0.2, 0.1], [0.75, 0.4, 0.3], [2.25, 0.4, 0.1]],
        dtype=np.float32,
    )
    points = np.tile(pattern, (5500, 1))
    original_points = points.copy()
    expected = EvidenceMap(voxel_size_mm=2.0)
    expected.add_observation(_observation(points.copy()), carve_free_space=False)
    expected_voxels = list(expected.voxels.values())
    aggregates = (
        np.asarray([voxel.coord for voxel in expected_voxels], dtype=np.int32),
        np.asarray([voxel.mean_position for voxel in expected_voxels], dtype=np.float32),
        np.asarray([voxel.welford_m2 for voxel in expected_voxels], dtype=np.float64),
        np.asarray([voxel.point_count for voxel in expected_voxels], dtype=np.uintp),
    )
    expected_capped = EvidenceMap(voxel_size_mm=2.0, max_voxels=1)
    expected_capped.add_observation(
        _observation(points.copy(), "capped"), carve_free_space=False
    )
    calls = []

    def native(points_arg, coords_arg):
        calls.append((len(points_arg), len(coords_arg)))
        return aggregates

    monkeypatch.setattr(evidence_map_module, "voxel_welford_rust", native, raising=False)
    actual = EvidenceMap(voxel_size_mm=2.0)
    actual_observation = _observation(points)
    actual.add_observation(actual_observation, carve_free_space=False)

    assert calls == [(len(points), len(points))]
    assert np.array_equal(actual_observation.samples, original_points)
    assert list(actual.voxels) == list(expected.voxels)
    np.testing.assert_allclose(
        actual.get_surface_cloud(), expected.get_surface_cloud(), rtol=1e-6, atol=1e-8
    )
    for coord, expected_voxel in expected.voxels.items():
        actual_voxel = actual.voxels[coord]
        assert actual_voxel.point_count == expected_voxel.point_count
        np.testing.assert_allclose(
            actual_voxel.mean_position, expected_voxel.mean_position,
            rtol=1e-6, atol=1e-8,
        )
        assert actual_voxel.welford_m2 == pytest.approx(
            expected_voxel.welford_m2, rel=1e-6, abs=1e-7
        )
        assert actual_voxel.variance == pytest.approx(
            expected_voxel.variance, rel=1e-6, abs=1e-7
        )
        assert actual_voxel.confidence == pytest.approx(
            expected_voxel.confidence, rel=1e-6, abs=1e-8
        )
        assert actual_voxel.observation_ids == expected_voxel.observation_ids
        assert actual_voxel.evidence_kinds == expected_voxel.evidence_kinds

    actual_capped = EvidenceMap(voxel_size_mm=2.0, max_voxels=1)
    actual_capped.add_observation(
        _observation(points.copy(), "capped"), carve_free_space=False
    )
    assert len(calls) == 2
    assert actual_capped.dropped_new_voxels == expected_capped.dropped_new_voxels
    assert list(actual_capped.voxels) == list(expected_capped.voxels)
    for coord, expected_voxel in expected_capped.voxels.items():
        actual_voxel = actual_capped.voxels[coord]
        assert actual_voxel.point_count == expected_voxel.point_count
        np.testing.assert_allclose(
            actual_voxel.mean_position, expected_voxel.mean_position,
            rtol=1e-6, atol=1e-8,
        )


def test_measured_ingest_skips_native_welford_below_crossover(monkeypatch):
    def unexpected_native(*args):
        raise AssertionError("native aggregation must stay off below crossover")

    monkeypatch.setattr(
        evidence_map_module, "voxel_welford_rust", unexpected_native, raising=False
    )
    points = np.tile(np.array([[0.25, 0.2, 0.1]], dtype=np.float32), (8192, 1))

    EvidenceMap().add_observation(
        _observation(points, "below-crossover"), carve_free_space=False
    )


@pytest.mark.parametrize("delta", [0.0, 1e-10])
def test_float64_cloud_uses_native_welford_without_downcasting(monkeypatch, delta):
    calls = []

    def native(points_arg, coords_arg):
        calls.append((len(points_arg), len(coords_arg)))
        return None

    monkeypatch.setattr(evidence_map_module, "voxel_welford_rust", native)
    point = np.array([[0.25, 0.2, 0.1]], dtype=np.float32).astype(np.float64)
    point[0, 0] += delta
    points = np.tile(point, (16_384, 1))
    EvidenceMap().add_observation(
        _observation(points, f"float64-{delta}"), carve_free_space=False
    )

    assert len(calls) == 1


def test_measured_ingest_skips_native_welford_when_map_already_has_voxels(monkeypatch):
    calls = []
    monkeypatch.setattr(
        evidence_map_module,
        "voxel_welford_rust",
        lambda *args: calls.append(args),
        raising=False,
    )
    evidence = EvidenceMap()
    evidence.add_observation(
        _observation(np.array([[50.0, 0.0, 0.0]], dtype=np.float32), "seed"),
        carve_free_space=False,
    )
    points = np.tile(
        np.array([[0.25, 0.2, 0.1], [2.25, 0.4, 0.1]], dtype=np.float32),
        (8192, 1),
    )

    evidence.add_observation(
        _observation(points, "incremental"), carve_free_space=False
    )

    assert calls == []


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_packaged_rust_welford_matches_python_fallback(monkeypatch, dtype):
    from scan2cad_recovery import rust_geometry

    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_voxel_welford_f64"):
        if os.environ.get("SCAN2CAD_TEST_RUST_DLL"):
            pytest.fail("The selected geometry library is missing the float64 Welford export")
        pytest.skip("Float64 Rust Welford export is not present in the packaged library")

    pattern = np.array(
        [[0.25, 0.2, 0.1], [0.75, 0.4, 0.3], [2.25, 0.4, 0.1]],
        dtype=dtype,
    )
    points = np.tile(pattern, (5500, 1))
    if dtype == np.float64:
        points[0, 0] += 1e-10
    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    expected = EvidenceMap(voxel_size_mm=2.0)
    expected.add_observation(_observation(points.copy(), "packaged"), carve_free_space=False)

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: lib)
    calls = []
    native = evidence_map_module.voxel_welford_rust

    def counted(points_arg, coords_arg):
        result = native(points_arg, coords_arg)
        calls.append(result is not None)
        return result

    monkeypatch.setattr(evidence_map_module, "voxel_welford_rust", counted)
    actual = EvidenceMap(voxel_size_mm=2.0)
    actual.add_observation(_observation(points.copy(), "packaged"), carve_free_space=False)

    assert calls == [True]
    assert list(actual.voxels) == list(expected.voxels)
    np.testing.assert_allclose(
        actual.get_surface_cloud(), expected.get_surface_cloud(), rtol=0.0, atol=1e-8
    )
    for coord, expected_voxel in expected.voxels.items():
        actual_voxel = actual.voxels[coord]
        assert actual_voxel.point_count == expected_voxel.point_count
        np.testing.assert_allclose(
            actual_voxel.mean_position,
            expected_voxel.mean_position,
            rtol=0.0,
            atol=0.0,
        )
        assert actual_voxel.welford_m2 == pytest.approx(
            expected_voxel.welford_m2, rel=2e-15, abs=1e-14
        )
        assert actual_voxel.confidence == pytest.approx(
            expected_voxel.confidence, rel=2e-15, abs=1e-15
        )


def test_voxel_ingest_preserves_small_motion_after_many_large_offset_samples(monkeypatch):
    pattern = np.array(
        [[249999.0, 249999.0, 249999.0], [249999.125, 249999.0, 249999.0]],
        dtype=np.float32,
    )
    points = np.repeat(pattern, 9000, axis=0)
    actual = EvidenceMap(voxel_size_mm=2.0)
    actual.add_observation(_observation(points, "large-offset"), carve_free_space=False)

    with monkeypatch.context() as fallback:
        fallback.setattr(evidence_map_module, "voxel_welford_rust", lambda *args: None)
        expected = EvidenceMap(voxel_size_mm=2.0)
        expected.add_observation(_observation(points, "large-offset"), carve_free_space=False)

    assert list(actual.voxels) == list(expected.voxels)
    [actual_voxel] = actual.voxels.values()
    [expected_voxel] = expected.voxels.values()
    np.testing.assert_array_equal(actual_voxel.mean_position, expected_voxel.mean_position)
    assert actual_voxel.welford_m2 == expected_voxel.welford_m2
    assert actual_voxel.variance == expected_voxel.variance
