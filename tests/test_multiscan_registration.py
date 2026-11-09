import numpy as np

from scan2cad_recovery.multiscan_registration import propose_pairwise_alignment


def _asymmetric_cloud(seed=7, count=1800):
    rng = np.random.default_rng(seed)
    base = rng.normal(size=(count, 3)) * np.array([22.0, 9.0, 4.0])
    base[: count // 5] += np.array([13.0, -4.0, 2.0])
    base[count // 5 : count // 3] += np.array([-7.0, 3.0, -1.0])
    return base


def _rotation():
    ax, ay, az = np.deg2rad([19.0, -31.0, 67.0])
    rx = np.array([[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]])
    ry = np.array([[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]])
    rz = np.array([[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]])
    return rz @ ry @ rx


def test_independent_partial_scan_recovers_rigid_pose_without_scale_change():
    full = _asymmetric_cloud()
    reference = full[:1450]
    expected_rotation = _rotation()
    expected_translation = np.array([34.0, -17.0, 8.5])
    observed = full[180:1500]
    moving = (observed - expected_translation) @ expected_rotation

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "ALIGNED"
    matrix = np.asarray(proposal["matrix"], dtype=float)
    assert np.allclose(matrix[:3, :3], expected_rotation, atol=0.04)
    assert np.allclose(matrix[:3, 3], expected_translation, atol=1.2)
    assert np.isclose(np.linalg.det(matrix[:3, :3]), 1.0, atol=1e-6)
    assert proposal["scale_applied"] is False
    assert proposal["overlap_fraction"] >= 0.5


def test_scale_conflict_is_not_absorbed_by_similarity_registration():
    cloud = _asymmetric_cloud(count=600)
    proposal = propose_pairwise_alignment(cloud, cloud * 1.08)
    assert proposal["status"] != "ALIGNED"
    assert proposal["reason"] in {"LOW_OVERLAP", "SCALE_CONFLICT", "AMBIGUOUS_ALIGNMENT"}


def test_low_overlap_fails_closed():
    rng = np.random.default_rng(28)
    left = rng.normal(size=(500, 3)) * [7.0, 3.0, 2.0]
    right = rng.normal(size=(500, 3)) * [7.0, 3.0, 2.0] + [80.0, 0.0, 0.0]
    proposal = propose_pairwise_alignment(left, right)
    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] in {"LOW_OVERLAP", "AMBIGUOUS_ALIGNMENT", "SCALE_CONFLICT"}


def test_insufficient_input_is_rejected():
    proposal = propose_pairwise_alignment(np.zeros((8, 3)), np.zeros((8, 3)))
    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] == "INSUFFICIENT_GEOMETRY"


def test_repetitive_spherical_geometry_is_not_given_a_confident_pose():
    rng = np.random.default_rng(61)
    reference = rng.normal(size=(700, 3))
    reference /= np.linalg.norm(reference, axis=1, keepdims=True)
    moving = rng.normal(size=(700, 3))
    moving /= np.linalg.norm(moving, axis=1, keepdims=True)
    expected_rotation = _rotation()
    moving = moving @ expected_rotation
    proposal = propose_pairwise_alignment(reference, moving)
    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] == "AMBIGUOUS_ALIGNMENT"
