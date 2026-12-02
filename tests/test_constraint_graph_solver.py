"""Tests for constraint_graph_solver (Pillar 25)."""
from __future__ import annotations

import math
import numpy as np
import pytest

from scan2cad_recovery.constraint_graph_solver import (
    ConstraintGraphSolver,
    solve_geometric_constraints,
)

pytestmark = pytest.mark.unit


def test_solve_perpendicular_and_distance():
    # Initial points slightly skewed:
    # A = (0, 0, 0)
    # B = (100.1, 0.2, 0) -> distance should be 100.0
    # C = (0.1, 49.8, 0)  -> distance AC should be 50.0, BA perpendicular to CA
    pts = {
        "A": [0.0, 0.0, 0.0],
        "B": [100.2, 0.1, 0.0],
        "C": [0.1, 49.8, 0.0],
    }
    constraints = [
        {"type": "DISTANCE", "p1": "A", "p2": "B", "target": 100.0},
        {"type": "DISTANCE", "p1": "A", "p2": "C", "target": 50.0},
        {"type": "PERPENDICULAR", "p1": "B", "p2": "A", "p3": "C"},
        {"type": "HORIZONTAL", "p1": "A", "p2": "B"},
        {"type": "VERTICAL", "p1": "A", "p2": "C"},
    ]

    res = solve_geometric_constraints(pts, constraints)
    assert res["status"] in ("SOLVED", "PARTIAL")
    solved = res["solved_points"]

    # Verify distance AB ≈ 100.0
    dist_ab = np.linalg.norm(np.array(solved["B"]) - np.array(solved["A"]))
    assert abs(dist_ab - 100.0) < 0.1

    # Verify distance AC ≈ 50.0
    dist_ac = np.linalg.norm(np.array(solved["C"]) - np.array(solved["A"]))
    assert abs(dist_ac - 50.0) < 0.1

    # Verify orthogonality: dot(B-A, C-A) ≈ 0
    v1 = np.array(solved["B"]) - np.array(solved["A"])
    v2 = np.array(solved["C"]) - np.array(solved["A"])
    dot = np.dot(v1, v2)
    assert abs(dot) < 1.0


def test_solve_empty_constraints():
    pts = {"A": [1.0, 2.0, 3.0]}
    res = solve_geometric_constraints(pts, [])
    assert res["status"] == "UNCHANGED"
    assert res["solved_points"]["A"] == [1.0, 2.0, 3.0]


def test_incompatible_constraints_never_report_solved():
    res = ConstraintGraphSolver().solve(
        {"A": [0., 0., 0.], "B": [10., 0., 0.]},
        [{"type": "DISTANCE", "p1": "A", "p2": "B", "target": x} for x in (10., 20.)],
    )
    assert res["status"] == "PARTIAL"
    assert res["max_constraint_residual"] >= 4.99
    assert not all(c["satisfied"] for c in res["constraint_results"])


def test_radius_and_invalid_constraints_are_not_ignored():
    points = {"C": [0., 0., 0.], "P": [3., 0., 0.]}
    res = ConstraintGraphSolver().solve(points, [{"type": "RADIUS", "p1": "C", "p2": "P", "target": 5.}])
    assert res["status"] == "SOLVED"
    assert res["max_constraint_residual"] <= 1e-5
    with pytest.raises(ValueError, match="UNSUPPORTED_CONSTRAINT_TYPE"):
        ConstraintGraphSolver().solve(points, [{"type": "TYPO"}])


def test_degenerate_perpendicular_is_not_satisfied():
    res = ConstraintGraphSolver().solve(
        {"A": [0., 0., 0.], "B": [0., 0., 0.], "C": [0., 1., 0.]},
        [{"type": "PERPENDICULAR", "p1": "A", "p2": "A", "p3": "C"}],
    )
    assert res["status"] == "PARTIAL"
    assert res["constraint_results"][0]["degenerate"]
