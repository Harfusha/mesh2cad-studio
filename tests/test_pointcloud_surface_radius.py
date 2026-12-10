import math

import numpy as np
import pytest

from scan2cad_recovery.pointcloud_surface import reconstruct_point_cloud_surface
pytestmark = pytest.mark.unit


pytest.importorskip("pymeshlab")


def _fibonacci_sphere(point_count: int, scale: float) -> np.ndarray:
    indices = np.arange(point_count, dtype=np.float64)
    z = 1.0 - 2.0 * (indices + 0.5) / point_count
    angle = math.pi * (3.0 - math.sqrt(5.0)) * indices
    radius = np.sqrt(1.0 - z * z)
    return scale * np.column_stack((radius * np.cos(angle), radius * np.sin(angle), z))


def _fibonacci_cap(point_count: int, scale: float, minimum_z: float) -> np.ndarray:
    indices = np.arange(point_count, dtype=np.float64)
    z = 1.0 - (1.0 - minimum_z) * (indices + 0.5) / point_count
    angle = math.pi * (3.0 - math.sqrt(5.0)) * indices
    radius = np.sqrt(1.0 - z * z)
    return scale * np.column_stack((radius * np.cos(angle), radius * np.sin(angle), z))


@pytest.mark.parametrize(
    "scale",
    [
        0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0,
        10.0, 25.4, 30.0, 100.0, 300.0, 1_000.0, 10_000.0,
    ],
)
def test_uniform_point_scan_survives_spacing_derived_pivot_radius(scale: float) -> None:
    points = _fibonacci_sphere(5_000, scale)

    vertices, faces, report = reconstruct_point_cloud_surface(points)

    assert len(vertices) >= 2_500
    assert len(faces) >= 5_000
    assert report["input_point_count"] == 5_000
    assert report["used_point_count"] >= 2_500
    assert report["boundary_edge_count"] <= 8
    assert report["nonmanifold_edge_count"] == 0
    assert report["unknown_regions"] == "unobserved_surface_is_not_invented"
    assert report["execution"]["surface_reconstruction"] == "CPU_PYMESHLAB_BALL_PIVOTING"
    assert set(report["stage_timings_seconds"]) == {
        "spacing_estimation", "normal_estimation", "surface_reconstruction", "total"
    }
    assert all(value >= 0 for value in report["stage_timings_seconds"].values())


def test_partial_point_scan_keeps_unobserved_cap_open() -> None:
    points = _fibonacci_cap(5_000, 1.0, minimum_z=-0.2)

    vertices, faces, report = reconstruct_point_cloud_surface(points)

    assert len(vertices) >= 2_500
    assert len(faces) >= 5_000
    assert report["boundary_edge_count"] > 0
    assert report["nonmanifold_edge_count"] == 0
    assert report["unknown_regions"] == "unobserved_surface_is_not_invented"
