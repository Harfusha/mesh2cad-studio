from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.geometry import GeometryError, fit_point_cloud_circular_section
pytestmark = pytest.mark.unit


def _cloud_with_two_sections():
    angles = np.linspace(0.0, 2.0 * np.pi, 96, endpoint=False)
    section = np.column_stack((3.0 + 5.0 * np.cos(angles), -2.0 + 5.0 * np.sin(angles), np.zeros_like(angles)))
    other = section.copy()
    other[:, 2] = 4.0
    return np.vstack((section, other))


def test_point_cloud_circle_section_selects_observed_slice_and_keeps_source_indices():
    cloud = _cloud_with_two_sections()

    feature = fit_point_cloud_circular_section(
        cloud,
        plane_origin_mm=np.asarray([0.0, 0.0, 0.0]),
        plane_normal=np.asarray([0.0, 0.0, 1.0]),
        slice_tolerance_mm=0.01,
        fit_tolerance_mm=0.001,
    )

    assert feature["status"] == "PROPOSED"
    assert feature["fit_basis"] == "POINT_CLOUD_OBSERVED_CROSS_SECTION"
    assert feature["center_mm"] == pytest.approx([3.0, -2.0, 0.0])
    assert feature["radius_mm"] == pytest.approx(5.0)
    assert feature["support_point_indices"] == list(range(96))


def test_point_cloud_circle_section_id_is_stable_under_input_order():
    cloud = _cloud_with_two_sections()
    options = dict(
        plane_origin_mm=np.asarray([0.0, 0.0, 0.0]),
        plane_normal=np.asarray([0.0, 0.0, 2.0]),
        slice_tolerance_mm=0.01,
        fit_tolerance_mm=0.001,
    )

    first = fit_point_cloud_circular_section(cloud, **options)
    reordered = fit_point_cloud_circular_section(cloud[::-1], **options)

    assert first["feature_id"] == reordered["feature_id"]
    assert first["support_point_indices"] == list(range(96))
    assert reordered["support_point_indices"] == list(range(96, 192))


def test_point_cloud_circle_section_refuses_thin_or_invalid_sections():
    cloud = _cloud_with_two_sections()

    with pytest.raises(GeometryError, match="INSUFFICIENT_POINT_CLOUD_SECTION_SUPPORT"):
        fit_point_cloud_circular_section(
            cloud,
            plane_origin_mm=np.asarray([0.0, 0.0, 2.0]),
            plane_normal=np.asarray([0.0, 0.0, 1.0]),
            slice_tolerance_mm=0.01,
            fit_tolerance_mm=0.001,
        )
    with pytest.raises(GeometryError, match="INVALID_POINT_CLOUD_SECTION_PLANE"):
        fit_point_cloud_circular_section(
            cloud,
            plane_origin_mm=np.zeros(3),
            plane_normal=np.zeros(3),
            slice_tolerance_mm=0.01,
            fit_tolerance_mm=0.001,
        )
