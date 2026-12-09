"""Compare hull prototype through the real photogrammetry backend with synthetic input."""

from __future__ import annotations

import dataclasses
import json
import statistics
import time
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module
from scan2cad_recovery.adaptive.backends.photogrammetry_backend import (
    PhotogrammetryBackend,
)
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
if TYPE_CHECKING or __package__:
    from scripts.screen_hull_conditional_projection import build_baseline
else:
    from screen_hull_conditional_projection import build_baseline


def canonical(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return {
            "dtype": value.dtype.str,
            "shape": value.shape,
            "bytes": value.tobytes().hex(),
        }
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, set):
        return sorted(canonical(item) for item in value)
    if isinstance(value, dict):
        return {key: canonical(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [canonical(item) for item in value]
    return value


def main() -> None:
    class Engine(module.PhotogrammetryEngine):
        def triangulate_dense_stereo_views(
            self,
            img1: np.ndarray,
            img2: np.ndarray,
            cam1: module.CameraParameters,
            cam2: module.CameraParameters,
            num_disparities: int = 64,
            block_size: int = 7,
            mask1: np.ndarray | None = None,
            mask2: np.ndarray | None = None,
            max_points: int = 50_000,
        ) -> module.PhotogrammetryResult:
            return module.PhotogrammetryResult(
                points_3d=np.array([[1.0, 2.0, 3.0]], dtype=np.float32),
                colors=None,
                reprojection_errors=np.array([0.25], dtype=np.float32),
            )

    photos = [
        Observation(
            id=str(index),
            asset_hash=str(index),
            source_kind="REFERENCE_PHOTO",
            metadata={
                "image_bgr": np.full((32, 32, 3), 100 + index, dtype=np.uint8),
                "foreground_mask": np.full((32, 32), 255, dtype=np.uint8),
                "k_matrix": np.array([[16.0, 0, 16], [0, 16.0, 16], [0, 0, 1]]),
                "r_mat": np.eye(3),
                "t_vec": np.array([[float(index * 3)], [0], [20.0]]),
                "units": "mm",
            },
        )
        for index in range(4)
    ]
    scan = Observation(
        id="scan",
        asset_hash="scan",
        source_kind="FERRET_SCAN",
        samples=np.array([[-145, -145, -145], [145, 145, 145]], dtype=np.float32),
    )
    request = ReconstructionRequest(
        request_id="screen", observations=[*photos, scan], target_regions=[]
    )
    backend = PhotogrammetryBackend()
    backend._engine = Engine()
    production = module.PhotogrammetryEngine.compute_visual_hull
    cuda = module._compute_visual_hull_cuda
    baseline_builder: Callable[[], Any] = build_baseline
    baseline = baseline_builder()
    timings: dict[str, list[float]] = {"production": [], "baseline": []}
    expected = None
    try:
        module._compute_visual_hull_cuda = lambda *args: None
        for i in range(3):
            for label, func in (
                (("production", production), ("baseline", baseline))
                if i % 2 == 0
                else (("baseline", baseline), ("production", production))
            ):
                setattr(module.PhotogrammetryEngine, "compute_visual_hull", func)
                start = time.perf_counter()
                result = backend.execute(request)
                timings[label].append((time.perf_counter() - start) * 1000)
                encoded = json.dumps(
                    canonical(dataclasses.asdict(result)), sort_keys=True
                )
                assert result.status == "SUCCESS"
                if expected is None:
                    expected = encoded
                else:
                    assert encoded == expected
    finally:
        setattr(module.PhotogrammetryEngine, "compute_visual_hull", production)
        module._compute_visual_hull_cuda = cuda
    evidence = {
        "workload": "synthetic four-photo real backend, stub stereo, real CPU hull",
        "milliseconds": timings,
        "median_ms": {
            key: statistics.median(values) for key, values in timings.items()
        },
        "result": "complete backend result identical",
    }
    Path(
        "docs/superpowers/evidence/hull-backend-integration-screen-2026-12-01.json"
    ).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
