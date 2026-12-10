from __future__ import annotations

import multiprocessing
import json
import os
from multiprocessing.queues import Queue
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
import trimesh
import cadquery as cq
from numpy.typing import NDArray

from scan2cad_recovery.adaptive.checkpoint import (
    restore_pipeline_state,
    serialize_pipeline_state,
)
from scan2cad_recovery.adaptive.contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    TargetProfile,
    sha256_of_array,
)
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionResponse
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.pipeline import AdaptiveReconstructionPipeline

pytestmark = pytest.mark.unit


def _run_checkpoint_process(
    directory: Path,
    points: NDArray[np.float32],
    mode: Literal["baseline", "crash", "resume"],
    result_queue: Queue[dict[str, object]],
) -> None:
    pipeline = AdaptiveReconstructionPipeline(
        checkpoint_dir=directory if mode != "baseline" else None
    )
    backend_calls = 0

    def decide(
        evidence_map: EvidenceMap,
        candidates: list[Candidate],
        scale_verified: bool = True,
        profile: TargetProfile = TargetProfile.BALANCED,
        available_backends: set[str] | None = None,
        excluded_action_kinds: set[str] | None = None,
    ) -> DecisionResponse:
        completed = max(
            (candidate.metadata.get("phase", 0) for candidate in candidates),
            default=0,
        )
        action = "STOP" if completed >= 2 else "RUN_BACKEND"
        return DecisionResponse(
            selected_option=action,
            action_id=f"action-{completed + 1}",
            backend_id="checkpoint-test" if action == "RUN_BACKEND" else "",
            target_region_ids=list(evidence_map.regions),
        )

    def execute(_backend_id: str, request: ReconstructionRequest) -> BackendResult:
        nonlocal backend_calls
        backend_calls += 1
        candidate = Candidate(
            id=f"candidate-{backend_calls}",
            region_ids=[region.id for region in request.target_regions],
            representation=CandidateRepresentation.POINT_CLOUD,
            geometry_ref=request.observations[0].samples.copy(),
            confidence=0.5,
            metadata={"phase": backend_calls},
        )
        return BackendResult(
            backend_id="checkpoint-test", status="SUCCESS", candidates=[candidate]
        )

    setattr(pipeline.decision_engine, "decide_next_step", decide)
    setattr(pipeline.registry, "available_backend_ids", lambda: {"checkpoint-test"})
    setattr(pipeline.registry, "execute_backend", execute)

    def stop_process(
        step: int,
        _action: object,
        _candidates: list[Candidate],
        _evidence: EvidenceMap,
    ) -> None:
        if mode == "crash" and step == 2:
            os._exit(71)

    result = pipeline.run(
        points,
        scale_verified=False,
        max_steps=3,
        workflow_id="workflow-resume-test",
        resume_from_checkpoint=(mode == "resume"),
        on_step_checkpoint=stop_process if mode == "crash" else None,
    )
    result_queue.put(
        {
            "backend_calls": backend_calls,
            "candidate_ids": [candidate.id for candidate in result.candidates],
            "candidate_hashes": [
                candidate.geometry_hash for candidate in result.candidates
            ],
            "candidate_statuses": [
                candidate.validation_status for candidate in result.candidates
            ],
            "action_trace": result.action_trace,
            "quality_metrics": result.quality_metrics,
            "checkpoint_resumed": result.diagnostics["checkpoint_resumed"],
        }
    )


def test_pipeline_checkpoint_restores_observations_candidates_and_decisions() -> None:
    points = np.asarray([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="raw",
            asset_hash="a" * 64,
            source_kind="FERRET_SCAN",
            samples=points,
            evidence_kind=EvidenceKind.RAW_MEASURED,
            metadata={"registration_transform": np.eye(4).tolist()},
        )
    )
    evidence.partition_regions()
    candidate = Candidate(
        id="mesh",
        region_ids=list(evidence.regions),
        representation=CandidateRepresentation.ORGANIC_MESH,
        geometry_ref=trimesh.creation.icosphere(subdivisions=1),
        metrics={"score": 2.0},
        metadata={"family": "mesh"},
    )
    solid = Candidate(
        id="solid",
        region_ids=list(evidence.regions),
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_ref=cq.Workplane("XY").box(2, 3, 4).val(),
        is_solid=True,
    )
    evidence.register_candidate(candidate)
    evidence.register_candidate(solid)
    ranker = ActionRanker()
    ranker.executed_action_hashes.add("completed-action")
    ranker.action_failure_counts["failed-action"] = 1
    ranker.consecutive_stagnant_iterations = 2
    ranker.last_loss = 4.5

    arrays, state = serialize_pipeline_state(
        evidence,
        [candidate, solid],
        step=2,
        action_trace=["STEP_1", "STEP_2"],
        ranker=ranker,
    )
    restored, candidates, restored_state = restore_pipeline_state(arrays, state)

    assert (
        restored.observations["raw"].metadata["registration_transform"]
        == np.eye(4).tolist()
    )
    assert restored.revision == evidence.revision
    assert len(restored.voxels) == len(evidence.voxels)
    np.testing.assert_array_equal(
        candidates[0].geometry_ref.vertices, candidate.geometry_ref.vertices
    )
    np.testing.assert_array_equal(
        candidates[0].geometry_ref.faces, candidate.geometry_ref.faces
    )
    assert len(candidates[1].geometry_ref.Solids()) == 1
    assert candidates[1].geometry_ref.Volume() == pytest.approx(
        solid.geometry_ref.Volume()
    )
    assert restored_state["step"] == 2
    assert restored_state["action_trace"] == ["STEP_1", "STEP_2"]
    assert restored_state["ranker"]["executed_action_hashes"] == ["completed-action"]
    assert restored_state["ranker"]["action_failure_counts"] == {"failed-action": 1}


