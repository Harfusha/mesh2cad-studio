"""Compare complete binary PLY reads with and without batched face validation."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import importers

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    source = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element["name"] == "face"'
    assert source.count(marker) == 1
    baseline_source = source.replace(marker, "and False " + marker, 1)
    namespace = dict(vars(importers))
    exec(compile(baseline_source, importers.__file__, "exec"), namespace)
    baseline = namespace["read_ply_with_metadata"]
    candidate = importers.read_ply_with_metadata
    path = ROOT / "fixtures/real_scans/fandisk.ply"
    expected_points, expected_metadata = baseline(path)
    actual_points, actual_metadata = candidate(path)
    np.testing.assert_array_equal(actual_points, expected_points)
    assert actual_metadata == expected_metadata
    timings: dict[str, list[float]] = {"baseline": [], "batched": []}
    for index in range(15):
        order = (("baseline", baseline), ("batched", candidate))
        if index % 2:
            order = tuple(reversed(order))
        for name, function in order:
            started = time.perf_counter()
            function(path)
            timings[name].append(time.perf_counter() - started)
    medians = {name: statistics.median(values) for name, values in timings.items()}
    report = {
        "scenario": "complete validated PLY import on warm filesystem cache",
        "fixture": str(path.relative_to(ROOT)),
        "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "vertices": len(actual_points),
        "runs_per_backend": 15,
        "baseline_median_s": medians["baseline"],
        "batched_median_s": medians["batched"],
        "baseline_p95_s": float(np.percentile(timings["baseline"], 95)),
        "batched_p95_s": float(np.percentile(timings["batched"], 95)),
        "speedup": medians["baseline"] / medians["batched"],
        "exact_points_and_metadata": True,
        "limitations": [
            "One binary fixture and one Windows host; cold storage and other PLY layouts unmeasured."
        ],
    }
    output = ROOT / "docs/superpowers/evidence/binary-ply-faces-2026-11-30.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
