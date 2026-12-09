"""Compare Rust and NumPy planar boundary paths at the native size cap."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from scripts.wheel_package_members import wheel_package_member
else:
    from wheel_package_members import wheel_package_member


def main() -> None:
    wheel = Path(sys.argv[1]).resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r'''
import ctypes,hashlib,inspect,json,sys,time
from pathlib import Path
import numpy as np
from scan2cad_recovery import planar_patches,rust_geometry
class Counters(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[(n,ctypes.c_size_t) for n in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess; current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo; query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]; query.restype=ctypes.c_int
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust unavailable')
source=inspect.getsource(planar_patches._boundary_loops); before='1 <= len(faces) < 128'; after='1 <= len(faces) <= 250_000'
if source.count(after)!=1: raise RuntimeError('threshold source changed')
namespace=dict(vars(planar_patches)); exec(compile(source,planar_patches.__file__,'exec'),namespace)
if sys.argv[2]=='baseline': rust_geometry.rust_library_loaded=lambda: False
kernel=rust_geometry.feature_edge_groups_rust; calls=[]
def observed(faces):
    result=kernel(faces); calls.append(result is not None); return result
rust_geometry.feature_edge_groups_rust=observed
n=250000; ring=np.arange(1,n+1,dtype=np.int64); faces=np.column_stack((np.zeros(n,dtype=np.int64),ring,np.roll(ring,-1)))
start=time.perf_counter(); value=namespace['_boundary_loops'](faces); elapsed=(time.perf_counter()-start)*1000
if value is None or len(value)!=1 or len(value[0])!=n: raise RuntimeError('boundary output wrong')
if (sys.argv[2]=='candidate' and calls!=[True]) or (sys.argv[2]=='baseline' and calls): raise RuntimeError('native dispatch wrong')
digest=hashlib.sha256(json.dumps(value,separators=(',',':')).encode()).hexdigest()
c=Counters(); c.cb=ctypes.sizeof(c)
if not query(current(),ctypes.byref(c),c.cb): raise OSError('GetProcessMemoryInfo failed')
print(json.dumps({'ms':elapsed,'peak_working_set_bytes':c.PeakWorkingSetSize,'sha256':digest,'native_calls':len(calls)}))
'''
    with tempfile.TemporaryDirectory(prefix='scan2cad-planar-edge-cap-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        result = {}
        for mode in ('baseline', 'candidate'):
            run = subprocess.run([sys.executable, '-c', child, str(dll), mode], cwd=temp,
                                 env=env, capture_output=True, text=True, check=True)
            result[mode] = json.loads(run.stdout.splitlines()[-1])
        assert result['baseline']['sha256'] == result['candidate']['sha256']
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
