"""Compare dense and grouped finite differences in isolated Windows processes."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--points", type=int, default=500)
    parser.add_argument("--observations", type=int, default=4000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.points <= 500 or not 1 <= args.observations <= 4000 or not 1 <= args.repeats <= 3:
        parser.error("allowed limits: points 1..500, observations 1..4000, repeats 1..3")
    root = Path(__file__).resolve().parents[1]
    child = r'''
import ctypes,hashlib,json,sys,time
import numpy as np
from scipy.optimize._numdiff import approx_derivative
from scan2cad_recovery.adaptive.photogrammetry import _grouped_bundle_jacobian
class Counters(ctypes.Structure):
 _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
n=int(sys.argv[2]); m=int(sys.argv[3]); free=5; rng=np.random.default_rng(20261203)
slots=rng.integers(-1,free,size=m,dtype=np.int64); landmarks=rng.integers(0,n,size=m,dtype=np.int64)
slots[1]=slots[0]; landmarks[1]=landmarks[0]
x=rng.normal(size=free*6+n*3); x[::17]=0.; calls=0
def residual(value):
 global calls
 calls+=1; cameras=value[:free*6].reshape(free,6); p=value[free*6:].reshape(n,3)[landmarks]; c=np.zeros((m,6)); selected=slots>=0; c[selected]=cameras[slots[selected]]
 return np.column_stack((np.sin(p[:,0])+c[:,0]+np.sin(c[:,2])*p[:,1],p[:,2]+np.cos(c[:,3])+c[:,5]*np.cos(p[:,1]))).ravel()
start=time.perf_counter()
j=approx_derivative(residual,x,method='2-point') if sys.argv[1]=='dense' else _grouped_bundle_jacobian(residual,x,slots,landmarks,free)
elapsed=(time.perf_counter()-start)*1000
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
if not j.flags.f_contiguous: raise RuntimeError('unexpected Jacobian layout')
digest=hashlib.sha256(memoryview(j.T)).hexdigest()
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':digest,'residual_calls':calls,'shape':list(j.shape)}))
'''
    samples: dict[str, list[dict[str, Any]]] = {"dense": [], "grouped": []}
    env = {**os.environ, "PYTHONPATH": str(root), "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "CUDA_VISIBLE_DEVICES": "-1"}
    for iteration in range(args.repeats):
        for mode in (("dense", "grouped") if iteration % 2 == 0 else ("grouped", "dense")):
            run = subprocess.run([sys.executable, "-c", child, mode, str(args.points), str(args.observations)],
                                 cwd=root, env=env, capture_output=True, text=True, check=True)
            samples[mode].append(json.loads(run.stdout.splitlines()[-1]))
    if len({item["sha256"] for group in samples.values() for item in group}) != 1:
        raise AssertionError("Jacobians differ in bit pattern")
    payload = {"points": args.points, "observations": args.observations, "free_cameras": 5,
               "samples": samples,
               "median_ms": {name: statistics.median(item["ms"] for item in group) for name, group in samples.items()},
               "median_peak_bytes": {name: statistics.median(item["peak_working_set_bytes"] for item in group) for name, group in samples.items()},
               "note": "Synthetic dependency-local residual; peak is whole process, measured before hashing."}
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("points", "observations", "median_ms", "median_peak_bytes")}))


if __name__ == "__main__":
    main()
