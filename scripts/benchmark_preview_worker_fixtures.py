"""Compare preview subprocess worker counts on bundled scan fixtures."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    code = """
import json, sys
from pathlib import Path
from scan2cad_recovery import preview_worker, viewer_preview
viewer_preview.os.cpu_count = lambda: int(sys.argv[1])
original = viewer_preview.cKDTree
calls = []
class Tree:
    def __init__(self, points):
        self.tree = original(points)
    def query(self, points, *, k, workers=1):
        if k == 15:
            calls.append(workers)
        return self.tree.query(points, k=k, workers=workers)
viewer_preview.cKDTree = Tree
workspace = Path(sys.argv[2])
status = preview_worker.main(['--source', str(workspace / sys.argv[3]), '--kind', sys.argv[4], '--scale', '1', '--max-points', '2500', '--output', str(workspace / sys.argv[5]), '--workspace-root', str(workspace)])
print(json.dumps({'workers': calls}))
raise SystemExit(status)
"""
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    results: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-preview-fixtures-") as temp:
        workspace = Path(temp)
        for name in ("bunny.ply", "fandisk.ply", "featuretype.stl"):
            source = root / "fixtures/real_scans" / name
            shutil.copy2(source, workspace / name)
            samples: dict[str, list[float]] = {"1": [], "4": []}
            reference: dict[str, Any] | None = None
            for iteration in range(5):
                for workers in (1, 4) if iteration % 2 == 0 else (4, 1):
                    output = f"{name}-{workers}-{iteration}.json"
                    started = time.perf_counter()
                    run = subprocess.run(
                        [
                            sys.executable,
                            "-c",
                            code,
                            str(workers),
                            str(workspace),
                            name,
                            source.suffix[1:],
                            output,
                        ],
                        cwd=root,
                        env=env,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    samples[str(workers)].append((time.perf_counter() - started) * 1000)
                    if json.loads(run.stdout.splitlines()[-1]) != {"workers": [workers]}:
                        raise RuntimeError(f"Worker dispatch failed for {name}")
                    result = json.loads(
                        (workspace / output).read_text(encoding="utf-8")
                    )
                    if reference is not None and result != reference:
                        raise RuntimeError(f"Preview output changed for {name}")
                    reference = result
            if reference is None:
                raise RuntimeError(f"No preview output collected for {name}")
            results[name] = {
                "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "points": reference["total_sampled_surface_points"],
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_output_parity": True,
            }
    print(json.dumps({"logical_cpus": os.cpu_count(), "results": results}, indent=2))


if __name__ == "__main__":
    main()
