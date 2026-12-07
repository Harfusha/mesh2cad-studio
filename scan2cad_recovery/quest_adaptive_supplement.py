"""Adaptive view selection and corroboration for a single calibrated Quest scan."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
from scipy.sparse.csgraph import connected_components  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
from typing import Any


_INDEPENDENT_VIEW = np.cos(np.deg2rad(14))
_ANGLES = np.array([(yaw, pitch) for pitch in (-40, 0, 40) for yaw in range(-180, 180, 45)])
_YAW, _PITCH = np.deg2rad(_ANGLES).T
_DIRECTIONS = np.column_stack((np.sin(_YAW) * np.cos(_PITCH), np.sin(_PITCH), np.cos(_YAW) * np.cos(_PITCH)))


class AdaptiveSupplement:
    """Keep observed additions only when separate angles support the same region."""

    def __init__(
        self, source_mm: npt.ArrayLike, *, open_edges_mm: npt.ArrayLike = ()
    ) -> None:
        source = np.asarray(source_mm, dtype=float)
        if source.ndim != 2 or source.shape[1] != 3 or len(source) < 12 or not np.isfinite(source).all():
            raise ValueError("QUEST_SUPPLEMENT_SOURCE_REQUIRED")
        lower, upper = source.min(axis=0), source.max(axis=0)
        self.center = (lower + upper) / 2
        self.bounds = (lower - 32, upper + 32)
        self.reference = cKDTree(source)
        edges = np.asarray(open_edges_mm, dtype=float).reshape(-1, 3)
        edges = edges[np.isfinite(edges).all(axis=1)]
        self.open_edges = edges[::max(1, (len(edges) + 239) // 240)]
        self.directions: list[np.ndarray] = []
        self.voxels: dict[tuple[int, int, int], tuple[np.ndarray, np.ndarray, bool]] = {}
        self.useful_views = 0
        self.skipped_views = 0
        self._confirmed: list[float] | None = None
        self._coverage: dict[str, Any] | None = None
        self._coverage_version = 0

    def _direction(self, frame: dict[str, Any]) -> np.ndarray:
        obj = np.asarray(frame["object_to_stage"], dtype=np.float64)
        camera = np.asarray(frame["camera_to_stage"], dtype=np.float64)
        relative = (camera[:3, 3] - obj[:3, 3]) @ obj[:3, :3] * 1000 - self.center
        length = np.linalg.norm(relative)
        return np.asarray(relative / max(length, 1e-6), dtype=np.float64)

    def new_angle(self, frame: dict[str, Any]) -> bool:
        direction = self._direction(frame)
        return all(direction @ previous < _INDEPENDENT_VIEW for previous in self.directions)

    def observe(self, frame: dict[str, Any], flat: list[float]) -> str:
        points = np.asarray(flat, dtype=float).reshape(-1, 3)
        low, high = self.bounds
        points = points[((points >= low) & (points <= high) & (np.abs(points) <= 400)).all(axis=1)]
        if len(points) < 12:
            self.skipped_views += 1
            return "INSUFFICIENT_SURFACE"

        direction = self._direction(frame)
        fresh_angle = self.new_angle(frame)
        updated = False
        keys = np.floor(points / 3).astype(int)
        _, unique = np.unique(keys, axis=0, return_index=True)
        history_keys = list(self.voxels)
        if history_keys:
            history = cKDTree([self.voxels[key][0] for key in history_keys])
            _, nearby = history.query(points[unique], k=4, distance_upper_bound=2.8)
        else:
            nearby = [[] for _ in unique]
        for index, neighbors in zip(unique, nearby, strict=True):
            point = points[index]
            key = (int(keys[index, 0]), int(keys[index, 1]), int(keys[index, 2]))
            neighbor_keys = [history_keys[i] for i in neighbors if i < len(history_keys)]
            if any(self.voxels[neighbor][2] for neighbor in neighbor_keys):
                continue
            independent = next(
                (neighbor for neighbor in neighbor_keys if self.voxels[neighbor][1] @ direction < _INDEPENDENT_VIEW),
                None,
            )
            if independent is not None:
                previous_point, previous_view, _ = self.voxels[independent]
                self.voxels[independent] = ((previous_point + point) * 0.5, previous_view, True)
                self._confirmed = None
                updated = True
            elif not neighbor_keys and key not in self.voxels and len(self.voxels) < 25_000:
                self.voxels[key] = (point, direction, False)
                updated = True
        if not (fresh_angle or updated):
            self.skipped_views += 1
            return "REPEATED_VIEW"
        if updated:
            self._coverage = None
            self._coverage_version += 1
        if fresh_angle:
            self.directions.append(direction)
        self.useful_views += 1
        return "VIEW_USED"

    def confirmed_points(self) -> list[float]:
        if self._confirmed is not None:
            return self._confirmed
        points = np.asarray([point for point, _, confirmed in self.voxels.values() if confirmed])
        self._confirmed = []
        if not len(points):
            return self._confirmed
        dist, _ = self.reference.query(points)
        neighbors = cKDTree(points).query_pairs(7.5, output_type="ndarray")
        graph = coo_matrix(
            (np.ones(len(neighbors), dtype=bool), (neighbors[:, 0], neighbors[:, 1])),
            shape=(len(points), len(points)),
        ).tocsr()
        _, labels = connected_components(graph, directed=False)
        attached = np.isin(labels, np.unique(labels[dist <= 7.5]))
        new_points = points[attached & (dist >= 2.8)]
        self._confirmed = new_points.round(3).ravel().tolist()
        return self._confirmed

    def summary(self) -> dict[str, int]:
        return {
            "useful_views": self.useful_views,
            "skipped_views": self.skipped_views,
            "independent_views": len(self.directions),
            "supported_points": len(self.confirmed_points()) // 3,
        }

    def coverage_overlay(self) -> dict[str, Any]:
        if self._coverage is not None:
            return self._coverage
        confirmed = np.asarray([point for point, _, multiple in self.voxels.values() if multiple])
        one_angle = np.asarray([point for point, _, multiple in self.voxels.values() if not multiple])
        edges = self.open_edges
        if len(confirmed) and len(edges):
            distance, _ = cKDTree(confirmed).query(edges)
            edges = edges[distance > 6]
        if len(one_angle):
            distance, _ = self.reference.query(one_angle)
            near = distance <= 8
            additions = np.asarray(self.confirmed_points()).reshape(-1, 3)
            if len(additions):
                novel_distance, _ = cKDTree(additions).query(one_angle)
                near |= novel_distance <= 8
                near &= novel_distance >= 2.8
            one_angle = one_angle[near & (distance >= 2.8)]
        one_angle = one_angle[::max(1, (len(one_angle) + 399) // 400)]
        self._coverage = {
            "version": self._coverage_version,
            "single_view_xyz_mm": one_angle.round(3).ravel().tolist(),
            "open_edge_xyz_mm": edges.round(3).ravel().tolist(),
            "coverage_verified": False,
        }
        return self._coverage

    def next_view(self) -> dict[str, Any]:
        if not self.directions:
            return {"status": "ADAPTIVE_VIEW_PENDING", "coverage_verified": False}
        # Favor adjacent new angles that can still see unresolved observations.
        similarity = _DIRECTIONS @ np.asarray(self.directions).T
        score = 1 - similarity.max(axis=1) - 2 * np.abs(similarity[:, -1] - 0.65)
        unresolved = [
            point - self.center for point, _, confirmed in self.voxels.values() if not confirmed
        ]
        if unresolved:
            rays = np.asarray(unresolved[:512])
            rays /= np.maximum(np.linalg.norm(rays, axis=1, keepdims=True), 1e-6)
            score += np.maximum(_DIRECTIONS @ rays.T, 0).mean(axis=1) * 0.3
        yaw, pitch = (int(value) for value in _ANGLES[int(np.argmax(score))])
        return {
            "status": "ADAPTIVE_VIEW_SUGGESTION",
            "yaw_deg": yaw, "pitch_deg": pitch,
            "center_mm": self.center.tolist(),
            "coverage_verified": False,
        }
