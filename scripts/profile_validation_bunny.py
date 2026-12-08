"""Profile a complete validation of a nonmanifold Bunny-derived mesh."""

from __future__ import annotations

import cProfile
import hashlib
import json
import pstats
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery.adaptive import validation
from scan2cad_recovery.adaptive.contracts import (
    Candidate,
    CandidateRepresentation,
    Observation,
    compute_geometry_hash,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    fixture = root / "fixtures/real_scans/bunny.ply"
    source = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    faces = np.vstack([source.faces, source.faces[0]])
    obs = Observation(
        id="bunny",
        asset_hash=hashlib.sha256(fixture.read_bytes()).hexdigest(),
        source_kind="FIXTURE",
        samples=np.asarray(source.vertices)[::70],
    )
    evidence = EvidenceMap(voxel_size_mm=0.01)
    evidence.add_observation(obs, carve_free_space=False)
    mesh_for_hash = trimesh.Trimesh(
        vertices=source.vertices, faces=faces, process=False
    )
    digest = compute_geometry_hash(mesh_for_hash)
    outputs = []
    profile = cProfile.Profile()
    for iteration in range(2):
        candidate = Candidate(
            id="candidate",
            representation=CandidateRepresentation.ORGANIC_MESH,
            artifact_hash=digest,
            geometry_hash=digest,
            geometry_ref=trimesh.Trimesh(
                vertices=source.vertices, faces=faces, process=False
            ),
        )
        start = time.perf_counter()
        if iteration:
            receipt = profile.runcall(
                validation.validate_candidate, candidate, evidence
            )
        else:
            receipt = validation.validate_candidate(candidate, evidence)
        elapsed = (time.perf_counter() - start) * 1000
        content = asdict(receipt)
        content.pop("receipt_id")
        outputs.append((elapsed, content))
    assert outputs[0][1] == outputs[1][1]
    assert not outputs[1][1]["export_eligible"]
    stats = pstats.Stats(profile)
    profile_entries = cast(
        dict[tuple[str, int, str], tuple[int, int, float, float, Any]],
        getattr(stats, "stats"),
    )
    top = sorted(
        profile_entries.items(), key=lambda item: item[1][3], reverse=True
    )[:25]
    report = {
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "faces": len(faces),
        "observation_points": len(obs.samples),
        "unprofiled_ms": outputs[0][0],
        "profiled_ms": outputs[1][0],
        "semantic_receipt_parity": True,
        "functions": [
            {
                "file": str(Path(key[0]).name),
                "line": key[1],
                "function": key[2],
                "calls": value[1],
                "self_seconds": value[2],
                "cumulative_seconds": value[3],
            }
            for key, value in top
        ],
        "limits": "Single warm profile on one host; fixture-derived points are not independent; cProfile overhead affects timings; no GPU or app UI.",
    }
    (
        root / "docs/superpowers/evidence/validation-bunny-profile-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