def test_evidence_map_and_checkpoint_preserve_float64_scan_precision() -> None:
    points = np.array(
        [[10_000.0, 0.0, 0.0], [10_000.0002, 0.2, 0.0]], dtype=np.float64
    )
    evidence = EvidenceMap(voxel_size_mm=10.0)
    observation = Observation(
        id="precision", asset_hash="d" * 64, source_kind="FERRET_SCAN",
        samples=points, evidence_kind=EvidenceKind.RAW_MEASURED,
        normals=np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], dtype=np.float64),
    )
    evidence.add_observation(observation, carve_free_space=False)

    np.testing.assert_array_equal(observation.samples, points)
    assert observation.samples.dtype == np.float64
    assert observation.normals is not None
    surface = evidence.get_surface_cloud()
    assert surface.dtype == np.float64
    assert surface[0, 0] == pytest.approx(10_000.0001, abs=1e-10)

    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker(),
    )
    restored, _, _ = restore_pipeline_state(arrays, state)
    restored_observation = restored.observations["precision"]
    assert restored_observation.samples.dtype == np.float64
    assert restored_observation.normals is not None
    assert restored_observation.normals.dtype == np.float64
    assert restored.get_surface_cloud().dtype == np.float64
    np.testing.assert_array_equal(restored.get_surface_cloud(), surface)


def test_reference_photo_checkpoint_bytes_live_in_binary_arrays() -> None:
    image_bytes = np.random.default_rng(4).bytes(2_000_000)
    evidence = EvidenceMap()
    evidence.add_observation(
        Observation(
            id="photo", asset_hash="b" * 64, source_kind="REFERENCE_PHOTO",
            samples=np.zeros((1, 3), dtype=np.float32),
            evidence_kind=EvidenceKind.RAW_MEASURED,
            metadata={"image_bytes": image_bytes},
        )
    )
    evidence.partition_regions()

    arrays, state = serialize_pipeline_state(
        evidence, [], step=1, action_trace=[], ranker=ActionRanker(),
    )

    assert len(json.dumps(state).encode("utf-8")) < 1_000_000
    restored, _, _ = restore_pipeline_state(arrays, state)
    assert restored.observations["photo"].metadata["image_bytes"] == image_bytes


def test_checkpoint_preserves_region_ids_and_candidate_links() -> None:
    evidence = EvidenceMap()
    points = np.random.default_rng(7).normal(size=(80, 3)).astype(np.float32)
    evidence.add_observation(
        Observation(
            id="raw", asset_hash="c" * 64, source_kind="FERRET_SCAN",
            samples=points, evidence_kind=EvidenceKind.RAW_MEASURED,
        )
    )
    region = next(iter(evidence.regions.values()))
    original_id = region.id
    region.id = "region-stable-001"
    evidence.regions = {region.id: region}
    evidence.dirty_regions = {region.id}
    for voxel in evidence.voxels.values():
        if voxel.region_id == original_id:
            voxel.region_id = region.id
    evidence.obs_to_regions = {"raw": {region.id}}
    candidate = Candidate(
        id="mesh", region_ids=[region.id],
        representation=CandidateRepresentation.ORGANIC_MESH,
        geometry_ref=trimesh.creation.icosphere(subdivisions=1),
    )
    evidence.register_candidate(candidate)

    arrays, state = serialize_pipeline_state(
        evidence, [candidate], step=1, action_trace=[], ranker=ActionRanker(),
    )
    restored, candidates, _ = restore_pipeline_state(arrays, state)

    assert set(restored.regions) == {"region-stable-001"}
    assert restored.dirty_regions == {"region-stable-001"}
    assert restored.obs_to_regions == {"raw": {"region-stable-001"}}
    assert candidates[0].region_ids == ["region-stable-001"]


def test_new_process_continues_after_two_completed_backend_steps(tmp_path: Path) -> None:
    points = np.random.default_rng(3).normal(size=(80, 3)).astype(np.float32)
    checkpoint_dir = tmp_path / "adaptive"
    context = multiprocessing.get_context("spawn")
    baseline_queue = context.Queue()
    baseline_process = context.Process(
        target=_run_checkpoint_process,
        args=(checkpoint_dir / "baseline", points, "baseline", baseline_queue),
    )
    baseline_process.start()
    baseline_process.join(60)
    assert baseline_process.exitcode == 0
    baseline = baseline_queue.get(timeout=5)

    crashed_queue = context.Queue()
    crashed_process = context.Process(
        target=_run_checkpoint_process,
        args=(checkpoint_dir, points, "crash", crashed_queue),
    )
    crashed_process.start()
    crashed_process.join(60)
    assert crashed_process.exitcode == 71
    assert list((checkpoint_dir / "workflow-resume-test").glob("adaptive_step_*.s2ccp"))

    resumed_queue = context.Queue()
    resumed_process = context.Process(
        target=_run_checkpoint_process,
        args=(checkpoint_dir, points, "resume", resumed_queue),
    )
    resumed_process.start()
    resumed_process.join(60)
    assert resumed_process.exitcode == 0
    resumed = resumed_queue.get(timeout=5)
    assert resumed["backend_calls"] == 0
    assert resumed["checkpoint_resumed"] is True
    for key in (
        "candidate_ids",
        "candidate_hashes",
        "candidate_statuses",
        "action_trace",
        "quality_metrics",
    ):
        assert resumed[key] == baseline[key]
