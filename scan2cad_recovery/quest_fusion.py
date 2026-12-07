"""Bounded multi-view review evidence aggregation for rotating Quest targets.

Input points are already in the tracked object-local Unity frame (mm).
Deduplicates 2mm voxels across multiple stereo pairs; does NOT reconstruct
faces, validate registration, certify dimensions, or infer unseen surfaces.
"""

from __future__ import annotations

import heapq

import numpy as np


class BoundedReviewFusion:
    """Deterministically retain a bounded spatial sample across all views."""

    def __init__(self, *, max_points: int = 25_000, voxel_mm: float = 2.0):
        if type(max_points) is not int or not 1 <= max_points <= 25_000:
            raise ValueError("REVIEW_FUSION_POINT_LIMIT_INVALID")
        if not isinstance(voxel_mm, (int, float)) or not 0.5 <= voxel_mm <= 20:
            raise ValueError("REVIEW_FUSION_VOXEL_INVALID")
        self.max_points = max_points
        self.voxel_mm = float(voxel_mm)
        self._points: dict[tuple[int, int, int], tuple[float, float, float]] = {}
        # Heap ordering uses BOTH hash priority and voxel coordinates.
        # This makes tie handling independent of the camera-view order.
        self._heap: list[tuple[int, tuple[int, int, int], tuple[int, int, int]]] = []
        self.total_samples = 0
        self.views_with_points = 0

    @property
    def point_count(self) -> int:
        return len(self._points)

    @staticmethod
    def _priority(key: tuple[int, int, int]) -> int:
        # Deterministic three-dimensional spatial hash. Lower priorities are
        # retained when the review-point budget is saturated. No randomness.
        x, y, z = key
        return ((x * 73856093) ^ (y * 19349663) ^ (z * 83492791)) & 0xFFFFFFFF

    def add(self, flat_xyz_mm: list[float]) -> int:
        values = np.asarray(flat_xyz_mm, dtype=np.float64)
        if (
            values.ndim != 1
            or values.size % 3
            or values.size > 3 * 2400
            or not np.isfinite(values).all()
            or (values.size and np.max(np.abs(values)) > 400)
        ):
            raise ValueError("REVIEW_FUSION_INPUT_INVALID")
        if values.size == 0:
            return 0
        self.views_with_points += 1
        self.total_samples += values.size // 3
        added = 0
        points = values.reshape((-1, 3))
        voxels = np.floor(points / self.voxel_mm).astype(np.int32)
        for point, voxel in zip(points, voxels, strict=True):
            key: tuple[int, int, int] = (
                int(voxel[0]), int(voxel[1]), int(voxel[2])
            )
            if key in self._points:
                continue
            priority = self._priority(key)
            if len(self._points) == self.max_points:
                # The maximum priority is at the front (negative heap key).
                worst = self._heap[0]
                worst_rank = (-worst[0], tuple(-v for v in worst[1]))
                if (priority, key) >= worst_rank:
                    continue
                _, _, evicted = heapq.heappop(self._heap)
                self._points.pop(evicted)
            self._points[key] = (float(point[0]), float(point[1]), float(point[2]))
            heap_entry: tuple[
                int, tuple[int, int, int], tuple[int, int, int]
            ] = (-priority, (-key[0], -key[1], -key[2]), key)
            heapq.heappush(self._heap, heap_entry)
            added += 1
        return added

    def snapshot(self) -> list[float]:
        """Flatten a stable, current, bounded view of all accepted frames."""
        ordered = sorted(self._points, key=lambda cell: (self._priority(cell), cell))
        return [round(coord, 3) for cell in ordered for coord in self._points[cell]]
