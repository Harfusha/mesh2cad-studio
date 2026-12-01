"""Check photo-array behavior through real checkpoint serialization and restore."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive.backends.photogrammetry_backend import (
    PhotogrammetryBackend,
    _decode_image_bgr,
)
from scan2cad_recovery.adaptive.checkpoint import (
    restore_pipeline_state,
    serialize_pipeline_state,
)
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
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
        metadata = {"image_bgr": image}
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
    assert backend.applicable(request, None) is True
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
    after = backend.applicable(restored_request, None)
    result = backend.execute(restored_request)
    types = [
        type(obs.metadata["image_bgr"]).__name__
        for obs in restored.observations.values()
    ]
    assert types == ["list", "list"]
    assert after is options.with_bytes
    if options.with_bytes:
        for before, after_obs in zip(
            request.observations, restored_request.observations
        ):
            assert np.array_equal(
                before.metadata["image_bgr"], _decode_image_bgr(after_obs.metadata)
            )
    assert result.failure_code == (
        "MISSING_OR_UNVERIFIED_CAMERA_POSE"
        if options.with_bytes
        else "MISSING_IMAGE_BYTES"
    )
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
