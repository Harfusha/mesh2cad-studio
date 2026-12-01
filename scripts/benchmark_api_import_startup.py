"""Measure cold Scan2CAD API imports in fresh Python processes."""

from __future__ import annotations

import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMPORTTIME = re.compile(r"import time:\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(.*)")
IMPORT_CODE = "import scan2cad_recovery.api"


def main() -> None:
    samples_ms = []
    module_rows = []
    child_env = os.environ.copy()
    child_env["CUDA_VISIBLE_DEVICES"] = "-1"

    for _ in range(5):
        started = time.perf_counter()
        result = subprocess.run(
            [sys.executable, "-X", "importtime", "-c", IMPORT_CODE],
            cwd=ROOT,
            env=child_env,
            capture_output=True,
            text=True,
            check=True,
        )
        samples_ms.append((time.perf_counter() - started) * 1000.0)
        imports = []
        for line in result.stderr.splitlines():
            match = IMPORTTIME.search(line)
            if match:
                imports.append(
                    {
                        "self_us": int(match.group(1)),
                        "cumulative_us": int(match.group(2)),
                        "module": match.group(3).strip(),
                    }
                )
        if not any(row["module"] == "scan2cad_recovery.api" for row in imports):
            raise RuntimeError("API_IMPORTTIME_ENTRY_MISSING")
        module_rows = imports

    report = {
        "method": "five fresh child processes; Python -X importtime; CUDA hidden to avoid external GPU lease contention",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "child_command": [sys.executable, "-X", "importtime", "-c", IMPORT_CODE],
        "samples_wall_ms": samples_ms,
        "median_wall_ms": statistics.median(samples_ms),
        "p95_wall_ms": float(__import__("numpy").percentile(samples_ms, 95)),
        "top_importtime_rows_last_run": sorted(
            module_rows, key=lambda row: row["cumulative_us"], reverse=True
        )[:20],
    }
    destination = ROOT / "docs/superpowers/evidence/api-import-startup-2026-12-01.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    main()
