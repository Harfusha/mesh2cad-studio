from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.scan_cleaning import _closest_surface_distances

ROOT = Path(__file__).resolve().parents[1]


def _run(
    points: np.ndarray, triangles: np.ndarray, *, use_rust: bool
) -> tuple[tuple[np.ndarray, np.ndarray], int]:
    from trimesh import triangles as trimesh_triangles

    native = rust_geometry.point_triangle_distances_rust
    closest_point = cast(
        Callable[[np.ndarray, np.ndarray], np.ndarray],
        trimesh_triangles.closest_point,
    )
    pair_count = 0

    def count_numpy(candidates: np.ndarray, queries: np.ndarray) -> np.ndarray:
        nonlocal pair_count
        pair_count += len(queries)
        return closest_point(candidates, queries)

    def count_rust(
        points: np.ndarray, triangles: np.ndarray
    ) -> np.ndarray | None:
        nonlocal pair_count
        pair_count += len(points)
        return native(points, triangles)

    trimesh_triangles.closest_point = count_numpy
    rust_geometry.point_triangle_distances_rust = (
        count_rust if use_rust else lambda *_: None
    )
    try:
        result = _closest_surface_distances(
            points,
            triangles,
            initial_neighbors=8,
            max_neighbors=min(2048, len(triangles)),
        )
    finally:
        trimesh_triangles.closest_point = closest_point
        rust_geometry.point_triangle_distances_rust = native
    return result, pair_count


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--subdivisions", type=int, nargs="+", default=[2, 3, 4])
    parser.add_argument("--query-count", type=int, default=512)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "closest-surface-rust-2026-11-30.json",
    )
    args = parser.parse_args()
    if (
        args.query_count < 1
        or args.repeats < 5
        or any(level < 1 or level > 5 for level in args.subdivisions)
    ):
        parser.error("query-count >= 1, repeats >= 5, subdivisions in [1, 5] required")

    cases = []
    for level in args.subdivisions:
        mesh = trimesh.creation.icosphere(subdivisions=level, radius=10.0)
        triangles = np.asarray(mesh.triangles, dtype=np.float64)
        vertex_ids = np.linspace(
            0,
            len(mesh.vertices) - 1,
            min(args.query_count, len(mesh.vertices)),
            dtype=np.int64,
        )
        rng = np.random.default_rng(91_007 + level)
        points = np.asarray(mesh.vertices[vertex_ids], dtype=np.float64) + rng.normal(
            scale=0.02, size=(len(vertex_ids), 3)
        )
        input_hash = hashlib.sha256(points.tobytes() + triangles.tobytes()).hexdigest()
        expected, baseline_pairs = _run(points, triangles, use_rust=False)
        actual, rust_pairs = _run(points, triangles, use_rust=True)
        np.testing.assert_array_equal(actual[1], expected[1])
        np.testing.assert_allclose(actual[0], expected[0], rtol=1e-12, atol=1e-12)
        assert rust_pairs == baseline_pairs

        samples: dict[bool, list[float]] = {False: [], True: []}
        for repeat in range(args.repeats):
            order = (False, True) if repeat % 2 == 0 else (True, False)
            for use_rust in order:
                started = time.perf_counter()
                result, pair_count = _run(points, triangles, use_rust=use_rust)
                samples[use_rust].append(time.perf_counter() - started)
                np.testing.assert_array_equal(result[1], expected[1])
                np.testing.assert_allclose(
                    result[0], expected[0], rtol=1e-12, atol=1e-12
                )
                assert pair_count == baseline_pairs
        numpy_median = statistics.median(samples[False])
        rust_median = statistics.median(samples[True])
        cases.append(
            {
                "subdivisions": level,
                "face_count": len(triangles),
                "query_count": len(points),
                "candidate_pairs": baseline_pairs,
                "input_sha256": input_hash,
                "numpy_seconds": samples[False],
                "rust_seconds": samples[True],
                "numpy_median_seconds": numpy_median,
                "rust_median_seconds": rust_median,
                "speedup": numpy_median / rust_median,
                "distance_parity_atol": 1e-12,
                "completeness_parity": True,
                "candidate_pair_count_parity": True,
            }
        )
    report = {
        "schema_version": 1,
        "benchmark": "bounded closest-surface mesh search: trimesh NumPy versus paired Rust",
        "revision": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "repeats": args.repeats,
        "query_count_limit": args.query_count,
        "parity": "exact search-completeness and candidate-pair counts; distances within 1e-12 mm",
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
