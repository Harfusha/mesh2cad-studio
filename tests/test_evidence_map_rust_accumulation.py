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


def _map_for_overlapping_update():
    evidence = EvidenceMap(voxel_size_mm=2.0, max_voxels=3)
    seed = _observation(np.array([[0.2, 0.1, 0.1], [4.1, 0.1, 0.1]]), "seed")
    seed.covariance = 0.125
    evidence.add_observation(seed, carve_free_space=False)
    return evidence


def _overlapping_scan():
    # The first new voxel is deliberately later in lexicographic order than
    # the second one. The capacity limit must keep the first one.
    pattern = np.array([[8.1, 0.1, 0.1], [0.6, 0.1, 0.1], [2.4, 0.1, 0.1], [4.3, 0.1, 0.1]])
    return _observation(np.tile(pattern, (4500, 1)), "overlap")


def test_overlapping_update_attempts_native_and_falls_back_cleanly(monkeypatch):
    attempted = []

    def declined(points, codes, statistics, counts):
        attempted.append((len(points), len(counts)))
        statistics.fill(np.nan)
        counts.fill(0)
        return False

    monkeypatch.setattr(evidence_map_module, "voxel_welford_update_available", lambda: True, raising=False)
    monkeypatch.setattr(evidence_map_module, "voxel_welford_update_rust", declined, raising=False)
    evidence = _map_for_overlapping_update()
    evidence.add_observation(_overlapping_scan(), carve_free_space=False)

    assert attempted == [(18_000, 4)]
    assert list(evidence.voxels) == [(0, 0, 0), (2, 0, 0), (4, 0, 0)]
    assert evidence.dropped_new_voxels == 4500
    assert evidence.voxels[(0, 0, 0)].point_count == 4501
    assert evidence.voxels[(0, 0, 0)].sensor_variance > 0


def test_overlapping_update_keeps_free_space_conflict_order(monkeypatch):
    def forbidden(*args):
        pytest.fail("Native update must not reorder the measured/free-space conflict")

    monkeypatch.setattr(evidence_map_module, "voxel_welford_update_available", lambda: True, raising=False)
    monkeypatch.setattr(evidence_map_module, "voxel_welford_update_rust", forbidden, raising=False)
    evidence = _map_for_overlapping_update()
    voxel = evidence.voxels[(0, 0, 0)]
    voxel.state = evidence_map_module.VoxelState.KNOWN_FREE_SPACE
    evidence.add_observation(_overlapping_scan(), carve_free_space=False)
    assert voxel.conflict_count == 1
    assert evidence.conflicts == [
        {"coord": (0, 0, 0), "obs_id": "overlap", "reason": "MEASURED_SURFACE_IN_CARVED_FREE_SPACE"}
    ]


def test_packaged_overlap_update_matches_python_state(monkeypatch):
    from scan2cad_recovery import rust_geometry

    library = rust_geometry._get_rust_lib()
    if library is None or not hasattr(library, "s2c_rust_voxel_welford_update_f64"):
        if os.environ.get("SCAN2CAD_TEST_RUST_DLL"):
            pytest.fail("The selected geometry library is missing the incremental float64 Welford export")
        pytest.skip("Incremental float64 Rust Welford export is not present in the packaged library")

    expected = _map_for_overlapping_update()
    with monkeypatch.context() as fallback:
        fallback.setattr(evidence_map_module, "voxel_welford_update_available", lambda: False)
        regions = expected.add_observation(_overlapping_scan(), carve_free_space=False)

    actual = _map_for_overlapping_update()
    calls = []
    native = evidence_map_module.voxel_welford_update_rust

    def counted(*args):
        result = native(*args)
        calls.append(result)
        return result

    monkeypatch.setattr(evidence_map_module, "voxel_welford_update_rust", counted)
    assert actual.add_observation(_overlapping_scan(), carve_free_space=False) == regions
    assert calls == [True]
    assert list(actual.voxels) == list(expected.voxels)
    assert actual.dropped_new_voxels == expected.dropped_new_voxels == 4500
    assert actual.obs_to_regions == expected.obs_to_regions
    assert actual.dirty_regions == expected.dirty_regions
    for key, reference in expected.voxels.items():
        voxel = actual.voxels[key]
        np.testing.assert_array_equal(voxel.mean_position, reference.mean_position)
        assert voxel.point_count == reference.point_count
        assert voxel.sensor_variance == reference.sensor_variance
        assert voxel.source_observation_ids == reference.source_observation_ids
        assert voxel.independent_groups == reference.independent_groups
        assert voxel.observation_ids == reference.observation_ids
        assert voxel.evidence_kinds == reference.evidence_kinds
        assert voxel.confidence == pytest.approx(reference.confidence, rel=2e-15, abs=1e-14)
        assert voxel.welford_m2 == pytest.approx(reference.welford_m2, rel=2e-15, abs=1e-14)
