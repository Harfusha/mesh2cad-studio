"""Numerically solve and explicitly verify geometric point constraints.

Distances/radii are in millimeters; angular residuals are dimensionless.
Solver convergence is not a geometric acceptance result.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares  # type: ignore[import-untyped]


class ConstraintGraphSolver:
    """Coupled point constraints with fixed-dimensional residuals and no silent omissions."""

    def __init__(self, tolerance: float = 1e-5, max_nfev: int = 100) -> None:
        if not math.isfinite(tolerance) or tolerance <= 0:
            raise ValueError("INVALID_CONSTRAINT_TOLERANCE")
        if isinstance(max_nfev, bool) or not isinstance(max_nfev, int) or max_nfev < 1:
            raise ValueError("INVALID_CONSTRAINT_ITERATION_LIMIT")
        self.tolerance = tolerance
        self.max_nfev = max_nfev

    def solve(
        self,
        points: dict[str, list[float] | np.ndarray],
        constraints: list[dict[str, Any]],
    ) -> dict[str, Any]:
        names = sorted(points)
        original: dict[str, np.ndarray] = {}
        for name in names:
            point = np.asarray(points[name], dtype=np.float64)
            if point.shape != (3,) or not np.isfinite(point).all():
                raise ValueError(f"INVALID_CONSTRAINT_POINT: {name}")
            original[name] = point

        required = {
            "DISTANCE": ("p1", "p2"),
            "RADIUS": ("p1", "p2"),
            "PERPENDICULAR": ("p1", "p2", "p3"),
            "PARALLEL": ("p1", "p2", "p3", "p4"),
            "COINCIDENT": ("p1", "p2"),
            "HORIZONTAL": ("p1", "p2"),
            "VERTICAL": ("p1", "p2"),
        }
        prepared: list[tuple[str, tuple[str, ...], float | None]] = []
        for c in constraints:
            kind = str(c.get("type", "")).upper()
            if kind not in required:
                raise ValueError(f"UNSUPPORTED_CONSTRAINT_TYPE: {kind}")
            refs = tuple(str(c.get(key, "")) for key in required[kind])
            if any(ref not in original for ref in refs):
                raise ValueError(f"UNKNOWN_CONSTRAINT_POINT: {kind}")
            target = None
            if kind in ("DISTANCE", "RADIUS"):
                raw = c.get("target")
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    raise ValueError(f"INVALID_CONSTRAINT_TARGET: {kind}")
                target = float(raw)
                if not math.isfinite(target) or target < 0 or (kind == "RADIUS" and target == 0):
                    raise ValueError(f"INVALID_CONSTRAINT_TARGET: {kind}")
            prepared.append((kind, refs, target))

        if not prepared:
            return {
                "status": "UNCHANGED",
                "solved_points": {k: v.tolist() for k, v in original.items()},
                "max_constraint_residual": 0.0,
                "iterations": 0,
                "constraint_count": 0,
                "constraint_results": [],
            }

        indices = {name: i for i, name in enumerate(names)}
        x0 = np.concatenate([original[name] for name in names])

        def unpack(x: np.ndarray) -> dict[str, np.ndarray]:
            return {name: x[3 * i:3 * i + 3] for name, i in indices.items()}

        def hard_residuals(x: np.ndarray) -> list[tuple[np.ndarray, bool]]:
            cur = unpack(x)
            residuals: list[tuple[np.ndarray, bool]] = []
            for kind, refs, target in prepared:
                a, b = cur[refs[0]], cur[refs[1]]
                degenerate = False
                if kind in ("DISTANCE", "RADIUS"):
                    assert target is not None
                    values = np.array([np.linalg.norm(a - b) - target])
                elif kind in ("PERPENDICULAR", "PARALLEL"):
                    u = a - b
                    v = (
                        cur[refs[2]] - b
                        if kind == "PERPENDICULAR"
                        else cur[refs[2]] - cur[refs[3]]
                    )
                    nu, nv = float(np.linalg.norm(u)), float(np.linalg.norm(v))
                    degenerate = nu <= 1e-9 or nv <= 1e-9
                    if degenerate:
                        # Keep the residual dimension constant even at zero-length vectors.
                        values = np.ones(1 if kind == "PERPENDICULAR" else 3)
                    elif kind == "PERPENDICULAR":
                        values = np.array([np.dot(u / nu, v / nv)])
                    else:
                        values = np.cross(u / nu, v / nv)
                elif kind == "COINCIDENT":
                    values = a - b
                elif kind == "HORIZONTAL":
                    values = (a - b)[[1, 2]]
                else:  # VERTICAL
                    values = (a - b)[[0, 2]]
                residuals.append((values, degenerate))
            return residuals

        def residuals(x: np.ndarray) -> np.ndarray:
            hard = np.concatenate([r for r, _ in hard_residuals(x)])
            # A tiny soft regularizer fixes the translation gauge and minimizes
            # displacement without replacing the explicit hard acceptance gate.
            return np.concatenate([hard, (x - x0) * 1e-6])

        opt = least_squares(
            residuals, x0, method="trf", max_nfev=self.max_nfev,
            ftol=1e-12, xtol=1e-12, gtol=1e-12,
        )
        final = unpack(opt.x)
        checks: list[dict[str, Any]] = []
        for (kind, refs, _target), (values, degenerate) in zip(
            prepared, hard_residuals(opt.x), strict=True
        ):
            error = float(np.linalg.norm(values, ord=2))
            checks.append({
                "type": kind, "points": list(refs), "residual": error,
                "residual_unit": "dimensionless" if kind in ("PERPENDICULAR", "PARALLEL") else "mm",
                "satisfied": not degenerate and math.isfinite(error) and error <= self.tolerance,
                "degenerate": degenerate,
            })
        return {
            "status": "SOLVED" if opt.success and all(c["satisfied"] for c in checks) else "PARTIAL",
            "solver_converged": bool(opt.success),
            "solved_points": {k: v.tolist() for k, v in final.items()},
            "max_constraint_residual": max(float(c["residual"]) for c in checks),
            "iterations": int(opt.nfev),
            "constraint_count": len(prepared),
            "constraint_results": checks,
        }


def solve_geometric_constraints(
    points: dict[str, list[float] | np.ndarray],
    constraints: list[dict[str, Any]],
) -> dict[str, Any]:
    """Solve point constraints; RADIUS uses p1=center, p2=point on circumference."""
    return ConstraintGraphSolver().solve(points, constraints)
