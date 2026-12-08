"""Verify production photo checkpoint round trips through the real file store."""

from __future__ import annotations

import argparse
import json
import struct
import tempfile
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-mask", action="store_true")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(tempfile.gettempdir()) / "checkpoint-photo-file-witness.json",
    )
    options = parser.parse_args()
    rng = np.random.default_rng(42)
    evidence = EvidenceMap()
    for i in range(2):
        raw_image = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)
        ok, encoded = cv2.imencode(".jpg", raw_image)
        assert ok
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError("PHOTO_DECODE_FAILED")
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
    with tempfile.TemporaryDirectory(prefix="scan2cad-photo-checkpoint-") as temp_dir:
        store = ReconstructionCheckpointStore(
            Path(temp_dir), source_sha256="a" * 64, parameters={}
        )
        start = time.perf_counter()
        arrays, state = checkpoint.serialize_pipeline_state(
            evidence, [], step=1, action_trace=[], ranker=ActionRanker()
        )
        store.save("adaptive_step_000001", arrays, state)
        save_ms = (time.perf_counter() - start) * 1000
        path = store.directory / "adaptive_step_000001.s2ccp"
        with path.open("rb") as stream:
            assert stream.read(7) == b"S2CCP1\n"
            header = stream.read(4)
            if len(header) != 4:
                raise ValueError("CHECKPOINT_INVALID")
            header_bytes = struct.unpack(">I", header)[0]
        start = time.perf_counter()
        loaded = store.load("adaptive_step_000001")
        if loaded is None:
            raise RuntimeError("Saved checkpoint missing")
        restored, _, _ = checkpoint.restore_pipeline_state(*loaded)
        photo_keys = ("image_bgr",) if options.no_mask else (
            "image_bgr",
            "foreground_mask",
        )
        for obs_id, before in evidence.observations.items():
            after = restored.observations[obs_id]
            for key in photo_keys:
                original_array = before.metadata[key]
                restored_array = after.metadata.get(key)
                if not isinstance(original_array, np.ndarray) or not isinstance(
                    restored_array, np.ndarray
                ):
                    raise AssertionError(f"{key} did not restore as an array")
                assert restored_array.dtype == original_array.dtype
                assert restored_array.tobytes() == original_array.tobytes()
        report: dict[str, Any] = {
            "schema_version": state["schema_version"],
            "file_bytes": path.stat().st_size,
            "header_bytes": header_bytes,
            "save_ms": save_ms,
            "load_ms": (time.perf_counter() - start) * 1000,
            "photo_arrays": "byte-identical after file-store restore",
            "limitations": "synthetic images; single-run timings are not a benchmark",
        }
    options.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
