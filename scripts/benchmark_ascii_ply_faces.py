"""Compare complete ASCII PLY imports with and without fast face validation."""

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
    code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element.get("name") == "face"'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, "and False " + marker, 1), importers.__file__, "exec"
        ),
        namespace,
    )
    baseline, candidate = (
        namespace["read_ply_with_metadata"],
        importers.read_ply_with_metadata,
    )
    path = ROOT / "fixtures/real_scans/bunny.ply"
    left, left_meta = baseline(path)
    right, right_meta = candidate(path)
    np.testing.assert_array_equal(left, right)
    assert left_meta == right_meta
    times: dict[str, list[float]] = {"baseline": [], "fast": []}
    for index in range(9):
        order = (("baseline", baseline), ("fast", candidate))
        for name, function in order if index % 2 == 0 else reversed(order):
            start = time.perf_counter()
            function(path)
            times[name].append(time.perf_counter() - start)
    base, fast = (statistics.median(times[key]) for key in ("baseline", "fast"))
    report = {
        "scenario": "full validated ASCII PLY import on warm cache",
        "fixture": str(path.relative_to(ROOT)),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "vertices": len(left),
        "runs_per_backend": 9,
        "baseline_median_s": base,
        "fast_median_s": fast,
        "baseline_p95_s": float(np.percentile(times["baseline"], 95)),
        "fast_p95_s": float(np.percentile(times["fast"], 95)),
        "speedup": base / fast,
        "exact_points_and_metadata": True,
        "limitations": [
            "One ASCII fixture and Windows host; cold storage and other layouts unmeasured."
        ],
    }
    output = ROOT / "docs/superpowers/evidence/ascii-ply-faces-2026-11-30.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
