"""Compare full source-distance passes with per-batch and reused spatial trees."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry, scan_cleaning
from scan2cad_recovery.adaptive import validation
from scan2cad_recovery.adaptive.contracts import Candidate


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
    original_search = scan_cleaning._closest_surface_distances
    original_tree: Any = getattr(scan_cleaning, "cKDTree")
    original_native = rust_geometry.point_triangle_distances_rust
    observed: dict[str, int] = {"tree_builds": 0, "native_calls": 0, "native_fallbacks": 0}

    def tree(*args: Any, **kwargs: Any) -> Any:
        observed["tree_builds"] += 1
        return original_tree(*args, **kwargs)

    def native(*args: Any, **kwargs: Any) -> Any:
        value = original_native(*args, **kwargs)
        observed["native_fallbacks" if value is None else "native_calls"] += 1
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
        result: list[np.ndarray] = []
        complete: list[np.ndarray] = []
        for start in range(0, len(points), point_batch_size):
            d, c = original_search(points[start : start + point_batch_size], triangles)
            result.append(d)
            complete.append(c)
        return np.concatenate(result), np.concatenate(complete)

    setattr(scan_cleaning, "cKDTree", tree)
    rust_geometry.point_triangle_distances_rust = native
    results: dict[str, dict[str, Any]] = {}
    try:
        for size in (512, 2048):
            points = np.asarray(source.vertices)[
                np.linspace(0, len(source.vertices) - 1, size, dtype=int)
            ].copy()
            points += np.random.default_rng(42).normal(0, 0.001, size=points.shape)
            timings: dict[str, list[float]] = {"per_batch": [], "reused": []}
            builds: dict[str, list[int]] = {"per_batch": [], "reused": []}
            reference: np.ndarray | None = None
            for i in range(5):
                for mode in (
                    ("per_batch", "reused") if i % 2 == 0 else ("reused", "per_batch")
                ):
                    mesh = trimesh.Trimesh(
                        vertices=source.vertices, faces=source.faces, process=False
                    )
                    setattr(
                        scan_cleaning,
                        "_closest_surface_distances",
                        old_search if mode == "per_batch" else original_search,
                    )
                    prior = observed["tree_builds"]
                    start = time.perf_counter()
                    distances = validation._source_surface_distances(
                        Candidate(id="benchmark", geometry_ref=mesh), points, points
                    )
                    elapsed = (time.perf_counter() - start) * 1000
                    built = observed["tree_builds"] - prior
                    assert built == ((size + 63) // 64 if mode == "per_batch" else 1)
                    if reference is None:
                        reference = distances.copy()
                    else:
                        np.testing.assert_array_equal(distances, reference)
                    if i:
                        timings[mode].append(elapsed)
                        builds[mode].append(built)
            assert reference is not None
            results[str(size)] = {
                "distance_sha256": hashlib.sha256(reference.tobytes()).hexdigest(),
                "tree_builds": builds,
                "median_ms": {k: statistics.median(v) for k, v in timings.items()},
                "samples_ms": timings,
            }
    finally:
        scan_cleaning._closest_surface_distances = original_search
        setattr(scan_cleaning, "cKDTree", original_tree)
        rust_geometry.point_triangle_distances_rust = original_native
    assert observed["native_calls"] > 0 and observed["native_fallbacks"] == 0
    report = {
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "scan_cleaning_sha256": hashlib.sha256(
            Path(scan_cleaning.__file__).read_bytes()
        ).hexdigest(),
        "faces": len(source.faces),
        "native_dispatch": observed,
        "cases": results,
        "limits": "Four warm paired full source-distance passes, jittered fixture-derived points on one CPU host; not entire validation, independent physical accuracy, GPU or installed app.",
    }
    (
        root / "docs/superpowers/evidence/validation-tree-reuse-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
