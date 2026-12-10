"""Unit tests for symmetry arbitration expansion: deliberately asymmetric parts, realistic noise σ=0.5mm, and weak overlap <30% (S2C-043)."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.multiscan_registration import propose_pairwise_alignment

pytestmark = pytest.mark.unit


def _make_cylinder_with_keyway(radius: float = 12.0, height: float = 30.0, num_points: int = 1200) -> np.ndarray:
    """Generate a cylinder with an asymmetric keyway (slot) on the +X side."""
    rng = np.random.default_rng(42)
    theta = rng.uniform(0.0, 2.0 * np.pi, num_points)
    z = rng.uniform(-height / 2.0, height / 2.0, num_points)
    x = radius * np.cos(theta)
    y = radius * np.sin(theta)

    # Cut an asymmetric flat keyway notch on +X (where x > radius * 0.7 and |y| < 4.0)
    keyway_mask = (x > radius * 0.65) & (np.abs(y) < 4.5)
    x[keyway_mask] = radius * 0.65

    return np.column_stack((x, y, z))


def test_deliberately_asymmetric_part_arbitration_resolves_unambiguous_pose() -> None:
    """A cylinder with an asymmetric keyway breaks rotational symmetry and resolves the true pose."""
    reference = _make_cylinder_with_keyway()

    # Apply known 3D rotation and translation
    angle = np.deg2rad(40.0)
    rot_z = np.array([
        [np.cos(angle), -np.sin(angle), 0.0],
        [np.sin(angle), np.cos(angle), 0.0],
        [0.0, 0.0, 1.0],
    ])
    trans = np.array([15.0, -8.0, 5.0])

    # Moving scan is reference transformed
    moving = reference @ rot_z.T + trans

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "ALIGNED"
    assert proposal["reason"] is None
    matrix = np.asarray(proposal["matrix"], dtype=float)

    # Verify rotation around Z is recovered and not flipped by 180 deg
    rot_recovered = matrix[:3, :3]
    # rot_recovered maps moving points back to reference: (moving - trans) @ rot_z
    expected_matrix_rot = rot_z.T
    assert np.allclose(rot_recovered, expected_matrix_rot, atol=0.08)
    assert proposal["overlap_fraction"] >= 0.70


def test_realistic_noise_sigma_05mm_alignment() -> None:
    """A part with realistic scan noise σ=0.5mm converges with accurate residual and pose."""
    rng = np.random.default_rng(101)
    # Realistic mechanical part geometry (120mm base x 80mm upright)
    p1 = rng.uniform([0.0, 0.0, 0.0], [120.0, 40.0, 15.0], (800, 3))
    p2 = rng.uniform([0.0, 0.0, 0.0], [30.0, 40.0, 80.0], (800, 3))
    reference = np.vstack((p1, p2))

    angle = np.deg2rad(20.0)
    cos_a, sin_a = np.cos(angle), np.sin(angle)
    rot = np.array([[cos_a, -sin_a, 0.0], [sin_a, cos_a, 0.0], [0.0, 0.0, 1.0]])
    trans = np.array([20.0, 10.0, -5.0])

    # Transform and add Gaussian sensor noise σ = 0.5 mm
    noise_sigma = 0.5
    noise = rng.normal(0.0, noise_sigma, reference.shape)
    moving = (reference + noise) @ rot.T + trans

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "ALIGNED"
    assert proposal["reason"] is None
    rms = proposal["rms_source_units_estimate"]
    assert 0.3 <= rms <= 1.5, f"Expected realistic RMS around noise level, got {rms}"
    matrix = np.asarray(proposal["matrix"], dtype=float)
    assert np.allclose(matrix[:3, :3], rot.T, atol=0.08)


def test_weak_overlap_below_30_percent_rejected() -> None:
    """Two scans with weak overlap (< 30%) are rejected and flagged for review."""
    rng = np.random.default_rng(202)
    # Reference scan
    p1 = rng.uniform([0.0, 0.0, 0.0], [50.0, 20.0, 10.0], (1000, 3))
    # Moving scan with disjoint/weak overlap (< 30% of scan area)
    p2 = rng.uniform([48.0, 0.0, 0.0], [150.0, 20.0, 10.0], (1000, 3))

    proposal = propose_pairwise_alignment(p1, p2)

    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] in ("LOW_OVERLAP", "ALIGNMENT_RESIDUAL_HIGH", "AMBIGUOUS_ALIGNMENT")
    assert proposal["matrix"] is None
    if "possible_causes" in proposal:
        assert "WEAK_OVERLAP" in proposal["possible_causes"]
