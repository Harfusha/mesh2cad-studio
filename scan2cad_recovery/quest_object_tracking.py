"""Model-anchored, markerless 6DoF tracking from stereo feature correspondences."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
from typing import Any

from .metrology_jig_calibration import solve_rigid_kabsch_umeyama
from .quest_stereo_preview import _mutual_orb_matches

MIN_FEATURES = 12


def _spread(points: npt.NDArray[np.float64]) -> bool:
    if len(points) < MIN_FEATURES:
        return False
    centered = points - points.mean(axis=0)
    span = np.linalg.svd(centered, compute_uv=False) / np.sqrt(len(points))
    return bool(span[1] >= 0.003)


def _fit_rigid(
    source: npt.NDArray[np.float64],
    target: npt.NDArray[np.float64],
    tolerance: float,
) -> npt.NDArray[np.float64] | None:
    """Fit surveyed feature correspondences, with outlier and spread gates."""
    if not _spread(source) or not _spread(target):
        return None
    rng = np.random.default_rng(42)
    best: npt.NDArray[np.bool_] | None = None
    most_inliers = 0
    for _ in range(96):
        indices = rng.choice(len(source), 3, replace=False)
        a, b, c = source[indices]
        if np.linalg.norm(np.cross(b - a, c - a)) < 0.00002:
            continue
        rot, offset, _, _ = solve_rigid_kabsch_umeyama(
            source[indices], target[indices], with_scale=False
        )
        error = np.linalg.norm(source @ rot.T + offset - target, axis=1)
        inliers = error <= tolerance
        count = int(np.count_nonzero(inliers))
        if count > most_inliers:
            best, most_inliers = inliers, count
            if (
                count >= 0.94 * len(source)
                and np.median(error[inliers]) <= 0.35 * tolerance
            ):
                break
    if best is None or most_inliers < max(MIN_FEATURES, 0.65 * len(source)) or not _spread(source[best]):
        return None
    rot, offset, _, rmse = solve_rigid_kabsch_umeyama(
        source[best], target[best], with_scale=False
    )
    if rmse > 0.7 * tolerance:
        return None
    result = np.eye(4)
    result[:3, :3], result[:3, 3] = rot, offset
    return np.asarray(result, dtype=np.float64)


def _angle(
    first: npt.NDArray[np.float64], second: npt.NDArray[np.float64]
) -> float:
    relative = first[:3, :3].T @ second[:3, :3]
    return float(np.degrees(np.arccos(np.clip((np.trace(relative) - 1) / 2, -1, 1))))


class QuestObjectTracker:
    """Session-local feature anchors close to the already calibrated source."""

    def __init__(self, reference: npt.NDArray[np.float64]) -> None:
        if len(reference) < MIN_FEATURES or not np.isfinite(reference).all():
            raise ValueError("QUEST_MARKERLESS_REFERENCE_REQUIRED")
        self.surface = cKDTree(reference)
        self.center = reference.mean(axis=0)
        extent = float(np.linalg.norm(np.ptp(reference, axis=0)))
        self.tolerance = float(np.clip(extent * 0.04, 0.004, 0.009))
        margin = float(np.clip(extent * 0.35, 0.03, 0.12))
        self.bounds = (reference.min(axis=0) - margin, reference.max(axis=0) + margin)
        self.banks: list[
            tuple[npt.NDArray[np.float64], npt.NDArray[np.uint8], npt.NDArray[np.float64]]
        ] = []
        self.pose: npt.NDArray[np.float64] | None = None
        self.measurement_verified = False
        self.previous: tuple[
            npt.NDArray[np.uint8], npt.NDArray[np.float32], npt.NDArray[np.float64]
        ] | None = None
        self.misses = 0

    def _anchor(
        self,
        stage: npt.NDArray[np.float64],
        descriptors: npt.NDArray[np.uint8],
        pose: npt.NDArray[np.float64],
    ) -> bool:
        local = (stage - pose[:3, 3]) @ pose[:3, :3]
        distance, _ = self.surface.query(local, distance_upper_bound=self.tolerance)
        near = np.isfinite(distance)
        if not _spread(local[near]):
            return False
        self.banks.append((local[near], descriptors[near], pose))
        if len(self.banks) > 4:
            self.banks.pop(1)
        return True

    def review_points(
        self, stage: npt.NDArray[np.float64], pose: npt.NDArray[np.float64]
    ) -> npt.NDArray[np.float64]:
        local = (stage - pose[:3, 3]) @ pose[:3, :3]
        lower, upper = self.bounds
        return np.asarray(
            local[((local >= lower) & (local <= upper)).all(axis=1)],
            dtype=np.float64,
        )

    def _center_displacement(
        self, first: npt.NDArray[np.float64], second: npt.NDArray[np.float64]
    ) -> float:
        delta = (
            (first[:3, :3] - second[:3, :3]) @ self.center
            + first[:3, 3]
            - second[:3, 3]
        )
        return float(np.linalg.norm(delta))

    def _temporal_pose(
        self,
        cv2: Any,
        stage: npt.NDArray[np.float64],
        pixels: npt.NDArray[np.float32] | None,
        gray: npt.NDArray[np.uint8] | None,
    ) -> npt.NDArray[np.float64] | None:
        if self.previous is None or pixels is None or gray is None:
            return None
        previous_gray, previous_pixels, local = self.previous
        if previous_gray.shape != gray.shape:
            return None
        forward, found, _ = cv2.calcOpticalFlowPyrLK(
            previous_gray, gray, previous_pixels, None
        )
        if forward is None:
            return None
        keep = found.ravel().astype(bool) & np.isfinite(forward.reshape(-1, 2)).all(
            axis=1
        )
        if keep.sum() < MIN_FEATURES:
            return None
        forward = forward[keep]
        back, returned, _ = cv2.calcOpticalFlowPyrLK(gray, previous_gray, forward, None)
        if back is None:
            return None
        stable = returned.ravel().astype(bool) & (
            np.linalg.norm(back.reshape(-1, 2) - previous_pixels[keep], axis=1) < 1.2
        )
        gap, index = cKDTree(pixels).query(
            forward.reshape(-1, 2)[stable], distance_upper_bound=2.5
        )
        close = np.isfinite(gap)
        nearest = np.argsort(gap[close])
        _, unique = np.unique(index[close][nearest], return_index=True)
        selected = nearest[unique]
        return _fit_rigid(
            local[keep][stable][close][selected],
            stage[index[close][selected]],
            self.tolerance,
        )

    def _confirm(
        self,
        stage: npt.NDArray[np.float64],
        pixels: npt.NDArray[np.float32] | None,
        gray: npt.NDArray[np.uint8] | None,
        pose: npt.NDArray[np.float64],
    ) -> npt.NDArray[np.float64]:
        self.pose = pose
        self.measurement_verified = True
        self.misses = 0
        self.previous = None
        if pixels is not None and gray is not None:
            local = (stage - pose[:3, 3]) @ pose[:3, :3]
            distance, _ = self.surface.query(local, distance_upper_bound=self.tolerance)
            near = np.flatnonzero(np.isfinite(distance))[:180]
            if len(near) >= MIN_FEATURES:
                self.previous = (gray, pixels[near], local[near])
        return pose

    def miss(self) -> None:
        self.previous = None
        self.measurement_verified = False
        self.misses += 1

    def observe(
        self,
        stage: npt.NDArray[np.float64],
        descriptors: npt.NDArray[np.uint8],
        initial: npt.NDArray[np.float64],
        *,
        pixels: npt.NDArray[np.float32] | None = None,
        gray: npt.NDArray[np.uint8] | None = None,
    ) -> npt.NDArray[np.float64] | None:
        self.measurement_verified = False
        if not _spread(stage):
            self.miss()
            return None
        if not self.banks:
            if self._anchor(stage, descriptors, initial):
                return self._confirm(stage, pixels, gray, initial)
            return None
        if self.pose is None:
            self.miss()
            return None

        import cv2

        temporal = self._temporal_pose(cv2, stage, pixels, gray)
        self.previous = None
        if temporal is not None and (
            _angle(self.pose, temporal) > 38
            or self._center_displacement(self.pose, temporal) > 0.12
        ):
            temporal = None

        # A match to the initial view resets accumulated error when that view returns.
        disagreement = False
        for index in [0, *range(len(self.banks) - 1, 0, -1)]:
            anchors, known_descriptors, _ = self.banks[index]
            matches = _mutual_orb_matches(cv2, known_descriptors, descriptors)
            if len(matches) < MIN_FEATURES:
                continue
            src = anchors[[match.queryIdx for match in matches]]
            target = stage[[match.trainIdx for match in matches]]
            pose = _fit_rigid(src, target, self.tolerance)
            if pose is None:
                continue
            if (
                _angle(self.pose, pose) > 38
                or self._center_displacement(self.pose, pose) > 0.12
            ):
                # Large relocks require a direct match to the original view and stronger support.
                residuals = np.linalg.norm(
                    src @ pose[:3, :3].T + pose[:3, 3] - target, axis=1
                )
                if (
                    index != 0
                    or self.misses < 3
                    or len(matches) < 20
                    or np.mean(residuals <= self.tolerance * 0.7) < 0.85
                    or self._center_displacement(self.pose, pose) > 0.35
                ):
                    continue
            if temporal is not None and (
                _angle(temporal, pose) > 10
                or self._center_displacement(temporal, pose) > 2 * self.tolerance
            ):
                disagreement = True
                continue
            if _angle(self.banks[-1][2], pose) >= 12:
                self._anchor(stage, descriptors, pose)
            return self._confirm(stage, pixels, gray, pose)
        # One preview update can bridge descriptor loss. It never advances an anchor.
        self.miss()
        return None if disagreement else temporal
