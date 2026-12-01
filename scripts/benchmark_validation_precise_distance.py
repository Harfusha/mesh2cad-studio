"""Compare full validation using trimesh proximity and the corrected search."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry, triangle_distance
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
    parser.add_argument("--no-native", action="store_true")
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "dist/codex-qef-workers-native-20261201/release/scan2cad_geometry_core.dll"
    )
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    old_distance = validation._source_surface_distances
    old_native = rust_geometry.point_triangle_distances_rust
    old_numpy = triangle_distance.point_triangle_distances
    counts = {"native_calls": 0, "native_fallbacks": 0, "numpy_calls": 0}

    def native(*args, **kwargs):
        value = None if options.no_native else old_native(*args, **kwargs)
        counts["native_fallbacks" if value is None else "native_calls"] += 1
        return value

    def numpy_fallback(*args, **kwargs):
        counts["numpy_calls"] += 1
        return old_numpy(*args, **kwargs)

    rust_geometry.point_triangle_distances_rust = native
    triangle_distance.point_triangle_distances = numpy_fallback
    results = {}
    try:
        for name in ("fandisk.ply", "bunny.ply"):
            path = root / "fixtures/real_scans" / name
            source = trimesh.load(path, file_type="ply", force="mesh", process=True)
            points = np.asarray(source.vertices)[
                :: max(1, len(source.vertices) // 500)
            ][:500].copy()
            points += np.random.default_rng(42).normal(0, 0.001, size=points.shape)
            obs = Observation(
                id="fixture",
                asset_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                source_kind="FIXTURE",
                samples=points,
            )
            evidence = EvidenceMap(voxel_size_mm=0.01)
            evidence.add_observation(obs, carve_free_space=False)
            faces = np.vstack([source.faces, source.faces[0]])
            geom_hash = compute_geometry_hash(
                trimesh.Trimesh(vertices=source.vertices, faces=faces, process=False)
            )
            timings = {"old": [], "corrected": []}
            outcomes = {}
            for i in range(6):
                for mode in (
                    ("old", "corrected") if i % 2 == 0 else ("corrected", "old")
                ):
                    mesh = trimesh.Trimesh(
                        vertices=source.vertices, faces=faces, process=False
                    )
                    candidate = Candidate(
                        id="candidate",
                        representation=CandidateRepresentation.ORGANIC_MESH,
                        artifact_hash=geom_hash,
                        geometry_hash=geom_hash,
                        geometry_ref=mesh,
                    )
                    if mode == "old":
                        validation._source_surface_distances = (
                            lambda candidate, measured, sampled: (
                                trimesh.proximity.closest_point(
                                    candidate.geometry_ref, measured
                                )[1]
                            )
                        )
                    else:
                        validation._source_surface_distances = old_distance
                    start = time.perf_counter()
                    receipt = validation.validate_candidate(candidate, evidence)
                    elapsed = (time.perf_counter() - start) * 1000
                    observed = {
                        "validation_status": receipt.validation_status,
                        "export_eligible": receipt.export_eligible,
                        "snapshot_hash": receipt.evidence_snapshot_hash,
                        "rms": receipt.source_fit_rms_mm,
                        "p95": receipt.source_fit_p95_mm,
                        "max": receipt.source_fit_max_mm,
                        "nonmanifold_edges": receipt.details[
                            "mesh_nonmanifold_edge_count"
                        ],
                    }
                    if mode in outcomes:
                        assert observed == outcomes[mode]
                    else:
                        outcomes[mode] = observed
                    if i:
                        timings[mode].append(elapsed)
            for key in (
                "validation_status",
                "export_eligible",
                "snapshot_hash",
                "nonmanifold_edges",
            ):
                assert outcomes["old"][key] == outcomes["corrected"][key]
            assert outcomes["corrected"]["rms"] <= outcomes["old"]["rms"] + 1e-10
            results[name] = {
                "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "faces": len(faces),
                "input_points": len(points),
                "outcomes": outcomes,
                "median_ms": {k: statistics.median(v) for k, v in timings.items()},
                "samples_ms": timings,
            }
    finally:
        validation._source_surface_distances = old_distance
        rust_geometry.point_triangle_distances_rust = old_native
        triangle_distance.point_triangle_distances = old_numpy
    if options.no_native:
        assert counts["native_calls"] == 0 and counts["native_fallbacks"] > 0
    else:
        assert counts["native_calls"] > 0 and counts["native_fallbacks"] == 0
    report = {
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "scan_cleaning_sha256": hashlib.sha256(
            Path(
                __import__("scan2cad_recovery.scan_cleaning", fromlist=["x"]).__file__
            ).read_bytes()
        ).hexdigest(),
        "dispatch": counts,
        "forced_no_native": options.no_native,
        "cases": results,
        "limits": "Five warm paired CPU runs, fixture-derived jittered points, one host; source-fit numbers intentionally change; no independent physical accuracy, installed app or GPU/VR.",
    }
    name = (
        "validation-precise-distance-cpu-fallback-2026-12-01.json"
        if options.no_native
        else "validation-precise-distance-2026-12-01.json"
    )
    (root / "docs/superpowers/evidence" / name).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
