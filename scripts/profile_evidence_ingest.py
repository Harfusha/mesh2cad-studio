"""Profile production evidence-map ingestion of a real mesh fixture's vertices."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import io
import json
import pstats
import statistics
import time
from pathlib import Path

import numpy as np
import trimesh

from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--copies", type=int, default=1)
    options = parser.parse_args()
    source = Path("fixtures/real_scans/fandisk.ply")
    mesh = trimesh.load(source, file_type="ply", force="mesh", process=True)
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError("Expected a triangle mesh fixture")
    points = np.asarray(mesh.vertices * options.scale, dtype=np.float32)
    if options.copies < 1:
        parser.error("--copies must be positive")
    points = np.tile(points, (options.copies, 1))
    assert len(points) > 0 and np.isfinite(points).all()

    def run() -> tuple[float, int, str]:
        evidence = EvidenceMap(voxel_size_mm=2.0)
        observation = Observation(
            id="fixture",
            asset_hash="fixture",
            source_kind="FERRET_SCAN",
            samples=points,
        )
        started = time.perf_counter()
        evidence.add_observation(observation, carve_free_space=False)
        elapsed = (time.perf_counter() - started) * 1000
        cloud = evidence.get_surface_cloud()
        return (
            elapsed,
            len(evidence.voxels),
            hashlib.sha256(cloud.tobytes()).hexdigest(),
        )

    samples = [run() for _ in range(3)]
    assert len({(count, digest) for _, count, digest in samples}) == 1
    profiler = cProfile.Profile()
    profiler.enable()
    profiled = run()
    profiler.disable()
    assert profiled[1:] == samples[0][1:]
    stream = io.StringIO()
    pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(
        "cumulative"
    ).print_stats(18)
    report = {
        "fixture_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "scale": options.scale,
        "copies": options.copies,
        "input_vertices": len(points),
        "samples_ms": [sample[0] for sample in samples],
        "median_ms": statistics.median(sample[0] for sample in samples),
        "voxel_count": samples[0][1],
        "surface_sha256": samples[0][2],
        "profile": stream.getvalue(),
        "limitations": "fixture vertices (scale is artificial), one observation, no free-space carving, profile includes extraction",
    }
    output = (
        "evidence-ingest-profile-2026-12-01.json"
        if options.scale == 1.0
        else "evidence-ingest-profile-scaled-2026-12-01.json"
    )
    if options.copies != 1:
        output = "evidence-ingest-profile-repeated-2026-12-01.json"
    Path("docs/superpowers/evidence", output).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
