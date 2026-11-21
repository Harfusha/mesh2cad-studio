import numpy as np
import pytest

from scan2cad_recovery.scan_units import normalize_scan_points

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("unit", "scale", "coordinates"),
    [("mm", 1.0, 80.0), ("cm", 10.0, 8.0), ("m", 1000.0, 0.08)],
)
def test_equivalent_physical_scan_units_normalize_to_same_mm(unit, scale, coordinates):
    points = np.array([[coordinates, 0, 0], [0, coordinates / 2, 0], [0, 0, coordinates / 16]])
    normalized = normalize_scan_points(
        points,
        scale_mm_per_source_unit=scale,
        source_coordinate_unit=unit,
        calibration_provenance={"reference_id": "physical-reference"},
        calibration_uncertainty_mm=0.02,
    )

    assert normalized.status == "READY"
    assert normalized.source_coordinate_unit == unit.upper()
    assert normalized.canonical_mm_points[0, 0] == pytest.approx(80.0)
    assert normalized.calibration_uncertainty_mm == pytest.approx(0.02)
    assert normalized.calibration_provenance["reference_id"] == "physical-reference"


def test_unit_normalization_does_not_fit_away_one_percent_geometry_change():
    original = np.array([[80.0, 0, 0], [0, 40.0, 0], [0, 0, 5.0]])
    enlarged = original * 1.01
    left = normalize_scan_points(original, scale_mm_per_source_unit=1.0, source_coordinate_unit="mm")
    right = normalize_scan_points(enlarged / 10.0, scale_mm_per_source_unit=10.0,
                                  source_coordinate_unit="cm")

    np.testing.assert_allclose(left.canonical_mm_points, original)
    np.testing.assert_allclose(right.canonical_mm_points, enlarged)
    assert not np.allclose(left.canonical_mm_points, right.canonical_mm_points)


def test_missing_or_invalid_calibration_is_explicitly_unresolved():
    points = np.ones((6, 3))
    missing = normalize_scan_points(points, scale_mm_per_source_unit=None)
    invalid = normalize_scan_points(points, scale_mm_per_source_unit=float("nan"))

    assert (missing.status, missing.reason, missing.canonical_mm_points) == (
        "NEEDS_REVIEW", "CALIBRATION_MISSING", None
    )
    assert (invalid.status, invalid.reason, invalid.canonical_mm_points) == (
        "NEEDS_REVIEW", "INVALID_CALIBRATION", None
    )
    with pytest.raises(ValueError, match="CALIBRATION_UNCERTAINTY_INVALID"):
        normalize_scan_points(points, scale_mm_per_source_unit=1.0, calibration_uncertainty_mm=-0.1)


def test_fixture_removal_uses_same_mm_normalizer_before_rigid_registration(monkeypatch):
    import scan2cad_recovery.scan_cleaning as cleaning

    part_mm = np.array([[0, 0, 0], [80, 0, 0], [0, 40, 0],
                        [0, 0, 5], [20, 10, 2], [40, 20, 3]], dtype=float)
    fixture_cm = part_mm / 10.0
    seen = {}

    def capture_icp(source, target, initial=None):
        seen["source"] = source.copy()
        seen["target"] = target.copy()
        raise RuntimeError("STOP_AFTER_NORMALIZATION")

    monkeypatch.setattr(cleaning, "_icp", capture_icp)
    with pytest.raises(RuntimeError, match="STOP_AFTER_NORMALIZATION"):
        cleaning.propose_fixture_removal(
            part_mm, fixture_cm, part_scale=1.0, fixture_scale=10.0,
            part_source_unit="mm", fixture_source_unit="cm",
            part_uncertainty_mm=0.01, fixture_uncertainty_mm=0.02,
        )

    np.testing.assert_allclose(seen["target"], part_mm)
    np.testing.assert_allclose(seen["source"], part_mm)
