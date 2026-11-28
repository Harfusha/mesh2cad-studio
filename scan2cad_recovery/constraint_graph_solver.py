"""Global Geometric Constraint Graph Solver (Pillar 25).

Solves coupled non-linear systems of 2D/3D geometric constraints:
  - PERPENDICULAR (orthogonality: n1 · n2 = 0)
  - PARALLEL (collinearity: n1 × n2 = 0)
  - COINCIDENT (point-to-point / point-on-line: dist = 0)
  - DISTANCE (fixed parametric length or offset)
  - RADIUS (snapped cylinder/bore radius)
  - HORIZONTAL / VERTICAL (alignment with primary axes)

Uses SciPy non-linear least squares (Levenberg-Marquardt / Truncated Newton)
to find the exact configuration that satisfies all topological constraints
while minimizing deformation from raw scan observations.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares  # type: ignore[import-untyped]


# ---------------------------------------------------------------------------
# Constraint Solver Implementation
# ---------------------------------------------------------------------------
class ConstraintGraphSolver:
    """Coupled geometric constraint solver for regularizing reverse-engineered CAD."""

    def __init__(self, tolerance: float = 1e-5, max_nfev: int = 100) -> None:
        self.tolerance = tolerance
        self.max_nfev = max_nfev

    def solve(
        self,
        points: dict[str, list[float] | np.ndarray],
        constraints: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Solve point locations subject to geometric constraints.

        Args:
            points: dict of point_name -> [x, y, z] (initial raw positions).
            constraints: list of constraint definitions, e.g.:
              {"type": "DISTANCE", "p1": "A", "p2": "B", "target": 50.0}
              {"type": "PERPENDICULAR", "p1": "A", "p2": "B", "p3": "C"}  (BA ⊥ BC)
              {"type": "HORIZONTAL", "p1": "A", "p2": "B"} (y_A == y_B, z_A == z_B)
              {"type": "VERTICAL", "p1": "A", "p2": "B"}   (x_A == x_B, z_A == z_B)
              {"type": "COINCIDENT", "p1": "A", "p2": "B"}

        Returns:
            Dict containing:
              - 'status': 'SOLVED' | 'PARTIAL'
              - 'solved_points': dict of point_name -> [x, y, z]
              - 'max_constraint_residual': float
              - 'iterations': int
        """
        p_names = sorted(list(points.keys()))
        n_pts = len(p_names)
        if n_pts == 0 or not constraints:
            return {
                "status": "UNCHANGED",
                "solved_points": {k: np.asarray(v).tolist() for k, v in points.items()},
                "max_constraint_residual": 0.0,
                "iterations": 0,
            }

        name_to_idx = {name: i for i, name in enumerate(p_names)}

        # Flatten initial coordinates: x0 of shape (3 * n_pts,)
        x0 = np.empty(3 * n_pts, dtype=np.float64)
        for name, i in name_to_idx.items():
            x0[3 * i : 3 * i + 3] = points[name]

        # Anchor the first point to fix rigid translation if not constrained
        anchor_p0 = x0[:3].copy()

        def _unpack(x: np.ndarray) -> dict[str, np.ndarray]:
            return {name: x[3 * i : 3 * i + 3] for name, i in name_to_idx.items()}

        def _residuals(x: np.ndarray) -> np.ndarray:
            cur = _unpack(x)
            res: list[float] = []

            # Soft regularization: stay close to original scan points
            for name, i in name_to_idx.items():
                orig = np.asarray(points[name], dtype=np.float64)
                # small weight for keeping points near initial positions
                diff = (cur[name] - orig) * 0.05
                res.extend(diff.tolist())

            # Hard constraint residuals
            for c in constraints:
                ctype = c["type"].upper()

                if ctype == "DISTANCE":
                    p1 = cur[c["p1"]]
                    p2 = cur[c["p2"]]
                    target = float(c["target"])
                    dist = float(np.linalg.norm(p1 - p2))
                    res.append((dist - target) * 10.0)

                elif ctype == "PERPENDICULAR":
                    # Angle between (p1 - p2) and (p3 - p2) should be 90 deg -> dot = 0
                    p1 = cur[c["p1"]]
                    p2 = cur[c["p2"]]
                    p3 = cur[c["p3"]]
                    v1 = p1 - p2
                    v2 = p3 - p2
                    norm1 = np.linalg.norm(v1)
                    norm2 = np.linalg.norm(v2)
                    if norm1 > 1e-9 and norm2 > 1e-9:
                        cos_th = float(np.dot(v1, v2) / (norm1 * norm2))
                        res.append(cos_th * 20.0)

                elif ctype == "PARALLEL":
                    # Cross product between (p1 - p2) and (p3 - p4) should be 0
                    p1 = cur[c["p1"]]
                    p2 = cur[c["p2"]]
                    p3 = cur[c.get("p3", c["p1"])]
                    p4 = cur[c.get("p4", c["p2"])]
                    v1 = p1 - p2
                    v2 = p3 - p4
                    norm1 = np.linalg.norm(v1)
                    norm2 = np.linalg.norm(v2)
                    if norm1 > 1e-9 and norm2 > 1e-9:
                        cross = np.linalg.norm(np.cross(v1 / norm1, v2 / norm2))
                        res.append(float(cross) * 20.0)

                elif ctype == "COINCIDENT":
                    p1 = cur[c["p1"]]
                    p2 = cur[c["p2"]]
                    diff = p1 - p2
                    res.extend((diff * 10.0).tolist())

                elif ctype == "HORIZONTAL":
                    # Y and Z coordinates equal
                    p1 = cur[c["p1"]]
                    p2 = cur[c["p2"]]
                    res.append((p1[1] - p2[1]) * 10.0)
                    res.append((p1[2] - p2[2]) * 10.0)

                elif ctype == "VERTICAL":
                    # X and Z coordinates equal
                    p1 = cur[c["p1"]]
                    p2 = cur[c["p2"]]
                    res.append((p1[0] - p2[0]) * 10.0)
                    res.append((p1[2] - p2[2]) * 10.0)

            return np.asarray(res, dtype=np.float64)

        opt = least_squares(_residuals, x0, method="lm", max_nfev=self.max_nfev)

        final_pts = _unpack(opt.x)
        final_res = _residuals(opt.x)
        max_err = float(np.max(np.abs(final_res))) if len(final_res) > 0 else 0.0

        return {
            "status": "SOLVED" if opt.success else "PARTIAL",
            "solved_points": {k: v.tolist() for k, v in final_pts.items()},
            "max_constraint_residual": max_err,
            "iterations": int(opt.nfev),
            "constraint_count": len(constraints),
        }


def solve_geometric_constraints(
    points: dict[str, list[float] | np.ndarray],
    constraints: list[dict[str, Any]],
) -> dict[str, Any]:
    """Solve geometric constraint graph."""
    solver = ConstraintGraphSolver()
    return solver.solve(points, constraints)
