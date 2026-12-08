"""Measure whole-process peak memory for CPU hull projection prototypes."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    child = r"""
import ctypes, hashlib, json, sys, time
import numpy as np
from scan2cad_recovery.adaptive import photogrammetry as module
from scripts.screen_hull_conditional_projection import build_candidate
class Counters(ctypes.Structure):
 _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
module._compute_visual_hull_cuda=lambda *args: None
camera=module.CameraParameters(k_matrix=np.array([[80.,0,64],[0,80.,64],[0,0,1.]]),dist_coeffs=np.array([.03,-.01,.001,-.002,.005]),r_mat=np.eye(3),t_vec=np.array([[0.],[0.],[float(sys.argv[2])]]),image_size=(128,128))
mask=np.full((128,128),255,dtype=np.uint8)
method=module.PhotogrammetryEngine.compute_visual_hull if sys.argv[1]=='original' else build_candidate()
start=time.perf_counter(); result=method(module.PhotogrammetryEngine(),[mask]*4,[camera]*4,((-60,-60,-60),(60,60,60)),voxel_resolution_mm=2.,max_grid_voxels=400000); elapsed=(time.perf_counter()-start)*1000
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':hashlib.sha256(result.tobytes()).hexdigest()}))
"""
    env = {
        **os.environ,
        "PYTHONPATH": str(root),
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "CUDA_VISIBLE_DEVICES": "-1",
    }
    result = {}
    for depth in (20, 150):
        samples: dict[str, list[dict[str, Any]]] = {"original": [], "candidate": []}
        for i in range(3):
            for label in (
                ("original", "candidate") if i % 2 == 0 else ("candidate", "original")
            ):
                process = subprocess.run(
                    [sys.executable, "-c", child, label, str(depth)],
                    cwd=root,
                    env=env,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                samples[label].append(json.loads(process.stdout))
        hashes = {sample["sha256"] for group in samples.values() for sample in group}
        assert len(hashes) == 1
        result[str(depth)] = {
            "samples": samples,
            "median_ms": {
                key: statistics.median(x["ms"] for x in group)
                for key, group in samples.items()
            },
            "median_peak_mib": {
                key: statistics.median(x["peak_working_set_bytes"] for x in group)
                / 2**20
                for key, group in samples.items()
            },
        }
    Path("docs/superpowers/evidence/hull-projection-memory-2026-12-01.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
