"""Measure fresh-process CPU sampling with automatic Rust dispatch and fallback."""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CHILD = r"""
import hashlib,json,sys,time,numpy as np
import scan2cad_recovery.multiscan_workflow as workflow
n=int(sys.argv[1]); mode=sys.argv[2]; rng=np.random.default_rng(42+n)
cloud=rng.normal(size=(n,3))*[20,8,2]; rows=[{"points":cloud},{"points":cloud+[50,0,0]}]; transforms=[np.eye(4)]*2
was_loaded=workflow.rust_library_loaded()
if mode=="numpy": workflow.voxel_downsample_rust=lambda *_:None
start=time.perf_counter(); points,meta=workflow._balanced_multiscan_points(rows,transforms,max_points=n); elapsed=time.perf_counter()-start
print(json.dumps({"seconds":elapsed,"before_loaded":was_loaded,"after_loaded":workflow.rust_library_loaded(),"digest":hashlib.sha256(points.tobytes()).hexdigest(),"metadata":meta}))
"""


def main() -> None:
    cases: list[dict[str, Any]] = []
    for size in (10, 30, 100, 300, 1000):
        samples: dict[str, list[float]] = {"numpy": [], "auto": []}
        first: dict[str, dict[str, Any]] = {}
        for iteration in range(5):
            for mode in ("numpy", "auto") if iteration % 2 == 0 else ("auto", "numpy"):
                result = json.loads(
                    subprocess.check_output(
                        [sys.executable, "-c", CHILD, str(size), mode],
                        cwd=ROOT,
                        text=True,
                    )
                )
                assert result["before_loaded"] is False
                if mode not in first:
                    first[mode] = result
                else:
                    assert (
                        result["digest"] == first[mode]["digest"]
                        and result["metadata"] == first[mode]["metadata"]
                    )
                samples[mode].append(result["seconds"])
        assert first["numpy"]["digest"] == first["auto"]["digest"]
        assert first["numpy"]["metadata"] == first["auto"]["metadata"]
        a, b = (statistics.median(samples[mode]) for mode in ("numpy", "auto"))
        cases.append(
            {
                "points_per_view": size,
                "auto_loaded_native": first["auto"]["after_loaded"],
                "numpy_median_s": a,
                "auto_median_s": b,
                "speedup": a / b,
                "parity": True,
                "numpy_samples_s": samples["numpy"],
                "auto_samples_s": samples["auto"],
            }
        )
    report = {
        "scenario": "fresh Python processes; timer covers sampling and any native library load",
        "runs_per_backend": 5,
        "cases": cases,
        "limitations": [
            "Synthetic data, one host; Python interpreter and module import time excluded."
        ],
    }
    path = ROOT / "docs/superpowers/evidence/multiscan-voxel-cold-2026-11-30.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
