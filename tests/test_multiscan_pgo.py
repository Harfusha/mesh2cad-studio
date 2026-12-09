"""Tests for global multi-scan pose graph optimization (PGO)."""

from __future__ import annotations

import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scan2cad_recovery.multiscan_registration import (
    _should_use_grouped_pose_graph_jacobian,
    optimize_pose_graph,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("views", "color_count", "expected"),
    [(5, 0, False), (6, 4, True), (6, 5, False), (10, 8, True), (10, 9, False)],
)
def test_grouped_pose_graph_jacobian_selection_matches_measured_threshold(
    views: int, color_count: int, expected: bool
) -> None:
    assert _should_use_grouped_pose_graph_jacobian(views, color_count) is expected


@pytest.mark.parametrize(
    "edges",
    [
        [(0, 1), (1, 2), (2, 3)],
        [(1, 2), (2, 3), (3, 1)],
        [(0, 1), (0, 2), (0, 3)],
        [(0, 1)],
    ],
)
def test_grouped_pose_graph_jacobian_matches_dense(edges):
    from scan2cad_recovery.multiscan_registration import _grouped_pose_graph_jacobian

    rng = np.random.default_rng(20261130)
    x = rng.normal(size=24)
    x[0] = 0.0
    matrices = rng.normal(size=(len(edges), 6, 12))

    def residual(state):
        poses = np.vstack((np.zeros(6), state.reshape(-1, 6)))
        return np.concatenate(
            [
                np.sin(matrices[i] @ np.r_[poses[a], poses[b]])
                for i, (a, b) in enumerate(edges)
            ]
        )

    grouped, _ = _grouped_pose_graph_jacobian(residual, 5, np.asarray(edges))
    actual = grouped(x)
    expected = np.empty_like(actual)
    base = residual(x)
    for column in range(len(x)):
        step = (
            np.sqrt(np.finfo(float).eps)
            * (1 if x[column] >= 0 else -1)
            * max(1.0, abs(x[column]))
        )
        changed = x.copy()
        changed[column] += step
        expected[:, column] = (residual(changed) - base) / (changed[column] - x[column])
    np.testing.assert_array_equal(actual, expected)


def _make_pose(rot_deg: list[float], trans: list[float]) -> np.ndarray:
    mat = np.eye(4, dtype=np.float64)
    r = Rotation.from_euler("xyz", rot_deg, degrees=True).as_matrix()
    mat[:3, :3] = r
    mat[:3, 3] = trans
    return mat


def _rel_transform(p_from: np.ndarray, p_to: np.ndarray) -> np.ndarray:
    """T_ij such that p_in_i = T_ij @ p_in_j."""
    r_i = p_from[:3, :3]
    t_i = p_from[:3, 3]
    r_j = p_to[:3, :3]
    t_j = p_to[:3, 3]
    rel = np.eye(4, dtype=np.float64)
    rel[:3, :3] = r_i.T @ r_j
    rel[:3, 3] = r_i.T @ (t_j - t_i)
    return rel


