"""Compare full validation using trimesh proximity and the corrected search."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import TypedDict, cast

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


class ValidationOutcome(TypedDict):
    validation_status: str
    export_eligible: bool
    snapshot_hash: str
    rms: float
    p95: float
    max: float
    nonmanifold_edges: int


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-native", action="store_true")
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    run_id = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + (
        f".{time.time_ns() % 1_000_000_000:09d}Z"
    )
    suffix = "-cpu-fallback" if options.no_native else ""
    output = options.output or (
        root
        / "docs/superpowers/evidence"
        / f"validation-precise-distance-{run_id}{suffix}.json"
    )
    output = output.resolve()
    if output.exists():
        parser.error(f"Refusing to overwrite existing benchmark report: {output}")
    dll = rust_geometry._find_rust_library()
    if dll is None:
        parser.error("The packaged Rust geometry library is unavailable")
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    old_distance = validation._source_surface_distances
    old_native = rust_geometry.point_triangle_distances_rust
    old_native_sensitivity = (
        rust_geometry.point_triangle_distances_with_sensitivity_rust
    )
    old_numpy = triangle_distance.point_triangle_distances
    counts = {
        "native_calls": 0,
        "native_fallbacks": 0,
        "sensitivity_calls": 0,
        "sensitivity_fallbacks": 0,
        "numpy_calls": 0,
    }

    def native(points: np.ndarray, triangles: np.ndarray) -> np.ndarray | None:
        value = None if options.no_native else old_native(points, triangles)
        counts["native_fallbacks" if value is None else "native_calls"] += 1
        return value

    def native_with_sensitivity(
        points: np.ndarray, triangles: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray] | None:
        value = (
            None
            if options.no_native
            else old_native_sensitivity(points, triangles)
        )
        counts[
            "sensitivity_fallbacks" if value is None else "sensitivity_calls"
        ] += 1
        return value

    def numpy_fallback(points: np.ndarray, triangles: np.ndarray) -> np.ndarray:
        counts["numpy_calls"] += 1
        return old_numpy(points, triangles)

    rust_geometry.point_triangle_distances_rust = native
    rust_geometry.point_triangle_distances_with_sensitivity_rust = (
        native_with_sensitivity
    )
    triangle_distance.point_triangle_distances = numpy_fallback
    results: dict[str, object] = {}
    try:
        for name in ("fandisk.ply", "bunny.ply"):
            path = root / "fixtures/real_scans" / name
            source = cast(
                trimesh.Trimesh,
                trimesh.load(path, file_type="ply", force="mesh", process=True),
            )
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
            timings: dict[str, list[float]] = {"old": [], "corrected": []}
            outcomes: dict[str, ValidationOutcome] = {}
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
                            lambda candidate, measured_points, sampled_surface: (
                                trimesh.proximity.closest_point(  # type: ignore[no-untyped-call]  # trimesh proximity has no typed signature.
                                    candidate.geometry_ref, measured_points
                                )[1]
                            )
                        )
                    else:
                        validation._source_surface_distances = old_distance
                    start = time.perf_counter()
                    receipt = validation.validate_candidate(candidate, evidence)
                    elapsed = (time.perf_counter() - start) * 1000
                    observed: ValidationOutcome = {
                        "validation_status": receipt.validation_status,
                        "export_eligible": receipt.export_eligible,
                        "snapshot_hash": receipt.evidence_snapshot_hash,
                        "rms": receipt.source_fit_rms_mm,
                        "p95": receipt.source_fit_p95_mm,
                        "max": receipt.source_fit_max_mm,
                        "nonmanifold_edges": cast(
                            int, receipt.details["mesh_nonmanifold_edge_count"]
                        ),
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
        rust_geometry.point_triangle_distances_with_sensitivity_rust = (
            old_native_sensitivity
        )
        triangle_distance.point_triangle_distances = old_numpy
    if options.no_native:
        assert not counts["native_calls"] and not counts["sensitivity_calls"]
        assert counts["native_fallbacks"] and counts["sensitivity_fallbacks"]
    else:
        assert counts["native_calls"] or counts["sensitivity_calls"]
        assert not counts["native_fallbacks"] and not counts["sensitivity_fallbacks"]
    assert validation.__file__ is not None
    import scan2cad_recovery.scan_cleaning as scan_cleaning

    assert scan_cleaning.__file__ is not None
    report = {
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(Path(validation.__file__).read_bytes()).hexdigest(),
        "scan_cleaning_sha256": hashlib.sha256(Path(scan_cleaning.__file__).read_bytes()).hexdigest(),
        "dispatch": counts,
        "forced_no_native": options.no_native,
        "cases": results,
        "limits": "Five warm paired CPU runs, 500 fixture-derived jittered points per case, one shared host with uncontrolled background load; source-fit numbers intentionally change; no independent physical accuracy, installed app or GPU/VR.",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output.open("x", encoding="utf-8") as report_file:
            report_file.write(json.dumps(report, indent=2) + "\n")
    except FileExistsError:
        parser.error(f"Refusing to overwrite existing benchmark report: {output}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
