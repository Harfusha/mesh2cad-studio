"""Compare cold-process heatmap export and peak Windows working set."""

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
    parser.add_argument('--points', type=int, default=500_000)
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--chunk-join', action='store_true')
    args = parser.parse_args()
    if not 100 <= args.points <= 500_000 or not 1 <= args.samples <= 10:
        parser.error('points must be 100..500000 and samples 1..10')
    root = Path(__file__).resolve().parents[1]
    child = r"""
import ctypes, hashlib, inspect, json, sys, time
from pathlib import Path
import numpy as np
from scan2cad_recovery import heatmap_generator
class Counters(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(name,ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
def memory():
    counters=Counters(); counters.cb=ctypes.sizeof(counters)
    if not query(current(),ctypes.byref(counters),counters.cb): raise OSError('GetProcessMemoryInfo failed')
    return counters.PeakWorkingSetSize
source=inspect.getsource(heatmap_generator.HeatmapGenerator.generate_heatmap)
new='''            for start in range(0, n, 4096):
                point_rows = pts[start : start + 4096].tolist()
                color_rows = colors[start : start + 4096].tolist()
                for (x, y, z), (r, g, b, _alpha) in zip(point_rows, color_rows):
                    lines.append(f"{x:.4f} {y:.4f} {z:.4f} {r} {g} {b}")'''
old='''            for i in range(n):
                lines.append(
                    f"{pts[i, 0]:.4f} {pts[i, 1]:.4f} {pts[i, 2]:.4f} "
                    f"{colors[i, 0]} {colors[i, 1]} {colors[i, 2]}"
                )'''
generator=heatmap_generator.HeatmapGenerator()
join='''            for start in range(0, n, 4096):
                point_rows = pts[start : start + 4096].tolist()
                color_rows = colors[start : start + 4096].tolist()
                lines.append("\\n".join(
                    f"{x:.4f} {y:.4f} {z:.4f} {r} {g} {b}"
                    for (x, y, z), (r, g, b, _alpha) in zip(point_rows, color_rows)
                ))'''
if source.count(join)!=1: raise RuntimeError('heatmap export branch missing')
if sys.argv[1]=='baseline':
    namespace=dict(vars(heatmap_generator)); exec(compile('if True:\n'+source.replace(join,new if sys.argv[4]=='chunk-join' else old),heatmap_generator.__file__,'exec'),namespace)
    run=lambda points,ref,path: namespace['generate_heatmap'](generator,points,ref,path)
else: run=generator.generate_heatmap
points=np.random.default_rng(42).normal(size=(int(sys.argv[2]),3))
reference=points[::1000]
path=Path(sys.argv[3]); start=time.perf_counter(); result=run(points,reference,path); elapsed=(time.perf_counter()-start)*1000
with path.open('rb') as handle: digest=hashlib.file_digest(handle,'sha256').hexdigest()
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':memory(),'sha256':digest,'point_count':result['point_count']}))
"""
    observations: dict[str, list[dict[str, Any]]] = {'baseline': [], 'candidate': []}
    expected: str | None = None
    env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
    with tempfile.TemporaryDirectory(prefix='scan2cad-heatmap-memory-') as temp:
        for iteration in range(args.samples):
            for mode in (('baseline', 'candidate') if iteration % 2 == 0 else ('candidate', 'baseline')):
                path = Path(temp) / f'{mode}-{iteration}.ply'
                run = subprocess.run([sys.executable, '-c', child, mode, str(args.points), str(path), 'chunk-join' if args.chunk_join else 'rows'], cwd=temp,
                                     env=env, capture_output=True, text=True, check=True)
                item = json.loads(run.stdout.splitlines()[-1])
                assert item['point_count'] == args.points
                if expected is not None:
                    assert item['sha256'] == expected
                expected = item['sha256']
                observations[mode].append(item)
                path.unlink()
    print(json.dumps({'points': args.points, 'optimization': 'chunk-join' if args.chunk_join else 'rows', 'parity': True, 'ply_sha256': expected,
                      'observations': observations,
                      'median_ms': {k: statistics.median(x['ms'] for x in v) for k, v in observations.items()},
                      'median_peak_working_set_bytes': {k: statistics.median(x['peak_working_set_bytes'] for x in v) for k, v in observations.items()}}, indent=2))


if __name__ == '__main__':
    main()