@pytest.mark.parametrize("case", ["near_pi", "disconnected", "duplicate", "dense"])
def test_grouped_pose_graph_matches_dense_solver_for_difficult_graphs(
    monkeypatch, case
):
    import scan2cad_recovery.multiscan_registration as registration

    rng = np.random.default_rng(20261201)
    poses = []
    for i in range(7):
        angles = [
            179.999 if case == "near_pi" and i % 2 else i * 7.0,
            -i * 3.0,
            i * 11.0,
        ]
        poses.append(_make_pose(angles, (rng.normal(size=3) * 2).tolist()))
    pairs = [(i, i + 1) for i in range(6)] + [(0, 6)]
    if case == "disconnected":
        pairs = [(0, 1), (1, 2), (3, 4), (4, 5)]
    elif case == "duplicate":
        pairs += [(1, 2), (2, 1), (1, 2)]
    elif case == "dense":
        pairs = [(i, j) for i in range(7) for j in range(i + 1, 7)]
    edges = []
    for k, (i, j) in enumerate(pairs):
        relative = _rel_transform(poses[i], poses[j])
        relative[:3, 3] += rng.normal(scale=0.005, size=3)
        edges.append(
            {
                "from_idx": i,
                "to_idx": j,
                "relative_matrix": relative,
                "weight": (0.01, 1.0, 10.0)[k % 3],
            }
        )
    original = registration.least_squares
    observed = []

    def grouped(fun, x0, **kwargs):
        observed.append(callable(kwargs.get("jac")))
        return original(fun, x0, **kwargs)

    monkeypatch.setattr(registration, "least_squares", grouped)
    actual = optimize_pose_graph(poses, edges, max_nfev=30)

    def dense(fun, x0, **kwargs):
        kwargs["jac"] = "2-point"
        return original(fun, x0, **kwargs)

    monkeypatch.setattr(registration, "least_squares", dense)
    expected = optimize_pose_graph(poses, edges, max_nfev=30)
    assert observed == [case != "dense"]
    assert actual["status"] == expected["status"]
    assert actual["iterations"] == expected["iterations"]
    np.testing.assert_allclose(
        actual["optimized_poses"], expected["optimized_poses"], atol=1e-10, rtol=1e-10
    )
    for key in ("final_translation_rms_coordinate_units", "final_rotation_rms_degrees"):
        assert actual[key] == pytest.approx(expected[key], rel=1e-9, abs=1e-10)


def test_nearly_complete_large_pose_graph_uses_dense_jacobian(monkeypatch):
    import scan2cad_recovery.multiscan_registration as registration

    poses = [_make_pose([0, 0, 0], [i, 0, 0]) for i in range(12)]
    edges = [
        {
            "from_idx": i,
            "to_idx": j,
            "relative_matrix": _rel_transform(poses[i], poses[j]),
        }
        for i in range(12)
        for j in range(i + 1, 12)
        if (i, j) != (1, 2)
    ]
    original = registration.least_squares
    observed = []

    def checked(fun, x0, **kwargs):
        observed.append(kwargs["jac"])
        return original(fun, x0, **kwargs)

    monkeypatch.setattr(registration, "least_squares", checked)
    assert optimize_pose_graph(poses, edges)["status"] == "OPTIMIZED"
    assert observed == ["2-point"]


def test_pgo_batched_residuals_match_per_edge_calculation(monkeypatch):
    import scan2cad_recovery.multiscan_registration as registration

    poses = [_make_pose([5 * i, -3 * i, 17 * i], [i * 3, i * -2, i]) for i in range(4)]
    edges = [
        {
            "from_idx": i,
            "to_idx": j,
            "relative_matrix": _rel_transform(poses[i], poses[j]),
            "weight": weight,
        }
        for i, j, weight in [(0, 1, 0.001), (1, 3, 0.7), (3, 2, 20.0), (0, 3, 1.0)]
    ]
    original = registration.least_squares

    def checked(fun, x0, **kwargs):
        x = x0 + np.linspace(-0.02, 0.02, len(x0))
        current = [poses[0]]
        for row in x.reshape(-1, 6):
            mat = np.eye(4)
            mat[:3, :3] = Rotation.from_rotvec(row[:3]).as_matrix()
            mat[:3, 3] = row[3:]
            current.append(mat)
        expected = []
        for edge in edges:
            src, dst = current[edge["from_idx"]], current[edge["to_idx"]]
            relative = edge["relative_matrix"]
            rotation = relative[:3, :3].T @ src[:3, :3].T @ dst[:3, :3]
            translation = src[:3, :3].T @ (dst[:3, 3] - src[:3, 3]) - relative[:3, 3]
            weight = math.sqrt(max(0.01, min(10.0, edge["weight"])))
            expected.extend(
                np.r_[Rotation.from_matrix(rotation).as_rotvec() * 50, translation]
                * weight
            )
        np.testing.assert_allclose(fun(x), expected, atol=1e-12, rtol=1e-12)
        return original(fun, x0, **kwargs)

    monkeypatch.setattr(registration, "least_squares", checked)
    assert optimize_pose_graph(poses, edges)["status"] == "OPTIMIZED"


