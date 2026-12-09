"""Compare small patch vertex uniqueness in complete planar grouping."""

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
    parser.add_argument('--fixture', choices=('bunny', 'fandisk'), default='fandisk')
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r"""
import hashlib,inspect,json,statistics,sys,time
from pathlib import Path
import numpy as np,trimesh
from scan2cad_recovery import planar_patches,rust_geometry
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust unavailable')
code=inspect.getsource(planar_patches.group_coplanar_triangle_patches)
old='        used_vertices = np.unique(patch_faces)'
new='''        if len(patch_faces) <= 32:
            used_vertices = np.asarray(sorted(set(patch_faces.ravel().tolist())), dtype=np.int64)
        else:
            used_vertices = np.unique(patch_faces)'''
if code.count(old)!=1: raise RuntimeError('vertex source changed')
namespace=dict(vars(planar_patches)); exec(compile(code.replace(old,new),planar_patches.__file__,'exec'),namespace)
baseline=planar_patches.group_coplanar_triangle_patches; candidate=namespace['group_coplanar_triangle_patches']
mesh=trimesh.load(sys.argv[2],file_type='ply',force='mesh',process=True)
samples={'baseline':[],'candidate':[]}; expected=None
for iteration in range(7):
    for mode in (('baseline','candidate') if iteration%2==0 else ('candidate','baseline')):
        start=time.perf_counter(); value=(baseline if mode=='baseline' else candidate)(np.asarray(mesh.vertices),np.asarray(mesh.faces),tolerance=1e-5); samples[mode].append((time.perf_counter()-start)*1000)
        encoded=json.dumps(value,sort_keys=True).encode()
        if expected is not None and encoded!=expected: raise RuntimeError('grouping mismatch')
        expected=encoded
print(json.dumps({'faces':len(mesh.faces),'patches':len(value),'sha256':hashlib.sha256(expected).hexdigest(),'parity':True,'samples_ms':samples,'median_ms':{k:statistics.median(v) for k,v in samples.items()}}))
"""
    with tempfile.TemporaryDirectory(prefix='scan2cad-planar-vertices-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        run = subprocess.run([sys.executable, '-c', child, str(dll), str(root / 'fixtures/real_scans' / f'{args.fixture}.ply')], cwd=temp,
                             env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
    result['fixture'] = args.fixture
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
