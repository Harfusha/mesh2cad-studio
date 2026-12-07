"""A stage-fixed search region shared by sparse, marker and dense stereo."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Any

import numpy as np
import numpy.typing as npt

from .quest_capture import CaptureError, _matrix, _number


@dataclass(frozen=True)
class ImageRegion:
    polygon: npt.NDArray[np.float32]
    bounds: tuple[int, int, int, int]

    def mask(
        self, cv2: Any, x: int, y: int, width: int, height: int
    ) -> npt.NDArray[np.uint8]:
        mask = np.zeros((height, width), dtype=np.uint8)
        vertices = np.rint(self.polygon - [x, y]).astype(np.int32)
        cv2.fillConvexPoly(mask, vertices, 255)
        return mask


@dataclass(frozen=True)
class CaptureRegion:
    box_to_stage: npt.NDArray[np.float64]
    half_size: npt.NDArray[np.float64]

    @classmethod
    def parse(cls, raw: object) -> CaptureRegion:
        try:
            if not isinstance(raw, dict) or raw.keys() != {
                "mode",
                "box_to_stage",
                "half_size_m",
            }:
                raise ValueError
            if (
                raw["mode"] != "box"
                or not isinstance(raw["half_size_m"], list)
                or len(raw["half_size_m"]) != 3
            ):
                raise ValueError
            half_size = np.asarray([_number(x) for x in raw["half_size_m"]])
            if np.any(half_size < 0.012) or np.any(half_size > 1.5):
                raise ValueError
            return cls(_matrix(raw["box_to_stage"], "CAPTURE_REGION_POSE"), half_size)
        except (ValueError, OverflowError) as exc:
            raise CaptureError("QUEST_CAPTURE_REGION_INVALID") from exc

    def contains(
        self, stage_points: npt.NDArray[np.float64]
    ) -> npt.NDArray[np.bool_]:
        local = (stage_points - self.box_to_stage[:3, 3]) @ self.box_to_stage[:3, :3]
        return np.asarray(
            (np.abs(local) <= self.half_size + 1e-8).all(axis=1), dtype=np.bool_
        )

    def project(
        self,
        cv2: Any,
        projection: npt.NDArray[np.float64],
        width: int,
        height: int,
    ) -> ImageRegion | None:
        signs = np.array(list(product((-1, 1), repeat=3)))
        local = signs * self.half_size
        stage = local @ self.box_to_stage[:3, :3].T + self.box_to_stage[:3, 3]
        vertices = np.column_stack((stage, np.ones(len(stage)))) @ projection.T
        # Clip the edges in homogeneous camera coordinates before the perspective divide.
        near = 0.04
        front = vertices[:, 2] >= near
        visible = list(vertices[front])
        for i in np.flatnonzero(front):
            for j in np.flatnonzero(~front):
                if np.count_nonzero(signs[i] != signs[j]) == 1:
                    lerp = (near - vertices[i, 2]) / (vertices[j, 2] - vertices[i, 2])
                    visible.append(vertices[i] + lerp * (vertices[j] - vertices[i]))
        if len(visible) < 3:
            return None
        v = np.asarray(visible)
        points = np.clip(v[:, :2] / v[:, 2, None], -100_000, 100_000).astype(np.float32)
        hull = cv2.convexHull(points).reshape(-1, 2)
        lo = np.maximum(0, np.floor(hull.min(axis=0))).astype(int)
        hi = np.minimum([width, height], np.ceil(hull.max(axis=0)) + 1).astype(int)
        if np.any(hi - lo < 8) or cv2.contourArea(hull) < 32:
            return None
        return ImageRegion(hull, (int(lo[0]), int(lo[1]), int(hi[0]), int(hi[1])))