def test_pgo_unchanged_on_single_or_empty():
    p0 = np.eye(4)
    res = optimize_pose_graph([p0], [])
    assert res["status"] == "UNCHANGED"
    assert len(res["optimized_poses"]) == 1


def test_pgo_rejects_invalid_pose_even_when_no_optimization_is_needed():
    invalid = np.eye(4)
    invalid[0, 3] = np.nan

    with pytest.raises(ValueError, match="INVALID_POSE_GRAPH_INPUT"):
        optimize_pose_graph([invalid], [])


def test_pgo_rejects_edges_outside_the_pose_graph():
    p0 = np.eye(4)
    p1 = _make_pose([0, 0, 0], [1, 0, 0])

    with pytest.raises(ValueError, match="INVALID_POSE_GRAPH_INPUT"):
        optimize_pose_graph(
            [p0, p1],
            [
                {
                    "from_idx": 0,
                    "to_idx": 2,
                    "relative_matrix": np.eye(4),
                }
            ],
        )


def test_pgo_reports_translation_and_rotation_errors_in_separate_units():
    p0 = np.eye(4)
    initial_p1 = _make_pose([0, 0, 10], [3, 4, 0])
    result = optimize_pose_graph(
        [p0, initial_p1],
        [{"from_idx": 0, "to_idx": 1, "relative_matrix": np.eye(4)}],
    )

    assert result["initial_translation_rms_coordinate_units"] == pytest.approx(5.0)
    assert result["initial_rotation_rms_degrees"] == pytest.approx(10.0)
    assert result["final_translation_rms_coordinate_units"] < 1e-4
    assert result["final_rotation_rms_degrees"] < 1e-4
    assert result["drift_reduction_coordinate_units"] == pytest.approx(5.0, abs=1e-4)
    assert "initial_rms_mm" not in result


def test_pgo_reports_cpu_when_cuda_is_available_but_solver_is_cpu(monkeypatch):
    import scan2cad_recovery.multiscan_registration as registration

    monkeypatch.setattr(registration, "cuda_is_usable", lambda: True)
    p0 = _make_pose([0, 0, 0], [0, 0, 0])
    p1 = _make_pose([0, 0, 10], [10, 0, 0])
    result = optimize_pose_graph(
        [p0, p1],
        [
            {
                "from_idx": 0,
                "to_idx": 1,
                "relative_matrix": _rel_transform(p0, p1),
            }
        ],
    )

    assert result["acceleration"] == "CPU"
    assert result["device"] == "cpu"


def test_pgo_exact_triangle_consistency():
    # 3 poses at 0, 100mm, 200mm
    p0 = _make_pose([0, 0, 0], [0, 0, 0])
    p1 = _make_pose([0, 0, 15], [50, 0, 0])
    p2 = _make_pose([0, 0, 30], [100, 20, 0])

    edges = [
        {
            "from_idx": 0,
            "to_idx": 1,
            "relative_matrix": _rel_transform(p0, p1),
            "weight": 1.0,
        },
        {
            "from_idx": 1,
            "to_idx": 2,
            "relative_matrix": _rel_transform(p1, p2),
            "weight": 1.0,
        },
        {
            "from_idx": 0,
            "to_idx": 2,
            "relative_matrix": _rel_transform(p0, p2),
            "weight": 1.0,
        },
    ]

    res = optimize_pose_graph([p0, p1, p2], edges)
    assert res["status"] == "OPTIMIZED"
    assert res["final_translation_rms_coordinate_units"] < 1e-4
    assert res["final_rotation_rms_degrees"] < 1e-4
    opt_p2 = np.asarray(res["optimized_poses"][2])
    np.testing.assert_allclose(opt_p2, p2, atol=1e-3)


