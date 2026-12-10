from __future__ import annotations

import copy
from pathlib import Path
from typing import Any
import numpy as np
import pytest

from scan2cad_recovery.adaptive.checkpoint import (
    restore_pipeline_state,
    serialize_pipeline_state,
)
from scan2cad_recovery.adaptive.contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
    Observation,
)
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionResponse
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.pipeline import AdaptiveReconstructionPipeline
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore

pytestmark = pytest.mark.unit


def test_pipeline_reports_oversized_checkpoint_without_replacing_prior_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("adaptive_step_000001", {}, {"previous": True})
    path = tmp_path / "adaptive_step_000001.s2ccp"
    before = path.read_bytes()
    pipeline = AdaptiveReconstructionPipeline()
    monkeypatch.setattr(pipeline.registry, "available_backend_ids", lambda: {"test"})
    monkeypatch.setattr(
        pipeline.decision_engine,
        "decide_next_step",
        lambda **kwargs: DecisionResponse(
            selected_option="RUN_BACKEND",
            action_id="action",
            backend_id="test",
            target_region_ids=list(kwargs["evidence_map"].regions),
        ),
    )

    def execute(_backend_id: str, request: Any) -> BackendResult:
        return BackendResult(
            backend_id="test",
            status="SUCCESS",
            candidates=[
                Candidate(
                    id="candidate",
                    region_ids=[region.id for region in request.target_regions],
                    representation=CandidateRepresentation.POINT_CLOUD,
                    geometry_ref=request.observations[0].samples.copy(),
                    confidence=0.5,
                    metadata={"large": "x" * 1_000_000},
                )
            ],
        )

    monkeypatch.setattr(pipeline.registry, "execute_backend", execute)
    points = np.random.default_rng(42).uniform(-5, 5, (80, 3)).astype(np.float32)
    result = pipeline.run(
        points, scale_verified=False, max_steps=1, checkpoint_store=store
    )
    assert result.diagnostics["checkpoint_error"] == "ValueError"
    assert path.read_bytes() == before
    previous_checkpoint = store.load("adaptive_step_000001")
    assert previous_checkpoint is not None
    assert previous_checkpoint[1] == {"previous": True}


@pytest.mark.parametrize("dtype", [np.uint8, np.uint16, np.float32, np.bool_])
def test_numeric_photo_arrays_preserve_dtype_and_contents(dtype: Any, tmp_path: Path) -> None:
    image = np.array([[0, 1], [1, 0]], dtype=dtype)
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="photo",
            asset_hash="hash",
            source_kind="REFERENCE_PHOTO",
            metadata={"image_bgr": image, "foreground_mask": image},
        )
    )
    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("adaptive_step_000001", arrays, state)
    loaded = store.load("adaptive_step_000001")
    assert loaded is not None
    restored, _, _ = restore_pipeline_state(*loaded)
    for key in ("image_bgr", "foreground_mask"):
        value = restored.observations["photo"].metadata[key]
        assert isinstance(value, np.ndarray)
        assert value.dtype == image.dtype
        np.testing.assert_array_equal(value, image)


def test_photo_arrays_survive_checkpoint_file(tmp_path: Path) -> None:
    image = np.random.default_rng(42).integers(0, 256, (480, 640, 3), dtype=np.uint8)
    mask = np.zeros((480, 640), dtype=np.uint8)
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="photo",
            asset_hash="hash",
            source_kind="REFERENCE_PHOTO",
            metadata={"image_bgr": image, "foreground_mask": mask},
        )
    )
    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    store = ReconstructionCheckpointStore(
        tmp_path, source_sha256="a" * 64, parameters={}
    )
    store.save("adaptive_step_000001", arrays, state)
    loaded = store.load("adaptive_step_000001")
    assert loaded is not None
    restored, _, _ = restore_pipeline_state(*loaded)
    for key, expected in (("image_bgr", image), ("foreground_mask", mask)):
        actual = restored.observations["photo"].metadata[key]
        assert isinstance(actual, np.ndarray)
        np.testing.assert_array_equal(actual, expected)


def test_photo_references_reject_removed_or_swapped_arrays() -> None:
    evidence = EvidenceMap()
    for index in range(2):
        evidence.add_observation(
            Observation(
                id=str(index),
                asset_hash=str(index),
                source_kind="REFERENCE_PHOTO",
                metadata={"image_bgr": np.full((2, 2, 3), index, dtype=np.uint8)},
            )
        )
    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    removed = copy.deepcopy(state)
    del removed["observations"][0]["photo_array_refs"]["image_bgr"]
    with pytest.raises(ValueError, match="PHOTO_ARRAY_REFS_INVALID"):
        restore_pipeline_state(arrays, removed)
    swapped = copy.deepcopy(state)
    refs = [row["photo_array_refs"] for row in swapped["observations"]]
    refs[0]["image_bgr"], refs[1]["image_bgr"] = (
        refs[1]["image_bgr"],
        refs[0]["image_bgr"],
    )
    with pytest.raises(ValueError, match="PHOTO_ARRAY_REFS_INVALID"):
        restore_pipeline_state(arrays, swapped)


@pytest.mark.parametrize(
    "corruption",
    ["missing", "rank", "dtype", "extra", "duplicate_metadata", "unknown_field"],
)
def test_invalid_photo_payload_rejected(corruption: str) -> None:
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="photo",
            asset_hash="hash",
            source_kind="REFERENCE_PHOTO",
            metadata={"image_bgr": np.zeros((2, 2, 3), dtype=np.uint8)},
        )
    )
    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    record = state["observations"][0]
    key = record["photo_array_refs"]["image_bgr"]
    if corruption == "missing":
        del arrays[key]
    elif corruption == "rank":
        arrays[key] = np.zeros(3, dtype=np.uint8)
    elif corruption == "dtype":
        arrays[key] = np.zeros((2, 2), dtype=object)
    elif corruption == "extra":
        arrays["checkpoint_photo_999999_image_bgr"] = np.zeros((1, 1), dtype=np.uint8)
    elif corruption == "duplicate_metadata":
        record["metadata"]["image_bgr"] = "duplicate"
    else:
        record["photo_array_refs"]["unknown"] = key
    with pytest.raises(ValueError, match="PHOTO_ARRAY_REFS_INVALID"):
        restore_pipeline_state(arrays, state)


def test_version_two_remains_readable() -> None:
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="photo",
            asset_hash="hash",
            source_kind="REFERENCE_PHOTO",
            metadata={"image_bgr": [[[1, 2, 3]]]},
        )
    )
    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker()
    )
    state["schema_version"] = 2
    del state["observations"][0]["photo_array_refs"]
    restored, _, _ = restore_pipeline_state(arrays, state)
    assert restored.observations["photo"].metadata["image_bgr"] == [[[1, 2, 3]]]
