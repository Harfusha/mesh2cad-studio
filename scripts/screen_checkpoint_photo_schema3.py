"""Prototype collision-free v3 photo-array metadata with v2 restore support."""

from __future__ import annotations

import copy
import inspect
import json
import tempfile
import textwrap
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore

_ORIGINAL_RESTORE = checkpoint.restore_pipeline_state


def build_candidate():
    original = checkpoint.serialize_pipeline_state
    source = textwrap.dedent(inspect.getsource(original))
    old_value = "field.name: _json_value(getattr(obs, field.name), arrays)"
    old_record = "        record: dict[str, Any] = {}"
    old_kind = '        record["evidence_kind"] = obs.evidence_kind.value'
    assert (
        source.count(old_value)
        == source.count(old_record)
        == source.count(old_kind)
        == 1
    )
    assert source.count('"schema_version": 2') == 1
    namespace = dict(original.__globals__)

    def value_for_photo(obs, field, arrays, refs, index):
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
                    key = f"checkpoint_photo_{index:06d}_{name}"
                    arrays[key] = array.copy()
                    refs[name] = key
                    del value[name]
        return checkpoint._json_value(value, arrays)

    namespace["value_for_photo"] = value_for_photo
    source = source.replace(old_record, old_record + "\n        photo_refs = {}")
    source = source.replace(
        old_value, "field.name: value_for_photo(obs, field, arrays, photo_refs, index)"
    )
    source = source.replace(
        old_kind, '        record["photo_array_refs"] = photo_refs\n' + old_kind
    )
    source = source.replace('"schema_version": 2', '"schema_version": 3')
    exec(source, namespace)
    return namespace["serialize_pipeline_state"]


def restore_candidate(arrays, state):
    version = state.get("schema_version")
    if version == 2:
        return _ORIGINAL_RESTORE(arrays, state)
    if version != 3:
        raise ValueError("ADAPTIVE_CHECKPOINT_VERSION_UNSUPPORTED")
    compatible = dict(state)
    compatible["schema_version"] = 2
    records = []
    refs_by_id = {}
    used_refs = set()
    for index, record in enumerate(state["observations"]):
        record = dict(record)
        refs = record.pop("photo_array_refs")
        if not isinstance(refs, dict) or set(refs) - {"image_bgr", "foreground_mask"}:
            raise ValueError("PHOTO_ARRAY_REFS_INVALID")
        for field, key in refs.items():
            if (
                not isinstance(key, str)
                or key != f"checkpoint_photo_{index:06d}_{field}"
                or key not in arrays
            ):
                raise ValueError("PHOTO_ARRAY_REFS_INVALID")
            value = arrays[key]
            if (
                value.dtype != np.uint8
                or value.ndim not in (2, 3)
                or field in record["metadata"]
            ):
                raise ValueError("PHOTO_ARRAY_REFS_INVALID")
            if key in used_refs:
                raise ValueError("PHOTO_ARRAY_REFS_INVALID")
            used_refs.add(key)
        refs_by_id[record["id"]] = refs
        records.append(record)
    if used_refs != {key for key in arrays if key.startswith("checkpoint_photo_")}:
        raise ValueError("PHOTO_ARRAY_REFS_INVALID")
    compatible["observations"] = records
    restored, candidates, restored_state = _ORIGINAL_RESTORE(arrays, compatible)
    for obs_id, refs in refs_by_id.items():
        for name, key in refs.items():
            restored.observations[obs_id].metadata[name] = arrays[key].copy()
    restored_state["schema_version"] = 3
    return restored, candidates, restored_state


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
    legacy_arrays, legacy_state = checkpoint.serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ranker
    )
    restored_v2, _, _ = restore_candidate(legacy_arrays, legacy_state)
    assert isinstance(restored_v2.observations["array"].metadata["image_bgr"], list)
    assert restored_v2.observations["dict"].metadata["image_bgr"] == collision
    with tempfile.TemporaryDirectory(prefix="scan2cad-photo-schema3-") as temp_dir:
        store = ReconstructionCheckpointStore(
            Path(temp_dir), source_sha256="a" * 64, parameters={}
        )
        store.save("adaptive_step_000001", arrays, state)
        saved_arrays, saved_state = store.load("adaptive_step_000001")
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
        try:
            checkpoint.restore_pipeline_state(saved_arrays, saved_state)
        except ValueError as exc:
            assert str(exc) == "ADAPTIVE_CHECKPOINT_VERSION_UNSUPPORTED"
        else:
            raise AssertionError("legacy reader must reject version 3")
    report = {
        "v2": "readable with original list behavior and user dictionary intact",
        "v3": "photo arrays byte-identical through real file store; user dictionary intact",
        "missing_ref": "rejected",
        "old_reader_v3": "rejected explicitly",
        "limitations": "prototype only; broader malformed input and complete pipeline not covered",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-photo-schema3-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
