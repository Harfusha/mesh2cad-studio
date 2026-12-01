"""Screen narrow checkpoint storage for photo images and foreground masks."""

from __future__ import annotations

import inspect
import json
import statistics
import textwrap
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def build_candidate():
    original = checkpoint.serialize_pipeline_state
    source = textwrap.dedent(inspect.getsource(original))
    old = "field.name: _json_value(getattr(obs, field.name), arrays)"
    assert source.count(old) == 1
    namespace = dict(original.__globals__)

    def value_for_photo(obs, field, arrays):
        value = getattr(obs, field.name)
        if field.name == "metadata" and isinstance(value, dict):
            value = dict(value)
            for name in ("image_bgr", "foreground_mask"):
                array = value.get(name)
                if (
                    isinstance(array, np.ndarray)
                    and array.dtype == np.uint8
                    and array.ndim in (2, 3)
                ):
                    key = f"checkpoint_photo_{len(arrays):06d}"
                    arrays[key] = array.copy()
                    value[name] = {"$photo_ndarray": key}
        return checkpoint._json_value(value, arrays)

    namespace["value_for_photo"] = value_for_photo
    exec(
        source.replace(old, "field.name: value_for_photo(obs, field, arrays)"),
        namespace,
    )
    return namespace["serialize_pipeline_state"]


def restore_candidate(arrays, state):
    restored, candidates, restored_state = checkpoint.restore_pipeline_state(
        arrays, state
    )
    for obs in restored.observations.values():
        for name in ("image_bgr", "foreground_mask"):
            value = obs.metadata.get(name)
            if isinstance(value, dict) and set(value) == {"$photo_ndarray"}:
                obs.metadata[name] = arrays[value["$photo_ndarray"]].copy()
    return restored, candidates, restored_state


def main() -> None:
    rng = np.random.default_rng(42)
    evidence = EvidenceMap()
    for i in range(2):
        evidence.add_observation(
            Observation(
                id=f"photo-{i}",
                asset_hash=f"hash-{i}",
                source_kind="REFERENCE_PHOTO",
                metadata={
                    "image_bgr": rng.integers(0, 256, (480, 640, 3), dtype=np.uint8),
                    "foreground_mask": rng.integers(0, 2, (480, 640), dtype=np.uint8)
                    * 255,
                    "custom": {"unchanged": [1, 2, 3]},
                },
            )
        )
    candidate = build_candidate()
    samples = {"original": [], "candidate": []}
    restores = {"original": [], "candidate": []}
    ranker = ActionRanker()
    for i in range(3):
        order = (
            ("original", checkpoint.serialize_pipeline_state),
            ("candidate", candidate),
        )
        for label, func in order if i % 2 == 0 else reversed(order):
            start = time.perf_counter()
            arrays, state = func(evidence, [], step=1, action_trace=[], ranker=ranker)
            samples[label].append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            restored, _, _ = (
                checkpoint.restore_pipeline_state
                if label == "original"
                else restore_candidate
            )(arrays, state)
            restores[label].append((time.perf_counter() - start) * 1000)
            for obs_id, before in evidence.observations.items():
                after = restored.observations[obs_id]
                assert after.metadata["custom"] == before.metadata["custom"]
                for key in ("image_bgr", "foreground_mask"):
                    if label == "candidate":
                        assert isinstance(after.metadata[key], np.ndarray)
                        assert after.metadata[key].dtype == before.metadata[key].dtype
                        assert (
                            after.metadata[key].tobytes()
                            == before.metadata[key].tobytes()
                        )
                    else:
                        assert isinstance(after.metadata[key], list)
    report = {
        "input": "two synthetic 480x640 BGR images and uint8 masks",
        "serialization_ms": samples,
        "restoration_ms": restores,
        "median_serialization_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
        "median_restoration_ms": {
            key: statistics.median(values) for key, values in restores.items()
        },
        "candidate": "image and mask restored as byte-identical uint8 arrays",
        "limitations": "prototype adds a new metadata marker, has not been tested with on-disk checkpoint compatibility or marker collisions",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-photo-array-prototype-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
