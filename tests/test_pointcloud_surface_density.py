import numpy as np

from scan2cad_recovery.pointcloud_surface import (
    _candidate_budget_for_density_regions,
    _candidate_pivot_radii,
    _local_spacing_profile,
)
import pytest
pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("region_count", "expected_budget"),
    [(1, 8), (4, 8), (8, 16), (9, 18), (16, 32), (40, 32)],
)
def test_large_scan_pivot_budget_scales_with_density_regions(
    region_count: int, expected_budget: int
) -> None:
    assert _candidate_budget_for_density_regions(region_count) == expected_budget


def test_mixed_density_scan_keeps_local_spacing_regions_in_radius_sweep() -> None:
    coarse_x, coarse_y = np.meshgrid(np.arange(12.0), np.arange(12.0), indexing="ij")
    dense_x, dense_y = np.meshgrid(
        50.0 + np.arange(12.0) * 0.1,
        np.arange(12.0) * 0.1,
        indexing="ij",
    )
    coarse = np.column_stack((coarse_x.ravel(), coarse_y.ravel(), np.zeros(coarse_x.size)))
    dense = np.column_stack((dense_x.ravel(), dense_y.ravel(), np.zeros(dense_x.size)))
    points = np.vstack((coarse, dense))

    neighbor_distances, profile = _local_spacing_profile(points)
    sweep = _candidate_pivot_radii(neighbor_distances, profile, diagonal=52.0)

    region_spacings = [region["p50_mm"] for region in profile["density_regions"]]
    assert any(spacing < 0.11 for spacing in region_spacings)
    assert any(spacing > 0.9 for spacing in region_spacings)
    assert any(radius < 0.2 for radius in sweep.radii)
    assert any(radius >= 1.0 for radius in sweep.radii)
