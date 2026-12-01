"""Check prototype rejection of malformed photo references and payloads."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scripts.screen_checkpoint_photo_schema3 import build_candidate, restore_candidate


def main() -> None:
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="photo",
            asset_hash="hash",
            source_kind="REFERENCE_PHOTO",
            metadata={
                "image_bgr": np.ones((8, 8, 3), dtype=np.uint8),
                "foreground_mask": np.zeros((8, 8), dtype=np.uint8),
            },
        )
    )
    arrays, state = build_candidate()(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    image_key = state["observations"][0]["photo_array_refs"]["image_bgr"]
    cases = {}
    for label in (
        "missing_payload",
        "removed_reference",
        "wrong_dtype",
        "wrong_rank",
        "unknown_field",
        "metadata_collision",
        "extra_payload",
    ):
        altered_arrays = dict(arrays)
        altered_state = copy.deepcopy(state)
        record = altered_state["observations"][0]
        if label == "missing_payload":
            del altered_arrays[image_key]
        elif label == "removed_reference":
            del record["photo_array_refs"]["image_bgr"]
        elif label == "wrong_dtype":
            altered_arrays[image_key] = altered_arrays[image_key].astype(np.float32)
        elif label == "wrong_rank":
            altered_arrays[image_key] = np.zeros(2, dtype=np.uint8)
        elif label == "unknown_field":
            record["photo_array_refs"]["unexpected"] = image_key
        elif label == "metadata_collision":
            record["metadata"]["image_bgr"] = "unexpected duplicate"
        else:
            altered_arrays["checkpoint_photo_999999_image_bgr"] = np.zeros(
                (1, 1), dtype=np.uint8
            )
        try:
            restore_candidate(altered_arrays, altered_state)
        except ValueError as exc:
            assert str(exc) == "PHOTO_ARRAY_REFS_INVALID", label
            cases[label] = "rejected"
        else:
            raise AssertionError(f"{label} must be rejected")
    report = {
        "cases": cases,
        "limitations": "controlled in-memory corruption, not cryptographic integrity",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-photo-malformed-prototype-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
