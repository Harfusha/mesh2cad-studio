"""Prototype collision-free v3 photo-array metadata with v2 restore support."""

from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import Candidate, Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore

SerializeCandidate = Callable[..., tuple[dict[str, np.ndarray], dict[str, Any]]]


def build_candidate() -> SerializeCandidate:
    return cast(SerializeCandidate, checkpoint.serialize_pipeline_state)


def restore_candidate(
    arrays: dict[str, np.ndarray], state: dict[str, Any]
) -> tuple[EvidenceMap, list[Candidate], dict[str, Any]]:
    return checkpoint.restore_pipeline_state(arrays, state)


def main() -> None:
    rng = np.random.default_rng(42)
    image = rng.integers(0, 256, (64, 80, 3), dtype=np.uint8)
    mask = rng.integers(0, 2, (64, 80), dtype=np.uint8)
    collision = {"$photo_ndarray": "ordinary user data"}
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="array",
            asset_hash="a",
            source_kind="REFERENCE_PHOTO",
            metadata={"image_bgr": image, "foreground_mask": mask, "other": collision},
        )
    )
    evidence.add_observation(
        Observation(
            id="dict",
            asset_hash="b",
            source_kind="REFERENCE_PHOTO",
            metadata={"image_bgr": collision.copy()},
        )
    )
    ranker = ActionRanker()
    candidate = build_candidate()
    arrays, state = candidate(evidence, [], step=1, action_trace=[], ranker=ranker)
    legacy_arrays = dict(arrays)
    legacy_state = copy.deepcopy(state)
    for record in legacy_state["observations"]:
        refs = record.pop("photo_array_refs")
        for name, key in refs.items():
            record["metadata"][name] = legacy_arrays.pop(key).tolist()
    legacy_state["schema_version"] = 2
    restored_v2, _, _ = restore_candidate(legacy_arrays, legacy_state)
    assert isinstance(restored_v2.observations["array"].metadata["image_bgr"], list)
    assert restored_v2.observations["dict"].metadata["image_bgr"] == collision
    with tempfile.TemporaryDirectory(prefix="scan2cad-photo-schema3-") as temp_dir:
        store = ReconstructionCheckpointStore(
            Path(temp_dir), source_sha256="a" * 64, parameters={}
        )
        store.save("adaptive_step_000001", arrays, state)
        saved = store.load("adaptive_step_000001")
        if saved is None:
            raise RuntimeError("Saved checkpoint missing")
        saved_arrays, raw_saved_state = saved
        saved_state = cast(dict[str, Any], raw_saved_state)
        restored, _, _ = restore_candidate(saved_arrays, saved_state)
        assert (
            restored.observations["array"].metadata["image_bgr"].tobytes()
            == image.tobytes()
        )
        assert (
            restored.observations["array"].metadata["foreground_mask"].tobytes()
            == mask.tobytes()
        )
        assert restored.observations["array"].metadata["other"] == collision
        assert restored.observations["dict"].metadata["image_bgr"] == collision
        bad = copy.deepcopy(saved_state)
        bad["observations"][0]["photo_array_refs"]["image_bgr"] = (
            "checkpoint_photo_missing"
        )
        try:
            restore_candidate(saved_arrays, bad)
        except ValueError as exc:
            assert str(exc) == "PHOTO_ARRAY_REFS_INVALID"
        else:
            raise AssertionError("missing array reference must fail")
    report = {
        "v2": "readable with original list behavior and user dictionary intact",
        "v3": "production photo arrays byte-identical through real file store; user dictionary intact",
        "missing_ref": "rejected",
        "limitations": "synthetic checkpoint data; complete adaptive workflow not covered",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-photo-schema3-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
