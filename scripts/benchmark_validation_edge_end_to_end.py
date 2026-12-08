"""Compare complete candidate validation with native and NumPy edge counting."""

from __future__ import annotations

import hashlib
import argparse
import ctypes
import json
import statistics
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive import validation
from scan2cad_recovery.adaptive.contracts import (
    Candidate,
    CandidateRepresentation,
    Observation,
    compute_geometry_hash,
)
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--subdivided", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-edge-incidence-20261201/release/scan2cad_geometry_core.dll"
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    lib = rust_geometry._get_rust_lib()
    assert lib is not None and hasattr(lib, "s2c_rust_mesh_edge_counts")
    kernel = lib.s2c_rust_mesh_edge_counts
    kernel.argtypes = [
        ctypes.POINTER(ctypes.c_int64),
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel.restype = ctypes.c_int
    fixture = root / "fixtures/real_scans/bunny.ply"
    reference = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    input_points = np.asarray(reference.vertices)[::70].copy()
    if args.subdivided:
        reference = reference.subdivide()
    faces = np.vstack([reference.faces, reference.faces[0]])
    assert len(faces) >= 50000
    observation = Observation(
        id="bunny",
        asset_hash=hashlib.sha256(fixture.read_bytes()).hexdigest(),
        source_kind="FIXTURE",
        samples=input_points,
    )
    evidence = EvidenceMap(voxel_size_mm=0.01)
    evidence.add_observation(observation, carve_free_space=False)
    mesh_for_hash = trimesh.Trimesh(
        vertices=reference.vertices, faces=faces, process=False
    )
    geom_hash = compute_geometry_hash(mesh_for_hash)
    original = validation._mesh_edge_counts
    calls = 0
    samples: dict[str, list[float]] = {"numpy": [], "rust": []}
    baseline: dict[str, Any] | None = None
    try:
        for i in range(9):
            for mode in ("numpy", "rust") if i % 2 == 0 else ("rust", "numpy"):
                mesh = trimesh.Trimesh(
                    vertices=reference.vertices, faces=faces, process=False
                )
                candidate = Candidate(
                    id="candidate",
                    representation=CandidateRepresentation.ORGANIC_MESH,
                    artifact_hash=geom_hash,
                    geometry_hash=geom_hash,
                    geometry_ref=mesh,
                )

                def native(mesh: trimesh.Trimesh) -> tuple[int, int]:
                    nonlocal calls
                    if mesh.is_watertight:
                        return 0, 0
                    faces = np.ascontiguousarray(mesh.faces, dtype=np.int64)
                    result = (ctypes.c_size_t * 2)()
                    rc = kernel(
                        faces.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
                        len(faces),
                        len(mesh.vertices),
                        result,
                    )
                    assert rc == 0
                    calls += 1
                    return int(result[0]), int(result[1])

                validation._mesh_edge_counts = native if mode == "rust" else original
                start = time.perf_counter()
                receipt = validation.validate_candidate(candidate, evidence)
                elapsed = (time.perf_counter() - start) * 1000
                receipt_data = asdict(receipt)
                receipt_data.pop("receipt_id")
                observed = {
                    "receipt": receipt_data,
                    "candidate_status": candidate.validation_status,
                    "candidate_export_approved": candidate.export_approved,
                    "candidate_is_solid": candidate.is_solid,
                    "metrics": candidate.metrics,
                    "metadata": candidate.metadata,
                }
                if baseline is None:
                    baseline = observed
                else:
                    assert observed == baseline
                assert not receipt.export_eligible and not candidate.is_exportable
                if i:
                    samples[mode].append(elapsed)
    finally:
        validation._mesh_edge_counts = original
    assert calls == 9
    if baseline is None:
        raise RuntimeError("Validation benchmark produced no result")
    report = {
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "bridge_sha256": hashlib.sha256(
            Path(rust_geometry.__file__).read_bytes()
        ).hexdigest(),
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "faces": len(faces),
        "observation_points": len(observation.samples),
        "native_calls": calls,
        "semantic_receipt_and_candidate_parity": True,
        "receipt": baseline["receipt"],
        "median_ms": {
            name: statistics.median(values) for name, values in samples.items()
        },
        "samples_ms": samples,
        "limits": "Experimental candidate injected into validation, not enabled in production. Eight warm paired runs on one CPU host; fixture-derived points are not independent measurements; receipt IDs intentionally excluded; no installed app, GPU or VR.",
    }
    name = (
        "edge-incidence-full-validation-subdivided-rescreen-2026-12-01.json"
        if args.subdivided
        else "edge-incidence-full-validation-rescreen-2026-12-01.json"
    )
    (root / "docs/superpowers/evidence" / name).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
