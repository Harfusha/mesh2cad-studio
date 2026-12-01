"""Exercise the v3 prototype through actual pipeline checkpoint interruption/resume."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

import cv2
import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
)
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionResponse
from scan2cad_recovery.adaptive.pipeline import AdaptiveReconstructionPipeline
from scripts.screen_checkpoint_photo_schema3 import build_candidate, restore_candidate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--child", choices=("crash", "resume"))
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--expect-installed-root", type=Path)
    options = parser.parse_args()
    if options.expect_installed_root is not None:
        assert (
            Path(checkpoint.__file__)
            .resolve()
            .is_relative_to(options.expect_installed_root.resolve())
        )
    rng = np.random.default_rng(42)
    points = rng.uniform(-5, 5, (80, 3)).astype(np.float32)
    image = rng.integers(0, 256, (480, 640, 3), dtype=np.uint8)
    ok, raw = cv2.imencode(".png", image)
    assert ok
    mask = rng.integers(0, 2, image.shape[:2], dtype=np.uint8)
    photos = [
        {"image_bgr": image, "image_bytes": raw.tobytes(), "foreground_mask": mask}
    ]
    serializer = checkpoint.serialize_pipeline_state
    restorer = checkpoint.restore_pipeline_state
    seen = []

    def create_pipeline(directory):
        pipeline = AdaptiveReconstructionPipeline(checkpoint_dir=directory)

        def decide(**kwargs):
            completed = max(
                (
                    candidate.metadata.get("phase", 0)
                    for candidate in kwargs["candidates"]
                ),
                default=0,
            )
            return DecisionResponse(
                selected_option="STOP" if completed >= 2 else "RUN_BACKEND",
                action_id=f"action-{completed + 1}",
                backend_id="checkpoint-test" if completed < 2 else "",
                target_region_ids=list(kwargs["evidence_map"].regions),
            )

        def execute(_backend_id, request):
            photo = next(
                obs
                for obs in request.observations
                if obs.source_kind == "REFERENCE_PHOTO"
            )
            seen.append(
                (
                    isinstance(photo.metadata["image_bgr"], np.ndarray),
                    isinstance(photo.metadata["foreground_mask"], np.ndarray),
                )
            )
            assert photo.metadata["image_bgr"].tobytes() == image.tobytes()
            assert photo.metadata["foreground_mask"].tobytes() == mask.tobytes()
            candidate = Candidate(
                id=f"candidate-{len(seen) + (1 if options.child == 'resume' else 0)}",
                region_ids=[region.id for region in request.target_regions],
                representation=CandidateRepresentation.POINT_CLOUD,
                geometry_ref=request.observations[0].samples.copy(),
                confidence=0.5,
                metadata={"phase": len(seen) + (1 if options.child == "resume" else 0)},
            )
            return BackendResult(
                backend_id="checkpoint-test", status="SUCCESS", candidates=[candidate]
            )

        pipeline.decision_engine.decide_next_step = decide
        pipeline.registry.available_backend_ids = lambda: {"checkpoint-test"}
        pipeline.registry.execute_backend = execute
        return pipeline

    def interrupt(step, _action, _candidates, _evidence):
        if step == 1:
            raise RuntimeError("controlled interruption")

    try:
        if not options.baseline and not options.production:
            checkpoint.serialize_pipeline_state = build_candidate()
            checkpoint.restore_pipeline_state = restore_candidate
        if options.child:
            if options.directory is None:
                parser.error("--directory is required for child mode")
            kwargs = {
                "scale_verified": False,
                "max_steps": 3,
                "workflow_id": "photo-resume",
                "reference_photos": photos,
            }
            if options.child == "crash":

                def stop_process(step, _action, _candidates, _evidence):
                    if step == 1:
                        os._exit(71)

                create_pipeline(options.directory).run(
                    points, on_step_checkpoint=stop_process, **kwargs
                )
                raise AssertionError("child did not exit after checkpoint")
            result = create_pipeline(options.directory).run(
                points, resume_from_checkpoint=True, **kwargs
            )
            assert result.diagnostics["checkpoint_resumed"] is True
            assert seen and all(all(pair) for pair in seen)
            print(
                json.dumps(
                    {
                        "checkpoint_resumed": True,
                        "image_and_mask_arrays_preserved": True,
                        "backend_calls": len(seen),
                        "result_status": result.status,
                    }
                )
            )
            return
        with tempfile.TemporaryDirectory(prefix="scan2cad-pipeline-photo-") as temp_dir:
            directory = Path(temp_dir)
            kwargs = {
                "scale_verified": False,
                "max_steps": 3,
                "workflow_id": "photo-resume",
                "reference_photos": photos,
            }
            try:
                create_pipeline(directory).run(
                    points, on_step_checkpoint=interrupt, **kwargs
                )
            except RuntimeError as exc:
                assert str(exc) == "controlled interruption"
            else:
                raise AssertionError("pipeline did not interrupt")
            path = directory / "photo-resume" / "adaptive_step_000001.s2ccp"
            assert path.is_file()
            if options.baseline:
                try:
                    create_pipeline(directory).run(
                        points, resume_from_checkpoint=True, **kwargs
                    )
                except ValueError as exc:
                    assert str(exc) == "CHECKPOINT_INVALID"
                else:
                    raise AssertionError("baseline checkpoint should fail to load")
                report = {
                    "checkpoint_file_bytes": path.stat().st_size,
                    "checkpoint_resumed": False,
                    "resume_error": "CHECKPOINT_INVALID",
                    "backend_calls": len(seen),
                    "limitations": "synthetic images; deterministic stub decision and backend",
                }
            else:
                result = create_pipeline(directory).run(
                    points, resume_from_checkpoint=True, **kwargs
                )
                assert result.diagnostics["checkpoint_resumed"] is True
                assert len(seen) >= 2 and all(all(pair) for pair in seen)
                report = {
                    "checkpoint_file_bytes": path.stat().st_size,
                    "checkpoint_resumed": True,
                    "backend_calls": len(seen),
                    "image_and_mask_arrays_preserved": True,
                    "result_status": result.status,
                    "limitations": "synthetic images; deterministic stub decision and backend; prototype monkeypatch",
                }
    finally:
        checkpoint.serialize_pipeline_state = serializer
        checkpoint.restore_pipeline_state = restorer
    output = (
        "checkpoint-photo-pipeline-resume-baseline-2026-12-01.json"
        if options.baseline
        else "checkpoint-photo-pipeline-resume-prototype-2026-12-01.json"
    )
    Path("docs/superpowers/evidence", output).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
