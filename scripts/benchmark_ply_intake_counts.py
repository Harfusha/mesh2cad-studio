"""Compare PLY metadata counting against the original per-record reader."""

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
    code = inspect.getsource(importers._ply_intake_counts)
    marker = 'if len(face_element["properties"]) == 1:'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, 'if False and len(face_element["properties"]) == 1:'),
            importers.__file__,
            "exec",
        ),
        namespace,
    )
    baseline, candidate = namespace["_ply_intake_counts"], importers._ply_intake_counts
    results = []
    for name in ("fandisk.ply",):
        path = ROOT / "fixtures/real_scans" / name
        counts = baseline(path)
        assert candidate(path) == counts
        times: dict[str, list[float]] = {"baseline": [], "fast": []}
        for index in range(15):
            order = (("baseline", baseline), ("fast", candidate))
            for mode, function in order if index % 2 == 0 else reversed(order):
                started = time.perf_counter()
                assert function(path) == counts
                times[mode].append(time.perf_counter() - started)
        base, fast = (statistics.median(times[key]) for key in ("baseline", "fast"))
        results.append(
            {
                "fixture": name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "counts": counts,
                "baseline_median_s": base,
                "fast_median_s": fast,
                "baseline_p95_s": float(np.percentile(times["baseline"], 95)),
                "fast_p95_s": float(np.percentile(times["fast"], 95)),
                "speedup": base / fast,
            }
        )
    report = {
        "scenario": "PLY metadata counting on warm cache",
        "runs_per_backend": 15,
        "limitations": [
            "One binary fixture on one Windows host; cold storage and other layouts unmeasured."
        ],
        "cases": results,
    }
    output = ROOT / "docs/superpowers/evidence/ply-intake-counts-2026-11-30.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
