import numpy as np
import pytest

from scan2cad_recovery.pointcloud_surface import (
    _candidate_pivot_radii,
    _local_spacing_profile,
)


def _density_mixture():
    dense_axis = np.arange(10, dtype=np.float64) * 0.1
    sparse_axis = np.arange(10, dtype=np.float64) * 0.8
    dense = np.stack(np.meshgrid(dense_axis, dense_axis, [0.0]), axis=-1).reshape(-1, 3)
    sparse = np.stack(np.meshgrid(sparse_axis, sparse_axis, [0.0]), axis=-1).reshape(-1, 3)
    sparse += [10.0, 0.0, 0.0]
    return np.concatenate((dense, sparse))


def _profile_and_radii(points):
    neighbor_distances, profile = _local_spacing_profile(points)
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    radii = _candidate_pivot_radii(neighbor_distances, profile, diagonal).radii
    return profile, radii


def test_mixed_density_cloud_keeps_dense_and_sparse_pivot_scales():
    profile, radii = _profile_and_radii(_density_mixture())
    regional_spacing = sorted(region["p50_mm"] for region in profile["density_regions"])

    assert len(regional_spacing) >= 2
    assert regional_spacing[0] == pytest.approx(0.1)
    assert regional_spacing[-1] == pytest.approx(0.8)
    assert any(radius == pytest.approx(0.1) for radius in radii)
    assert any(radius == pytest.approx(0.8) for radius in radii)


def test_mixed_density_profile_is_translation_and_order_invariant():
    points = _density_mixture()
    translated = points + np.array([1_000_000.0, -2_000_000.0, 3_000_000.0])
    permuted = points[np.random.default_rng(20261113).permutation(len(points))]

    base_profile, base_radii = _profile_and_radii(points)
    translated_profile, translated_radii = _profile_and_radii(translated)
    permuted_profile, permuted_radii = _profile_and_radii(permuted)

    base_spacing = sorted(region["p50_mm"] for region in base_profile["density_regions"])
    for profile in (translated_profile, permuted_profile):
        spacing = sorted(region["p50_mm"] for region in profile["density_regions"])
        np.testing.assert_allclose(spacing, base_spacing, rtol=1e-6, atol=1e-7)
    np.testing.assert_allclose(translated_radii, base_radii, rtol=1e-6, atol=1e-7)
    np.testing.assert_allclose(permuted_radii, base_radii, rtol=1e-6, atol=1e-7)


def test_sampled_spacing_profile_is_exactly_order_invariant():
    rng = np.random.default_rng(20261114)
    dense = rng.normal(scale=0.25, size=(700, 3))
    sparse = rng.normal(scale=1.8, size=(700, 3)) + [20.0, 0.0, 0.0]
    points = np.concatenate((dense, sparse))
    permuted = points[rng.permutation(len(points))]
    translated = points + np.array([1_000_000.0, -2_000_000.0, 3_000_000.0])

    base_spacing, base_profile = _local_spacing_profile(points, sample_limit=128)
    permuted_spacing, permuted_profile = _local_spacing_profile(permuted, sample_limit=128)
    translated_spacing, translated_profile = _local_spacing_profile(translated, sample_limit=128)

    np.testing.assert_array_equal(np.sort(permuted_spacing), np.sort(base_spacing))
    np.testing.assert_allclose(np.sort(translated_spacing), np.sort(base_spacing), rtol=1e-6, atol=1e-8)
    base_regions = sorted(region["p50_mm"] for region in base_profile["density_regions"])
    permuted_regions = sorted(region["p50_mm"] for region in permuted_profile["density_regions"])
    translated_regions = sorted(region["p50_mm"] for region in translated_profile["density_regions"])
    np.testing.assert_array_equal(permuted_regions, base_regions)
    np.testing.assert_allclose(translated_regions, base_regions, rtol=1e-6, atol=1e-8)


def test_radius_sweep_has_a_hard_budget_and_keeps_scale_extremes():
    regions = [
        {"p50_mm": 0.01 * 1.05**index, "p90_mm": 0.011 * 1.05**index}
        for index in range(80)
    ]
    profile = {"density_regions": regions, "density_region_origin_mm": [0.0, 0.0, 0.0]}

    sweep = _candidate_pivot_radii(np.array([0.01, 0.9]), profile, diagonal=1000.0)
    radii = sweep.radii

    assert len(radii) <= 32
    assert sweep.candidate_count_before_budget == 480
    assert sweep.truncated
    assert radii[0] == pytest.approx(0.01)
    assert radii[-1] == pytest.approx(0.011 * 1.05**79 * 1.8)
