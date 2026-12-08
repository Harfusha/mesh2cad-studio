"""Compare cold-process peak memory for array hash buffer candidates."""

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
import ctypes,json,sys,time
import numpy as np
from scan2cad_recovery.adaptive.contracts import sha256_of_array
from scripts.screen_array_hash_buffer import buffer_hash
class Counters(ctypes.Structure):
 _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
data=np.arange(12000000,dtype=np.float32).reshape(-1,3)
start=time.perf_counter(); result=(sha256_of_array if sys.argv[1]=='original' else buffer_hash)(data); elapsed=(time.perf_counter()-start)*1000
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':result}))
"""
    env = {**os.environ, "PYTHONPATH": str(root), "OPENBLAS_NUM_THREADS": "1"}
    samples: dict[str, list[dict[str, Any]]] = {"original": [], "buffer": []}
    for i in range(3):
        for label in ("original", "buffer") if i % 2 == 0 else ("buffer", "original"):
            process = subprocess.run(
                [sys.executable, "-c", child, label],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            samples[label].append(json.loads(process.stdout))
    assert len({x["sha256"] for group in samples.values() for x in group}) == 1
    result = {
        "samples": samples,
        "median_ms": {
            key: statistics.median(x["ms"] for x in group)
            for key, group in samples.items()
        },
        "median_peak_mib": {
            key: statistics.median(x["peak_working_set_bytes"] for x in group) / 2**20
            for key, group in samples.items()
        },
    }
    Path(
        "docs/superpowers/evidence/array-hash-buffer-memory-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