def test_pgo_loop_closure_drift_relaxation():
    # 4 views arranged roughly around an object at 90 deg intervals
    # Ground truth
    gt = [
        _make_pose([0, 0, 0], [0, 0, 0]),
        _make_pose([0, 0, 90], [100, 0, 0]),
        _make_pose([0, 0, 180], [100, 100, 0]),
        _make_pose([0, 0, 270], [0, 100, 0]),
    ]

    # Relative measurements with small drift on chain (e.g. 0.5 mm error per step)
    rel_01 = _rel_transform(gt[0], gt[1])
    rel_12 = _rel_transform(gt[1], gt[2])
    rel_23 = _rel_transform(gt[2], gt[3])
    rel_03 = _rel_transform(gt[0], gt[3])  # Loop closure edge!

    # Create initial noisy chained poses
    noisy_p1 = gt[1].copy()
    noisy_p1[:3, 3] += [0.3, 0.2, 0.0]
    noisy_p2 = gt[2].copy()
    noisy_p2[:3, 3] += [0.8, 0.5, 0.0]
    noisy_p3 = gt[3].copy()
    noisy_p3[:3, 3] += [1.5, 1.0, 0.0]  # Cumulative drift 1.8mm

    initial_poses = [gt[0], noisy_p1, noisy_p2, noisy_p3]
    edges = [
        {"from_idx": 0, "to_idx": 1, "relative_matrix": rel_01, "weight": 1.0},
        {"from_idx": 1, "to_idx": 2, "relative_matrix": rel_12, "weight": 1.0},
        {"from_idx": 2, "to_idx": 3, "relative_matrix": rel_23, "weight": 1.0},
        {
            "from_idx": 0,
            "to_idx": 3,
            "relative_matrix": rel_03,
            "weight": 2.0,
        },  # strong loop closure
    ]

    res = optimize_pose_graph(initial_poses, edges)
    assert res["status"] == "OPTIMIZED"
    assert (
        res["final_translation_rms_coordinate_units"]
        < res["initial_translation_rms_coordinate_units"]
    )
    assert res["drift_reduction_coordinate_units"] > 0.5

    # Check that pose 3 is pulled much closer to ground truth
    opt_p3 = np.asarray(res["optimized_poses"][3])
    drift_before = np.linalg.norm(noisy_p3[:3, 3] - gt[3][:3, 3])
    drift_after = np.linalg.norm(opt_p3[:3, 3] - gt[3][:3, 3])
    assert drift_after < drift_before * 0.3


def test_pgo_robust_against_outlier_edge():
    p0 = _make_pose([0, 0, 0], [0, 0, 0])
    p1 = _make_pose([0, 0, 0], [10, 0, 0])
    p2 = _make_pose([0, 0, 0], [20, 0, 0])

    true_01 = _rel_transform(p0, p1)
    true_12 = _rel_transform(p1, p2)
    bad_02 = _rel_transform(p0, p2)
    bad_02[:3, 3] += [50.0, 50.0, 0.0]  # Gross 70mm outlier

    edges = [
        {"from_idx": 0, "to_idx": 1, "relative_matrix": true_01, "weight": 2.0},
        {"from_idx": 1, "to_idx": 2, "relative_matrix": true_12, "weight": 2.0},
        {"from_idx": 0, "to_idx": 2, "relative_matrix": bad_02, "weight": 0.5},
    ]

    res = optimize_pose_graph([p0, p1, p2], edges, robust_loss="cauchy")
    opt_p1 = np.asarray(res["optimized_poses"][1])
    # The inlier edge (0->1) should not be dragged 50mm away
    np.testing.assert_allclose(opt_p1[:3, 3], p1[:3, 3], atol=1.0)
