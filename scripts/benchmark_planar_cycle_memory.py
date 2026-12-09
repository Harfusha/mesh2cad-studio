"""Compare cold-process boundary latency and Windows peak working set."""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING or __package__:
    from scripts.wheel_package_members import wheel_package_member
else:
    from wheel_package_members import wheel_package_member


def main() -> None:
    wheel = Path(sys.argv[1]).resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r'''
import ctypes, hashlib, inspect, json, sys, time
from pathlib import Path
import numpy as np
from scan2cad_recovery import planar_patches, rust_geometry
class Counters(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust unavailable')
source=inspect.getsource(planar_patches._boundary_loops)
start=source.index('    loops: list[list[int]] = []'); end=source.index('    return loops',start)
old="""    remaining = {tuple(map(int, edge)) for edge in boundary}
    loops = []
    starts = iter(sorted(adjacency))
    while remaining:
        start = next(starts)
        while not any(tuple(sorted((start, neighbor))) in remaining for neighbor in adjacency[start]):
            start = next(starts)
        loop = [start]
        seen = {start}
        previous = None
        current = start
        while True:
            candidates = sorted(neighbor for neighbor in adjacency[current]
                                if tuple(sorted((current, neighbor))) in remaining and neighbor != previous)
            if not candidates:
                return None
            following = candidates[0]
            remaining.remove(tuple(sorted((current, following))))
            if following == start:
                break
            if following in seen:
                return None
            loop.append(following)
            seen.add(following)
            previous, current = current, following
        if len(loop) < 3:
            return None
        loops.append(loop)
"""
namespace=dict(vars(planar_patches)); exec(compile(source[:start]+old+source[end:],planar_patches.__file__,'exec'),namespace)
run=namespace['_boundary_loops'] if sys.argv[2]=='baseline' else planar_patches._boundary_loops
kernel=rust_geometry.feature_edge_groups_rust; calls=[]
def observed(faces):
    result=kernel(faces); calls.append(result is not None); return result
rust_geometry.feature_edge_groups_rust=observed
n=250000; ring=np.arange(1,n+1,dtype=np.int64); faces=np.column_stack((np.zeros(n,dtype=np.int64),ring,np.roll(ring,-1)))
start=time.perf_counter(); loops=run(faces); elapsed=(time.perf_counter()-start)*1000
if loops is None or len(loops)!=1 or len(loops[0])!=n or calls!=[True]: raise RuntimeError('invalid boundary or Rust dispatch')
digest=hashlib.sha256(json.dumps(loops,separators=(',',':')).encode()).hexdigest()
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':digest}))
'''
    observations: dict[str, list[dict[str, Any]]] = {"baseline": [], "candidate": []}
    with tempfile.TemporaryDirectory(prefix="scan2cad-cycle-memory-") as temp:
        dll = Path(temp) / "geometry.dll"
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, "scan2cad_recovery/scan2cad_geometry_core.dll")))
        env = {**os.environ, "PYTHONPATH": str(root), "CUDA_VISIBLE_DEVICES": "-1"}
        for iteration in range(3):
            for mode in (("baseline", "candidate") if iteration % 2 == 0 else ("candidate", "baseline")):
                run = subprocess.run([sys.executable, "-c", child, str(dll), mode], cwd=temp,
                                     env=env, capture_output=True, text=True, check=True)
                observations[mode].append(json.loads(run.stdout.splitlines()[-1]))
        if len({item["sha256"] for group in observations.values() for item in group}) != 1:
            raise AssertionError("boundary mismatch")
        result = {"faces": 250_000, "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                  "source_sha256": hashlib.sha256((root / "scan2cad_recovery/planar_patches.py").read_bytes()).hexdigest(),
                  "observations": observations,
                  "median_ms": {k: statistics.median(v["ms"] for v in group) for k, group in observations.items()},
                  "median_peak_bytes": {k: statistics.median(v["peak_working_set_bytes"] for v in group)
                                        for k, group in observations.items()}}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
