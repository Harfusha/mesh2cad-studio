"""Screen Rust edge grouping for larger connected planar patches."""

from __future__ import annotations

import argparse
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
    parser = argparse.ArgumentParser()
    parser.add_argument('wheel', type=Path)
    parser.add_argument('--fixture', choices=('fandisk',))
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r'''
import hashlib,inspect,json,statistics,sys,time
from pathlib import Path
import numpy as np,trimesh
from scan2cad_recovery import planar_patches,rust_geometry
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust DLL unavailable')
kernel=rust_geometry.feature_edge_groups_rust; calls=[]
def observed(faces):
    result=kernel(faces); calls.append((len(faces),result is not None)); return result
rust_geometry.feature_edge_groups_rust=observed
source=inspect.getsource(planar_patches._boundary_loops); before='1 <= len(faces) < 128'; after='1 <= len(faces) <= 250_000'
if source.count(after)!=1: raise RuntimeError('boundary threshold mismatch')
namespace=dict(vars(planar_patches)); exec(compile(source.replace(after,before),planar_patches.__file__,'exec'),namespace)
original=namespace['_boundary_loops']; candidate=planar_patches._boundary_loops; samples={}
for n in ((0,) if sys.argv[2] else (128,2000,10000)):
    if sys.argv[2]:
        mesh=trimesh.load(sys.argv[2],file_type='ply',force='mesh',process=True); vertices=np.asarray(mesh.vertices); faces=np.asarray(mesh.faces)
    else:
        angles=np.arange(n)*2*np.pi/n; vertices=np.vstack(([0.,0.,0.],np.column_stack((np.cos(angles),np.sin(angles),np.zeros(n)))))
        ring=np.arange(1,n+1); faces=np.column_stack((np.zeros(n,dtype=np.int64),ring,np.roll(ring,-1)))
    times={'baseline':[],'candidate':[]}; expected=None
    for iteration in range(5):
        for mode in (('baseline','candidate') if iteration%2==0 else ('candidate','baseline')):
            planar_patches._boundary_loops=original if mode=='baseline' else candidate
            start=time.perf_counter(); result=planar_patches.group_coplanar_triangle_patches(vertices,faces,tolerance=1e-5); times[mode].append((time.perf_counter()-start)*1000)
            data=json.dumps(result,sort_keys=True).encode()
            if expected is not None and data!=expected: raise RuntimeError('grouping mismatch')
            expected=data
    if not any((size>=128 if sys.argv[2] else size==n) and ok for size,ok in calls): raise RuntimeError('native boundary call missing')
    samples['fixture' if sys.argv[2] else str(n)]={'median_ms':{k:statistics.median(v) for k,v in times.items()},'samples_ms':times,'sha256':hashlib.sha256(expected).hexdigest(),'parity':True,'patches':len(result),'large_native_calls':sum(size>=128 and ok for size,ok in calls),'largest_native_faces':max((size for size,ok in calls if ok),default=0)}
print(json.dumps(samples))
'''
    with tempfile.TemporaryDirectory(prefix='scan2cad-planar-large-native-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        fixture = str(root / 'fixtures/real_scans' / f'{args.fixture}.ply') if args.fixture else ''
        run = subprocess.run([sys.executable, '-c', child, str(dll), fixture], cwd=temp, env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
