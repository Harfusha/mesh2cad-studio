"""Compare complete validation with rebuilt or shared spatial indexes."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry, scan_cleaning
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
    dll = (
        root
        / "dist/codex-validation-precision-native-20261201/release/scan2cad_geometry_core.dll"
    )
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    fixture = root / "fixtures/real_scans/bunny.ply"
    source = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    points = np.asarray(source.vertices)[::70].copy()
    points += np.random.default_rng(42).normal(0, 0.001, size=points.shape)
    obs = Observation(
        id="bunny",
        asset_hash=hashlib.sha256(fixture.read_bytes()).hexdigest(),
        source_kind="FIXTURE",
        samples=points,
    )
    evidence = EvidenceMap(voxel_size_mm=0.01)
    evidence.add_observation(obs, carve_free_space=False)
    faces = np.vstack([source.faces, source.faces[0]])
    digest = compute_geometry_hash(
        trimesh.Trimesh(vertices=source.vertices, faces=faces, process=False)
    )
    original_search = scan_cleaning._closest_surface_distances
    original_tree: Any = getattr(scan_cleaning, "cKDTree")
    original_native = rust_geometry.point_triangle_distances_rust
    calls: dict[str, int] = {"tree": 0, "native": 0, "fallback": 0}

    def tree(*args: Any, **kwargs: Any) -> Any:
        calls["tree"] += 1
        return original_tree(*args, **kwargs)

    def native(*args: Any, **kwargs: Any) -> Any:
        value = original_native(*args, **kwargs)
        calls["fallback" if value is None else "native"] += 1
        return value

    def old_search(
        points: np.ndarray,
        triangles: np.ndarray,
        *,
        initial_neighbors: int = 8,
        max_neighbors: int = 2048,
        point_batch_size: int | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        assert point_batch_size is not None
        pieces: list[tuple[np.ndarray, np.ndarray]] = [
            original_search(points[i : i + point_batch_size], triangles)
            for i in range(0, len(points), point_batch_size)
        ]
        return np.concatenate([p[0] for p in pieces]), np.concatenate(
            [p[1] for p in pieces]
        )

    setattr(scan_cleaning, "cKDTree", tree)
    rust_geometry.point_triangle_distances_rust = native
    samples: dict[str, list[float]] = {"per_batch": [], "reused": []}
    builds: dict[str, list[int]] = {"per_batch": [], "reused": []}
    baseline: dict[str, Any] | None = None
    try:
        for i in range(6):
            for mode in (
                ("per_batch", "reused") if i % 2 == 0 else ("reused", "per_batch")
            ):
                mesh = trimesh.Trimesh(
                    vertices=source.vertices, faces=faces, process=False
                )
                candidate = Candidate(
                    id="candidate",
                    representation=CandidateRepresentation.ORGANIC_MESH,
                    artifact_hash=digest,
                    geometry_hash=digest,
                    geometry_ref=mesh,
                )
                setattr(
                    scan_cleaning,
                    "_closest_surface_distances",
                    old_search if mode == "per_batch" else original_search,
                )
                before = calls["tree"]
                start = time.perf_counter()
                receipt = validation.validate_candidate(candidate, evidence)
                elapsed = (time.perf_counter() - start) * 1000
                built = calls["tree"] - before
                expected_builds = (
                    (len(evidence.get_surface_cloud()) + 63) // 64
                    if mode == "per_batch"
                    else 1
                )
                assert built == expected_builds
                content = asdict(receipt)
                content.pop("receipt_id")
                if baseline is None:
                    baseline = content
                else:
                    assert content == baseline
                assert not receipt.export_eligible
                if i:
                    samples[mode].append(elapsed)
                    builds[mode].append(built)
    finally:
        scan_cleaning._closest_surface_distances = original_search
        setattr(scan_cleaning, "cKDTree", original_tree)
        rust_geometry.point_triangle_distances_rust = original_native
    assert calls["native"] > 0 and calls["fallback"] == 0
    report = {
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "scan_cleaning_sha256": hashlib.sha256(
            Path(scan_cleaning.__file__).read_bytes()
        ).hexdigest(),
        "faces": len(faces),
        "input_points": len(points),
        "measured_voxels": len(evidence.get_surface_cloud()),
        "receipt_parity_except_id": True,
        "receipt": baseline,
        "native_calls": calls,
        "tree_builds": builds,
        "median_ms": {k: statistics.median(v) for k, v in samples.items()},
        "samples_ms": samples,
        "limits": "Five warm paired complete validations on one CPU host; fixture-derived points are not independent; generated receipt IDs excluded; no installed app, GPU or VR.",
    }
    (
        root / "docs/superpowers/evidence/validation-tree-reuse-full-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
