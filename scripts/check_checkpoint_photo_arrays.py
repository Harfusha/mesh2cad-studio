"""Check photo-array behavior through real checkpoint serialization and restore."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from scan2cad_recovery.adaptive.backends.photogrammetry_backend import (
    PhotogrammetryBackend,
)
from scan2cad_recovery.adaptive.checkpoint import (
    restore_pipeline_state,
    serialize_pipeline_state,
)
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest, Region
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-bytes", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "docs/superpowers/evidence/checkpoint-photo-array-witness-2026-12-01.json"
        ),
    )
    options = parser.parse_args()
    rng = np.random.default_rng(42)
    evidence = EvidenceMap()
    for i in range(2):
        image = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)
        metadata: dict[str, Any] = {"image_bgr": image}
        if options.with_bytes:
            import cv2

            ok, encoded = cv2.imencode(".jpg", image)
            assert ok
            metadata["image_bytes"] = encoded.tobytes()
            metadata["image_bgr"] = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        evidence.add_observation(
            Observation(
                id=f"photo-{i}",
                asset_hash=f"hash-{i}",
                source_kind="REFERENCE_PHOTO",
                metadata=metadata,
            )
        )
    request = ReconstructionRequest(
        request_id="before",
        observations=list(evidence.observations.values()),
        target_regions=[],
    )
    backend = PhotogrammetryBackend()
    region = Region(id="photo-check", bounds=((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)))
    assert backend.applicable(request, region) is True
    start = time.perf_counter()
    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    serialize_ms = (time.perf_counter() - start) * 1000
    start = time.perf_counter()
    restored, _, _ = restore_pipeline_state(arrays, state)
    restore_ms = (time.perf_counter() - start) * 1000
    restored_request = ReconstructionRequest(
        request_id="after",
        observations=list(restored.observations.values()),
        target_regions=[],
    )
    after = backend.applicable(restored_request, region)
    result = backend.execute(restored_request)
    types = [
        type(obs.metadata["image_bgr"]).__name__
        for obs in restored.observations.values()
    ]
    assert types == ["ndarray", "ndarray"]
    assert after is True
    for before, after_obs in zip(
        request.observations, restored_request.observations, strict=True
    ):
        before_image = before.metadata["image_bgr"]
        restored_image = after_obs.metadata["image_bgr"]
        assert isinstance(before_image, np.ndarray)
        assert isinstance(restored_image, np.ndarray)
        np.testing.assert_array_equal(before_image, restored_image)
    assert result.failure_code == "MISSING_OR_UNVERIFIED_CAMERA_POSE"
    report = {
        "input": "two synthetic 480x640 BGR ndarray photos",
        "encoded_photo_bytes_present": options.with_bytes,
        "serialize_ms": serialize_ms,
        "restore_ms": restore_ms,
        "metadata_types_after_restore": types,
        "applicable_before": True,
        "applicable_after": after,
        "backend_failure_after": result.failure_code,
    }
    options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
