"""Verify checkpoint restores supplied photo masks without recomputing them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from scan2cad_recovery.adaptive.backends.photogrammetry_backend import (
    PhotogrammetryBackend,
)
from scan2cad_recovery.adaptive.checkpoint import (
    restore_pipeline_state,
    serialize_pipeline_state,
)
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.photogrammetry import (
    CameraParameters,
    PhotogrammetryEngine,
    PhotogrammetryResult,
)


def main() -> None:
    image = np.full((16, 16, 3), 127, dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    evidence = EvidenceMap()
    for i in range(2):
        evidence.add_observation(
            Observation(
                id=str(i),
                asset_hash=str(i),
                source_kind="REFERENCE_PHOTO",
                metadata={
                    "image_bgr": image.copy(),
                    "image_bytes": encoded.tobytes(),
                    "foreground_mask": np.zeros((16, 16), dtype=np.uint8),
                    "k_matrix": np.eye(3),
                    "r_mat": np.eye(3),
                    "t_vec": np.array([[0.0], [0.0], [50.0]]),
                    "units": "mm",
                },
            )
        )

    class Engine(PhotogrammetryEngine):
        def __init__(self) -> None:
            super().__init__()
            self.mask_recomputations = 0
            self.seen_mask_sums: list[int] = []

        def extract_foreground_mask(
            self, image_bgr: np.ndarray, rect: tuple[int, int, int, int] | None = None
        ) -> np.ndarray:
            self.mask_recomputations += 1
            return np.full(image_bgr.shape[:2], 255, dtype=np.uint8)

        def triangulate_dense_stereo_views(
            self,
            img1: np.ndarray,
            img2: np.ndarray,
            cam1: CameraParameters,
            cam2: CameraParameters,
            num_disparities: int = 64,
            block_size: int = 7,
            mask1: np.ndarray | None = None,
            mask2: np.ndarray | None = None,
            max_points: int = 50_000,
        ) -> PhotogrammetryResult:
            assert mask1 is not None and mask2 is not None
            self.seen_mask_sums = [
                int(mask1.sum()),
                int(mask2.sum()),
            ]
            return PhotogrammetryResult(
                status="FAILED", points_3d=np.empty((0, 3), dtype=np.float32)
            )

        def compute_visual_hull(
            self,
            masks: list[np.ndarray],
            cameras: list[CameraParameters],
            bounds: tuple[tuple[float, float, float], tuple[float, float, float]],
            voxel_resolution_mm: float = 3.0,
            max_grid_voxels: int = 400_000,
        ) -> np.ndarray:
            return np.empty((0, 3), dtype=np.float32)

    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    restored, _, _ = restore_pipeline_state(arrays, state)
    backend = PhotogrammetryBackend()
    results: dict[str, dict[str, Any]] = {}
    for label, current in (("before", evidence), ("after", restored)):
        engine = Engine()
        backend._engine = engine
        request = ReconstructionRequest(
            request_id=label,
            observations=list(current.observations.values()),
            target_regions=[],
        )
        backend_result = backend.execute(request)
        results[label] = {
            "failure_code": backend_result.failure_code,
            "mask_recomputations": engine.mask_recomputations,
            "mask_sums": engine.seen_mask_sums,
        }
    assert results["before"]["mask_sums"] == [0, 0]
    assert results["after"]["mask_sums"] == [0, 0]
    assert (
        results["before"]["mask_recomputations"] == 0
        and results["after"]["mask_recomputations"] == 0
    )
    report = {
        "backend_results": results,
        "conclusion": "supplied zero masks survive checkpoint restore without recomputation",
        "limits": "controlled in-memory synthetic observations; no physical photogrammetry evidence",
    }
    report_path = Path(
        "docs/superpowers/evidence/checkpoint-photo-mask-preservation-2026-12-08.json"
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
