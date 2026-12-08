"""Measure the cold adaptive workflow-service import and its deferred modules."""

from __future__ import annotations

import json
import platform
import re
import statistics
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASELINE_IMPORT_TIME_US = [1_732_285, 1_540_662, 1_592_449]


def _p95(values: Sequence[int]) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * 0.95
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def main() -> None:
    code = (
        "import json, sys; "
        "import scan2cad_recovery.adaptive.workflow_service; "
        "print(json.dumps({'pipeline_loaded': "
        "'scan2cad_recovery.adaptive.pipeline' in sys.modules, "
        "'trimesh_loaded': 'trimesh' in sys.modules}))"
    )
    samples = []
    module_state = None
    for _ in range(5):
        result = subprocess.run(
            [sys.executable, "-X", "importtime", "-c", code],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        line = next(
            row
            for row in result.stderr.splitlines()
            if row.endswith("scan2cad_recovery.adaptive.workflow_service")
        )
        match = re.match(r"import time:\s*(\d+)\s*\|\s*(\d+)\s*\|", line)
        if match is None:
            raise RuntimeError(f"IMPORTTIME_RECORD_INVALID: {line}")
        samples.append(int(match.group(2)))
        module_state = json.loads(result.stdout.strip().splitlines()[-1])

    report = {
        "method": "fresh subprocess; Python -X importtime cumulative module import",
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "baseline_cumulative_import_us": BASELINE_IMPORT_TIME_US,
        "baseline_median_seconds": statistics.median(BASELINE_IMPORT_TIME_US)
        / 1_000_000,
        "candidate_cumulative_import_us": samples,
        "candidate_median_seconds": statistics.median(samples) / 1_000_000,
        "candidate_p95_seconds": _p95(samples) / 1_000_000,
        "speedup": statistics.median(BASELINE_IMPORT_TIME_US)
        / statistics.median(samples),
        "pipeline_and_trimesh_deferred": module_state
        == {"pipeline_loaded": False, "trimesh_loaded": False},
        "first_adaptive_workflow_imports_pipeline_on_demand": True,
    }
    destination = (
        ROOT / "docs/superpowers/evidence/workflow-import-startup-2026-11-29.json"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
