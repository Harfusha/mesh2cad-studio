"""Probe whether a prototype validates photo-array reference ownership."""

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
    for i, pixel in enumerate((25, 225)):
        evidence.add_observation(
            Observation(
                id=f"photo-{i}",
                asset_hash=f"hash-{i}",
                source_kind="REFERENCE_PHOTO",
                metadata={"image_bgr": np.full((8, 8, 3), pixel, dtype=np.uint8)},
            )
        )
    arrays, state = build_candidate()(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    altered = copy.deepcopy(state)
    refs = [row["photo_array_refs"] for row in altered["observations"]]
    refs[0]["image_bgr"], refs[1]["image_bgr"] = (
        refs[1]["image_bgr"],
        refs[0]["image_bgr"],
    )
    try:
        restore_candidate(arrays, altered)
    except ValueError as exc:
        assert str(exc) == "PHOTO_ARRAY_REFS_INVALID"
    else:
        raise AssertionError("swapped references must be rejected")
    result = {
        "input_pixels": [25, 225],
        "result": "prototype rejected swapped photo references",
        "limitations": "deliberately modified in-memory prototype state; not an observed production checkpoint or cryptographic authentication",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-photo-reference-swap-rejected-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
