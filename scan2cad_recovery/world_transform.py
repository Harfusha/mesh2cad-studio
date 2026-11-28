"""Canonical double-precision transform between world and local millimeter frames."""

from __future__ import annotations

import numpy as np


class WorldTransform:
    """Translation-only world/local transform for numerically stable GPU work."""

    def __init__(self, origin_mm: np.ndarray | tuple[float, float, float]):
        origin = np.asarray(origin_mm, dtype=np.float64)
        if origin.shape != (3,) or not np.isfinite(origin).all():
            raise ValueError("WORLD_TRANSFORM_ORIGIN_INVALID")
        self._origin_mm = origin.copy()
        self._origin_mm.setflags(write=False)

    @property
    def origin_mm(self) -> np.ndarray:
        return self._origin_mm

    @staticmethod
    def _points(points: np.ndarray) -> np.ndarray:
        values = np.asarray(points, dtype=np.float64)
        if values.ndim < 1 or values.shape[-1] != 3 or not np.isfinite(values).all():
            raise ValueError("WORLD_TRANSFORM_POINTS_INVALID")
        return values

    def to_local(self, world_points_mm: np.ndarray) -> np.ndarray:
        return self._points(world_points_mm) - self._origin_mm

    def to_world(self, local_points_mm: np.ndarray) -> np.ndarray:
        return self._points(local_points_mm) + self._origin_mm
