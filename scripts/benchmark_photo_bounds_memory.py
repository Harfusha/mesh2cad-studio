"""Measure photo bounds time and peak working set in fresh processes."""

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
    child = r'''
import ctypes,hashlib,json,sys,time
import numpy as np
from scripts.screen_photo_scan_bounds import stacked,reduced
class Counters(ctypes.Structure):
 _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
rng=np.random.default_rng(20261203); arrays=[rng.normal(size=(250000,3)).astype(np.float32) for _ in range(4)]
start=time.perf_counter(); result=(stacked if sys.argv[1]=='stacked' else reduced)(arrays); elapsed=(time.perf_counter()-start)*1000
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':hashlib.sha256(b''.join(a.tobytes() for a in result)).hexdigest()}))
'''
    samples: dict[str, list[dict[str, Any]]] = {"stacked": [], "reduced": []}
    env = {**os.environ, "PYTHONPATH": str(root), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "CUDA_VISIBLE_DEVICES": "-1"}
    for iteration in range(3):
        for mode in (("stacked", "reduced") if iteration % 2 == 0 else ("reduced", "stacked")):
            run = subprocess.run([sys.executable, "-c", child, mode], cwd=root, env=env,
                                 capture_output=True, text=True, check=True)
            samples[mode].append(json.loads(run.stdout.splitlines()[-1]))
    if len({item["sha256"] for group in samples.values() for item in group}) != 1:
        raise AssertionError("Bounds differ")
    payload = {"points": 1_000_000, "samples": samples,
               "median_ms": {name: statistics.median(item["ms"] for item in values) for name, values in samples.items()},
               "median_peak_bytes": {name: statistics.median(item["peak_working_set_bytes"] for item in values) for name, values in samples.items()},
               "note": "Whole-process peak includes imports and input construction."}
    (root / "docs/superpowers/evidence/photo-scan-bounds-memory-2026-12-01.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("median_ms", "median_peak_bytes")}))


if __name__ == "__main__":
    main()
