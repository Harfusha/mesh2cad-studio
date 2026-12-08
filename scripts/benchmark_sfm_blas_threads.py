"""Compare SfM under explicit OpenBLAS thread requests in fresh processes."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    child = r'''
import json,runpy,sys,time
import cv2,numpy as np
from scan2cad_recovery.adaptive.photogrammetry import PhotogrammetryEngine
images,k=runpy.run_path('tests/test_w2_reconstruction_algorithms.py')['_render_textured_plane_views']()
cv2.setRNGSeed(20261203); engine=PhotogrammetryEngine(); engine._ensure_detectors()
if engine._sift.getNFeatures()!=2000: raise RuntimeError('unexpected detector')
start=time.perf_counter(); result=engine.reconstruct_unposed_multiview(images,k,min_inliers=10); elapsed=(time.perf_counter()-start)*1000
if not result.diagnostics.get('bundle_adjusted'): raise RuntimeError(str(result.diagnostics))
np.savez(sys.argv[1],points=result.points_3d,confidence=result.confidence,
         rotations=np.array([p.r_mat for p in result.camera_poses]),translations=np.array([p.t_vec for p in result.camera_poses]))
print(json.dumps({'elapsed_ms':elapsed,'status':result.status,'diagnostics':result.diagnostics}))
'''
    samples: dict[str, list[dict[str, Any]]] = {str(n): [] for n in (1, 2, 4)}
    expected_arrays = None
    expected_diagnostics = None
    with tempfile.TemporaryDirectory(prefix="scan2cad-sfm-threads-") as temp:
        for iteration in range(2):
            for count in ((1, 2, 4) if iteration == 0 else (4, 2, 1)):
                path = Path(temp) / f"result-{iteration}-{count}.npz"
                env = {**os.environ, "OPENBLAS_NUM_THREADS": str(count), "OMP_NUM_THREADS": str(count), "CUDA_VISIBLE_DEVICES": "-1"}
                run = subprocess.run([sys.executable, "-c", child, str(path)], cwd=root, env=env,
                                     capture_output=True, text=True, check=True)
                item = json.loads(run.stdout.splitlines()[-1])
                with np.load(path, allow_pickle=False) as arrays:
                    current = {key: arrays[key].copy() for key in arrays.files}
                if expected_arrays is None:
                    expected_arrays, expected_diagnostics = current, item["diagnostics"]
                item["exact_arrays"] = all(np.array_equal(current[key].view(np.uint8), expected_arrays[key].view(np.uint8)) for key in current)
                item["exact_diagnostics"] = item["diagnostics"] == expected_diagnostics
                item["point_max_abs_difference"] = float(np.max(np.abs(current["points"].astype(np.float64) - expected_arrays["points"].astype(np.float64))))
                samples[str(count)].append(item)
    payload = {"requested_threads": [1, 2, 4], "samples": samples,
               "median_ms": {name: statistics.median(item["elapsed_ms"] for item in values) for name, values in samples.items()},
               "note": "OpenBLAS/OMP environment requests; actual worker counts not measured. Synthetic images, two samples per request."}
    (root / "docs/superpowers/evidence/sfm-blas-threads-screen-2026-12-01.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"median_ms": payload["median_ms"], "parity": {name: [(item["exact_arrays"], item["exact_diagnostics"], item["point_max_abs_difference"]) for item in values] for name, values in samples.items()}}))


if __name__ == "__main__":
    main()
