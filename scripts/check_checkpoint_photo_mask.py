"""Check whether supplied masks survive checkpoint restore into the photo backend."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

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

    class Engine:
        def __init__(self):
            self.mask_recomputations = 0
            self.seen_mask_sums = []

        def extract_foreground_mask(self, image):
            self.mask_recomputations += 1
            return np.full(image.shape[:2], 255, dtype=np.uint8)

        def triangulate_dense_stereo_views(self, *args, **kwargs):
            self.seen_mask_sums = [
                int(kwargs["mask1"].sum()),
                int(kwargs["mask2"].sum()),
            ]
            return SimpleNamespace(status="FAILED", points_3d=np.empty((0, 3)))

        triangulate_stereo_views = triangulate_dense_stereo_views

        def compute_visual_hull(self, *args, **kwargs):
            return np.empty((0, 3), dtype=np.float32)

    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    restored, _, _ = restore_pipeline_state(arrays, state)
    backend = PhotogrammetryBackend()
    results = {}
    for label, current in (("before", evidence), ("after", restored)):
        engine = Engine()
        backend._engine = engine
        request = ReconstructionRequest(
            request_id=label,
            observations=list(current.observations.values()),
            target_regions=[],
        )
        result = backend.execute(request)
        results[label] = {
            "failure_code": result.failure_code,
            "mask_recomputations": engine.mask_recomputations,
            "mask_sums": engine.seen_mask_sums,
        }
    assert results["before"]["mask_sums"] == [0, 0]
    assert results["after"]["mask_sums"] == [65280, 65280]
    assert (
        results["before"]["mask_recomputations"] == 0
        and results["after"]["mask_recomputations"] == 2
    )
    Path(
        "docs/superpowers/evidence/checkpoint-photo-mask-witness-2026-12-01.json"
    ).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
