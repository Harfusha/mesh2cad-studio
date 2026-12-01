"""Compare current and prototype photo checkpoints using the real file store."""

from __future__ import annotations

import argparse
import json
import struct
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore
from scripts.screen_checkpoint_photo_array_storage import (
    build_candidate,
    restore_candidate,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-mask", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "docs/superpowers/evidence/checkpoint-photo-file-witness-2026-12-01.json"
        ),
    )
    options = parser.parse_args()
    rng = np.random.default_rng(42)
    evidence = EvidenceMap()
    for i in range(2):
        raw_image = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", raw_image)
        assert ok
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        metadata = {"image_bgr": image, "image_bytes": encoded.tobytes()}
        if not options.no_mask:
            metadata["foreground_mask"] = (
                rng.integers(0, 2, (480, 640), dtype=np.uint8) * 255
            )
        evidence.add_observation(
            Observation(
                id=f"photo-{i}",
                asset_hash=f"hash-{i}",
                source_kind="REFERENCE_PHOTO",
                metadata=metadata,
            )
        )
    report = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-photo-checkpoint-") as temp_dir:
        for label, func in (
            ("original", checkpoint.serialize_pipeline_state),
            ("candidate", build_candidate()),
        ):
            store = ReconstructionCheckpointStore(
                Path(temp_dir) / label, source_sha256="a" * 64, parameters={}
            )
            start = time.perf_counter()
            arrays, state = func(
                evidence, [], step=1, action_trace=[], ranker=ActionRanker()
            )
            store.save("adaptive_step_000001", arrays, state)
            save_ms = (time.perf_counter() - start) * 1000
            path = store.directory / "adaptive_step_000001.s2ccp"
            size = path.stat().st_size
            with path.open("rb") as stream:
                assert stream.read(7) == b"S2CCP1\n"
                header_bytes = struct.unpack(">I", stream.read(4))[0]
            start = time.perf_counter()
            try:
                loaded = store.load("adaptive_step_000001")
                assert loaded is not None
                restored, _, _ = (
                    checkpoint.restore_pipeline_state
                    if label == "original"
                    else restore_candidate
                )(*loaded)
                for obs_id, before in evidence.observations.items():
                    for key in (
                        ("image_bgr",)
                        if options.no_mask
                        else ("image_bgr", "foreground_mask")
                    ):
                        assert (
                            restored.observations[obs_id].metadata[key].tobytes()
                            == before.metadata[key].tobytes()
                        )
            except Exception as exc:
                report[label] = {
                    "save_ms": save_ms,
                    "file_bytes": size,
                    "header_bytes": header_bytes,
                    "load_error_type": type(exc).__name__,
                    "load_error": str(exc),
                }
            else:
                report[label] = {
                    "save_ms": save_ms,
                    "file_bytes": size,
                    "header_bytes": header_bytes,
                    "load_ms": (time.perf_counter() - start) * 1000,
                    "restored": "photo arrays byte-identical",
                }
    assert report["original"]["header_bytes"] > 1_000_000
    assert report["original"].get("load_error") == "CHECKPOINT_INVALID"
    assert report["candidate"].get("restored") == "photo arrays byte-identical"
    options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
