"""Compare Rust and NumPy multiscan sampling on checked-in scan fixtures."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import multiscan_workflow as workflow
from scan2cad_recovery import rust_geometry
from scan2cad_recovery.importers import load_scan

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ("bunny.ply", "fandisk.ply")
MAX_POINTS = 8_000
RUNS = 11


def main() -> None:
    fixture_root = ROOT / "fixtures/real_scans"
    rows = [
        {"points": load_scan(fixture_root / name, "ply")} for name in FIXTURES
    ]
    rows[1]["points"] = rows[1]["points"] + np.array([180.0, 0.0, 0.0])
    transforms = [np.eye(4), np.eye(4)]
    native = getattr(workflow, "voxel_downsample_rust")
    samples: dict[str, list[float]] = {"numpy": [], "rust": []}
    outputs = {}
    try:
        for run in range(RUNS + 1):
            order = ("numpy", "rust") if run % 2 == 0 else ("rust", "numpy")
            for mode in order:
                setattr(
                    workflow,
                    "voxel_downsample_rust",
                    (lambda *_: None) if mode == "numpy" else native,
                )
                started = time.perf_counter()
                result = workflow._balanced_multiscan_points(
                    rows, transforms, max_points=MAX_POINTS
                )
                elapsed = time.perf_counter() - started
                if run == 0:
                    outputs[mode] = result
                else:
                    samples[mode].append(elapsed)
    finally:
        setattr(workflow, "voxel_downsample_rust", native)

    np.testing.assert_array_equal(outputs["numpy"][0], outputs["rust"][0])
    assert outputs["numpy"][1] == outputs["rust"][1]
    dll = rust_geometry._find_rust_library()
    if dll is None:
        raise RuntimeError("RUST_GEOMETRY_DLL_UNAVAILABLE")

    medians = {mode: statistics.median(values) for mode, values in samples.items()}
    report = {
        "scenario": "CPU balanced sampling from two checked-in scan point-cloud fixtures",
        "fixtures": [
            {
                "path": f"fixtures/real_scans/{name}",
                "points": len(rows[index]["points"]),
                "sha256": hashlib.sha256((fixture_root / name).read_bytes()).hexdigest(),
            }
            for index, name in enumerate(FIXTURES)
        ],
        "max_points_total": MAX_POINTS,
        "runs_per_backend": RUNS,
        "warmups_per_backend": 1,
        "numpy_median_ms": medians["numpy"] * 1000.0,
        "rust_median_ms": medians["rust"] * 1000.0,
        "numpy_p95_ms": float(np.percentile(samples["numpy"], 95) * 1000.0),
        "rust_p95_ms": float(np.percentile(samples["rust"], 95) * 1000.0),
        "speedup": medians["numpy"] / medians["rust"],
        "exact_points_and_metadata": True,
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "limitations": [
            "Different source objects stress per-view voxel sampling, not pairwise registration or physical scan accuracy."
        ],
    }
    output = ROOT / "docs/superpowers/evidence/multiscan-voxel-real-fixtures-2026-12-01.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    main()
