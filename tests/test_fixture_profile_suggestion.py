import numpy as np

from scan2cad_recovery.scan_cleaning import suggest_manual_fixture_cut
import pytest
pytestmark = pytest.mark.unit


def _box_surface(center, extents, steps=33):
    axes = [np.linspace(c - e / 2, c + e / 2, steps) for c, e in zip(center, extents)]
    x, y, z = np.meshgrid(*axes, indexing="ij")
    surface = (
        np.isclose(x, axes[0][0]) | np.isclose(x, axes[0][-1]) |
        np.isclose(y, axes[1][0]) | np.isclose(y, axes[1][-1]) |
        np.isclose(z, axes[2][0]) | np.isclose(z, axes[2][-1])
    )
    return np.column_stack((x[surface], y[surface], z[surface]))


def test_profile_suggestion_finds_unique_wide_fixture_end_on_rotated_part():
    points = np.vstack((
        _box_surface([0, 0, 0], [12, 16, 80]),
        _box_surface([0, 0, -46], [48, 48, 12]),
    ))
    ax, ay, az = np.deg2rad([17, -23, 31])
    rx = np.array([[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]])
    ry = np.array([[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]])
    rz = np.array([[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]])
    rotation = rz @ ry @ rx
    points = points @ rotation.T

    result = suggest_manual_fixture_cut(points)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] == "UNIQUE_TERMINAL_PROFILE_CHANGE"
    assert result["confidence"] <= 0.55
    assert result["profile_confidence"] > 0.8
    assert result["fixture_identified"] is False
    expected_axis = rotation @ np.array([0, 0, 1])
    assert abs(np.dot(result["normal"], expected_axis)) > 0.95
    assert result["removed_side"] == -1
    assert result["candidate_created"] is False


def test_profile_suggestion_stops_when_no_unique_fixture_end_exists():
    points = np.vstack((
        _box_surface([0, 0, 0], [12, 16, 80]),
        _box_surface([0, 0, -46], [48, 48, 12]),
        _box_surface([0, 0, 46], [48, 48, 12]),
    ))

    result = suggest_manual_fixture_cut(points)

    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["candidate_created"] is False
