"""Pointwise surface classification API, disabled until trained weights ship."""

from __future__ import annotations

from typing import Any

import numpy as np

SEGMENT_CLASSES = [
    "PLANAR_SURFACE",
    "CYLINDRICAL_SURFACE",
    "FILLET_TRANSITION",
    "HOLE_WALL",
    "FREEFORM_EDGE",
]
NUM_CLASSES = len(SEGMENT_CLASSES)


class NeuralPointSegmenter:
    """Compatibility API that fails closed without a trained checkpoint."""

    def __init__(self, device: str | None = None) -> None:
        self._device = device or "cpu"

    def segment(
        self,
        points: np.ndarray,
        batch_size: int = 2048,
        fallback_to_geometric: bool = False,
    ) -> dict[str, Any]:
        pts = np.asarray(points, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3:
            raise ValueError("POINTS_MUST_HAVE_SHAPE_N_BY_3")
        if not np.isfinite(pts).all():
            raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")
        if len(pts) == 0:
            return {
                "labels": np.empty(0, dtype=np.int64),
                "class_names": [],
                "probabilities": np.empty((0, NUM_CLASSES), dtype=np.float32),
                "segment_point_indices": {name: [] for name in SEGMENT_CLASSES},
                "device": self._device,
                "point_count": 0,
                "model_available": False,
            }
        if fallback_to_geometric:
            from .geometric_segmenter import GeometricPointSegmenter

            return GeometricPointSegmenter().segment(pts)
        raise RuntimeError("NEURAL_MODEL_WEIGHTS_UNAVAILABLE")


def segment_point_cloud(
    points: np.ndarray, fallback_to_geometric: bool = False
) -> dict[str, Any]:
    """Segment points, using deterministic geometric segmentation if fallback is enabled."""
    return NeuralPointSegmenter().segment(
        points, fallback_to_geometric=fallback_to_geometric
    )


def segment_point_cloud_geometric(points: np.ndarray) -> dict[str, Any]:
    """Segment points deterministically using multi-primitive RANSAC without neural weights."""
    from .geometric_segmenter import GeometricPointSegmenter

    return GeometricPointSegmenter().segment(points)
