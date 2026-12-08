"""Compare NumPy region grouping inside full evidence ingestion."""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import statistics
import textwrap
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap


def main() -> None:
    original = EvidenceMap.partition_regions
    source = textwrap.dedent(inspect.getsource(original))
    old = """    cell_bins: dict[tuple[int, int, int], list[int]] = {}
    for idx, c in enumerate(cell_coords):
        key = (int(c[0]), int(c[1]), int(c[2]))
        cell_bins.setdefault(key, []).append(idx)
"""
    new = """    keys, inverse = np.unique(cell_coords, axis=0, return_inverse=True)
    order = np.argsort(inverse, kind="stable")
    counts = np.bincount(inverse, minlength=len(keys))
    ends = np.cumsum(counts)
    starts = np.concatenate(([0], ends[:-1]))
    cell_bins = {tuple(map(int, key)): order[start:end].tolist() for key, start, end in zip(keys, starts, ends)}
"""
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    exec(source.replace(old, new), namespace)
    candidate = namespace["partition_regions"]
    fixture = Path("fixtures/real_scans/fandisk.ply")
    mesh = trimesh.load(fixture, file_type="ply", force="mesh", process=True)
    if not isinstance(mesh, trimesh.Trimesh):
        raise TypeError("Expected a triangle mesh fixture")
    rng = np.random.default_rng(42)
    datasets = {
        "fandisk_scaled": np.asarray(mesh.vertices * 100, dtype=np.float32),
        "synthetic_50k": rng.uniform(-150, 150, (50000, 3)).astype(np.float32),
    }
    results: dict[str, dict[str, Any]] = {}
    try:
        for label, points in datasets.items():
            samples: dict[str, list[float]] = {"original": [], "candidate": []}
            signatures = {}
            for i in range(3):
                order = (("original", original), ("candidate", candidate))
                for mode, func in order if i % 2 == 0 else reversed(order):
                    setattr(EvidenceMap, "partition_regions", func)
                    evidence = EvidenceMap(voxel_size_mm=2.0)
                    observation = Observation(
                        id="fixture",
                        asset_hash="fixture",
                        source_kind="FERRET_SCAN",
                        samples=points,
                    )
                    started = time.perf_counter()
                    evidence.add_observation(observation, carve_free_space=False)
                    samples[mode].append((time.perf_counter() - started) * 1000)
                    regions = [
                        dataclasses.asdict(region)
                        for region in evidence.regions.values()
                    ]
                    for region in regions:
                        region["flags"] = sorted(region["flags"])
                    signature = json.dumps(
                        {
                            "regions": regions,
                            "assignments": [
                                (voxel.coord, voxel.region_id)
                                for voxel in evidence.voxels.values()
                            ],
                        },
                        sort_keys=True,
                    )
                    signatures[mode] = hashlib.sha256(signature.encode()).hexdigest()
                    if len(signatures) == 2:
                        assert signatures["original"] == signatures["candidate"]
            results[label] = {
                "input_count": len(points),
                "milliseconds": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "signature_sha256": signatures["original"],
            }
    finally:
        setattr(EvidenceMap, "partition_regions", original)
    report = {
        "source_sha256": hashlib.sha256(
            Path(inspect.getfile(original)).read_bytes()
        ).hexdigest(),
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "results": results,
        "limits": "one scaled mesh and random cloud, no free-space carving; only regions and voxel assignments compared",
    }
    Path(
        "docs/superpowers/evidence/evidence-region-grouping-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
