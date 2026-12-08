"""Screen cloud materialization while preserving output bits for normal voxels."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import textwrap
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive.evidence_map import (
    EvidenceMap,
    EvidenceVoxel,
    VoxelState,
)


def main() -> None:
    original = EvidenceMap.get_surface_cloud
    source = textwrap.dedent(inspect.getsource(original))
    old = "return np.array(pts, dtype=np.float32)"
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    exec(
        source.replace(
            old, "return np.concatenate(pts).astype(np.float32).reshape(-1, 3)"
        ),
        namespace,
    )
    candidate = namespace["get_surface_cloud"]
    rng = np.random.default_rng(42)
    results = {}
    for count in (1000, 10000, 50000):
        evidence = EvidenceMap()
        points = rng.normal(size=(count, 3)).astype(np.float32)
        for i in range(count):
            evidence.voxels[(i, 0, 0)] = EvidenceVoxel(
                coord=(i, 0, 0),
                state=VoxelState.OBSERVED_SURFACE,
                is_measured=True,
                mean_position=points[i],
                region_id="even" if i % 2 == 0 else "odd",
            )
        for selection in (None, ["even"]):
            reference = original(evidence, selection)
            assert candidate(evidence, selection).tobytes() == reference.tobytes()
            times: dict[str, list[float]] = {"original": [], "candidate": []}
            for i in range(5):
                order = (("original", original), ("candidate", candidate))
                for label, func in order if i % 2 == 0 else reversed(order):
                    start = time.perf_counter()
                    result = func(evidence, selection)
                    times[label].append((time.perf_counter() - start) * 1000)
                    assert result.tobytes() == reference.tobytes()
            results[f"{count}-{'all' if selection is None else 'region'}"] = {
                "milliseconds": times,
                "median_ms": {
                    key: statistics.median(values) for key, values in times.items()
                },
            }
    report = {
        "source_sha256": hashlib.sha256(
            Path(inspect.getfile(original)).read_bytes()
        ).hexdigest(),
        "input": "synthetic measured voxels with float32 3-vectors",
        "results": results,
        "limitations": "candidate assumes 3-vector shapes and exact dtype semantics; malformed/publicly mutated voxels not covered",
    }
    Path(
        "docs/superpowers/evidence/evidence-surface-cloud-screen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
