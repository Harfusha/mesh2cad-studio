"""Bounded mirror and rotational symmetry hints for the selected VR geometry."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

from .symmetry_analysis import reflect_points_across_plane


def symmetry_candidates(
    points: np.ndarray,
    edited: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    points = np.unique(np.asarray(points, dtype=float), axis=0)
    if (
        points.ndim != 2
        or points.shape[1] != 3
        or len(points) < 12
        or not np.isfinite(points).all()
    ):
        raise ValueError("QUEST_SYMMETRY_GEOMETRY_REQUIRED")
    center = (points.min(axis=0) + points.max(axis=0)) * 0.5
    centered = points - points.mean(axis=0)
    _, basis = np.linalg.eigh(centered.T @ centered)
    tree = cKDTree(points)
    stride = max(1, (len(points) + 2399) // 2400)
    sample = points[::stride]
    neighbors, _ = tree.query(sample, k=2)
    extent = float(np.linalg.norm(np.ptp(points, axis=0)))
    tolerance = float(
        np.clip(np.median(neighbors[:, 1]) * 1.65, extent * 0.004, extent * 0.025)
    )

    def score(
        kind: str,
        origin: np.ndarray,
        axis: np.ndarray,
        order: int,
    ) -> dict[str, Any]:
        if kind == "mirror":
            transformed = reflect_points_across_plane(sample, origin, axis)
        else:
            transformed = (
                Rotation.from_rotvec(axis * (2 * np.pi / order)).apply(sample - origin)
                + origin
            )
        distances, _ = tree.query(transformed)
        return {
            "kind": kind,
            "origin": origin.tolist(),
            "axis": axis.tolist(),
            "order": order,
            "agreement": round(float(np.mean(distances <= tolerance)), 4),
            "median_error": round(float(np.median(distances)), 6),
        }

    if edited is not None:
        kind, order = edited.get("kind"), edited.get("order")
        try:
            origin = np.asarray(edited.get("origin"), dtype=float)
            axis = np.asarray(edited.get("axis"), dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError("QUEST_SYMMETRY_AXIS_INVALID") from exc
        if (
            kind not in ("mirror", "rotation")
            or type(order) is not int
            or order not in ((0,) if kind == "mirror" else (2, 3, 4, 5, 6, 8))
            or origin.shape != (3,)
            or axis.shape != (3,)
            or not np.isfinite(origin).all()
            or not np.isfinite(axis).all()
            or not 1e-6 <= np.linalg.norm(axis) <= 1e6
            or np.linalg.norm(origin - center) > extent * 2
        ):
            raise ValueError("QUEST_SYMMETRY_AXIS_INVALID")
        return [score(kind, origin, axis / np.linalg.norm(axis), order)]

    result: list[dict[str, Any]] = []
    axes: list[np.ndarray] = []
    for axis in (*basis.T[::-1], *np.eye(3)):
        if any(abs(axis @ other) > 0.985 for other in axes):
            continue
        axes.append(axis)
        lo, hi = np.quantile(points @ axis, [0.01, 0.99])
        origin = center + (((lo + hi) / 2) - center @ axis) * axis
        mirror = max(
            (score("mirror", point, axis, 0) for point in (center, origin)),
            key=lambda item: (item["agreement"], -item["median_error"]),
        )
        if mirror["agreement"] >= 0.65:
            result.append(mirror)
        for order in (8, 6, 5, 4, 3, 2):
            rotation = score("rotation", center, axis, order)
            if rotation["agreement"] >= 0.8:
                result.append(rotation)
                break
    return sorted(
        result,
        key=lambda item: (-item["agreement"], item["median_error"], -item["order"]),
    )[:8]
