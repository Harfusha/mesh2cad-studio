"""Compare exact point-to-mesh distance batches in isolated processes."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--inside', action='store_true')
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--batches', type=int, nargs='+', default=[8192, 1024, 256])
    args = parser.parse_args()
    if not 1 <= args.samples <= 7 or not args.batches or any(n < 1 or n > 8192 for n in args.batches) or len(set(args.batches)) != len(args.batches):
        parser.error('samples must be 1..7 and batch sizes unique in 1..8192')
    root = Path(__file__).resolve().parents[1]
    child = r'''
import ctypes,hashlib,json,sys,time
import numpy as np,trimesh
from scan2cad_recovery.metrology_benchmark import compute_point_to_mesh_distance
class Counters(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
mesh=trimesh.creation.icosphere(subdivisions=3,radius=1)
rng=np.random.default_rng(42); points=rng.normal(size=(3986,3)); points/=np.linalg.norm(points,axis=1)[:,None]
points*=0.1 if sys.argv[2]=='inside' else rng.uniform(.98,1.02,size=(len(points),1))
start=time.perf_counter(); result=compute_point_to_mesh_distance(points,mesh,batch_size=int(sys.argv[1])); elapsed=(time.perf_counter()-start)*1000
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':hashlib.sha256(result.tobytes()).hexdigest(),'points':len(points),'faces':len(mesh.faces)}))
'''
    observations: dict[str, list[dict[str, Any]]] = {str(size): [] for size in args.batches}
    expected: str | None = None
    env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
    with tempfile.TemporaryDirectory(prefix='scan2cad-mesh-distance-') as temp:
        for iteration in range(args.samples):
            sizes = args.batches if iteration % 2 == 0 else reversed(args.batches)
            for size in sizes:
                run = subprocess.run([sys.executable, '-c', child, str(size), 'inside' if args.inside else 'surface'],
                                     cwd=temp, env=env, capture_output=True, text=True, check=True)
                value = json.loads(run.stdout.splitlines()[-1])
                if expected is not None:
                    assert expected == value['sha256']
                expected = value['sha256']
                observations[str(size)].append(value)
    print(json.dumps({'inside': args.inside, 'parity': True, 'sha256': expected, 'observations': observations,
                      'median_ms': {k: statistics.median(v['ms'] for v in rows) for k, rows in observations.items()},
                      'median_peak_working_set_bytes': {k: statistics.median(v['peak_working_set_bytes'] for v in rows) for k, rows in observations.items()}}, indent=2))


if __name__ == '__main__':
    main()
