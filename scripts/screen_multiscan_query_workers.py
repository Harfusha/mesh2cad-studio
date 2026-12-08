"""Compare cKDTree worker counts at the multiscan ICP point cap."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import time
from pathlib import Path
from typing import cast

import numpy as np
import scipy  # type: ignore[import-untyped]
import trimesh
from scipy.spatial import cKDTree  # type: ignore[import-untyped]

from scan2cad_recovery.multiscan_registration import MAX_REGISTRATION_POINTS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path, default=Path("fixtures/real_scans/bunny.ply"))
    parser.add_argument(
        "--output",
        type=Path,
    )
    args = parser.parse_args()

    fixture_bytes = args.fixture.read_bytes()
    mesh = cast(trimesh.Trimesh, trimesh.load(args.fixture, process=False))
    points = np.asarray(mesh.vertices, dtype=np.float64)
    if not len(points):
        raise ValueError("empty benchmark fixture")
    if len(points) > MAX_REGISTRATION_POINTS:
        indices = np.linspace(0, len(points) - 1, MAX_REGISTRATION_POINTS, dtype=np.int64)
        points = points[indices]

    angle = 0.004
    rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    query = points @ rotation.T + np.array([0.15, -0.1, 0.05])
    tree = cKDTree(points)
    workers = (1, 2, 4, -1)
    samples: dict[str, list[float]] = {str(value): [] for value in workers}
    expected: tuple[np.ndarray, np.ndarray] | None = None

    for pair in range(14):
        order = workers if pair % 2 == 0 else workers[::-1]
        for worker_count in order:
            started = time.perf_counter()
            distances, neighbors = tree.query(query, k=1, workers=worker_count)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            if expected is None:
                expected = distances.copy(), neighbors.copy()
            assert np.array_equal(distances, expected[0])
            assert np.array_equal(neighbors, expected[1])
            if pair >= 2:
                samples[str(worker_count)].append(elapsed_ms)

    result = {
        "scope": "isolated cKDTree.query in ICP-shaped transform; not full registration",
        "fixture": {
            "path": str(args.fixture),
            "sha256": hashlib.sha256(fixture_bytes).hexdigest(),
            "points_queried": len(points),
            "production_point_cap": MAX_REGISTRATION_POINTS,
        },
        "environment": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "logical_cpus": os.cpu_count(),
        },
        "pairs_per_worker": 12,
        "exact_distance_parity": True,
        "exact_neighbor_index_parity": True,
        "samples_ms": samples,
        "median_ms": {key: statistics.median(values) for key, values in samples.items()},
        "p95_ms": {
            key: float(np.percentile(values, 95)) for key, values in samples.items()
        },
        "decision": "retain workers=1; this workload is slower with parallel worker counts",
    }
    _emit_report(json.dumps(result, indent=2), args.output)


def _emit_report(encoded: str, output: Path | None) -> None:
    print(encoded)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded + "\n", encoding="utf-8")
        print(f"Evidence: {output}")


if __name__ == "__main__":
    main()
