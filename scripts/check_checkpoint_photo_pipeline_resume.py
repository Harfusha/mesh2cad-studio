"""Exercise production photo checkpoints through pipeline interruption/resume."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
    ReconstructionRequest,
    TargetProfile,
)
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionResponse
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.pipeline import AdaptiveReconstructionPipeline


def main() -> None:
    parser = argparse.ArgumentParser()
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
    seen: list[tuple[bool, bool]] = []

    def create_pipeline(directory: Path) -> AdaptiveReconstructionPipeline:
        pipeline = AdaptiveReconstructionPipeline(checkpoint_dir=directory)

        def decide(
            *,
            evidence_map: EvidenceMap,
            candidates: list[Candidate],
            scale_verified: bool,
            profile: TargetProfile,
            available_backends: set[str],
            excluded_action_kinds: set[str],
        ) -> DecisionResponse:
            completed = max(
                (candidate.metadata.get("phase", 0) for candidate in candidates),
                default=0,
            )
            return DecisionResponse(
                selected_option="STOP" if completed >= 2 else "RUN_BACKEND",
                action_id=f"action-{completed + 1}",
                backend_id="checkpoint-test" if completed < 2 else "",
                target_region_ids=list(evidence_map.regions),
            )

        def execute(
            _backend_id: str, request: ReconstructionRequest
        ) -> BackendResult:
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

        setattr(pipeline.decision_engine, "decide_next_step", decide)
        setattr(pipeline.registry, "available_backend_ids", lambda: {"checkpoint-test"})
        setattr(pipeline.registry, "execute_backend", execute)
        return pipeline

    def interrupt(
        step: int, _action: str, _candidates: list[Candidate], _evidence: EvidenceMap
    ) -> None:
        if step == 1:
            raise RuntimeError("controlled interruption")

    kwargs: dict[str, Any] = {
        "scale_verified": False,
        "max_steps": 3,
        "workflow_id": "photo-resume",
        "reference_photos": photos,
    }
    if options.child:
        if options.directory is None:
            parser.error("--directory is required for child mode")
        if options.child == "crash":

            def stop_process(
                step: int,
                _action: str,
                _candidates: list[Candidate],
                _evidence: EvidenceMap,
            ) -> None:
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
        result = create_pipeline(directory).run(
            points, resume_from_checkpoint=True, **kwargs
        )
        assert result.diagnostics["checkpoint_resumed"] is True
        assert len(seen) >= 2 and all(all(pair) for pair in seen)
        report: dict[str, Any] = {
            "checkpoint_file_bytes": path.stat().st_size,
            "checkpoint_resumed": True,
            "backend_calls": len(seen),
            "image_and_mask_arrays_preserved": True,
            "result_status": result.status,
            "limitations": "synthetic images; deterministic stub decision and backend",
        }
    Path("docs/superpowers/evidence").mkdir(parents=True, exist_ok=True)
    Path(
        "docs/superpowers/evidence/checkpoint-photo-pipeline-resume-production-2026-12-01.json"
    ).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
