"""Measure individual real-mesh planar boundary calls with exact parity."""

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
import inspect,json,statistics,sys,time
from pathlib import Path
import numpy as np,trimesh
from scan2cad_recovery import planar_patches,rust_geometry
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust unavailable')
candidate=planar_patches._boundary_loops
source=inspect.getsource(candidate); current='1 <= len(faces) <= 250_000'; previous='1 <= len(faces) < 128'
if source.count(current)!=1: raise RuntimeError('unexpected source')
namespace=dict(vars(planar_patches)); exec(compile(source.replace(current,previous),planar_patches.__file__,'exec'),namespace); baseline=namespace['_boundary_loops']
mesh=trimesh.load(sys.argv[2],file_type='ply',force='mesh',process=True); groups=[]
def capture(faces):
    if len(faces)>=128: groups.append(faces.copy())
    return candidate(faces)
planar_patches._boundary_loops=capture
patches=planar_patches.group_coplanar_triangle_patches(np.asarray(mesh.vertices),np.asarray(mesh.faces),tolerance=1e-5)
planar_patches._boundary_loops=candidate
if not groups: raise RuntimeError('no large groups')
output=[]
for faces in groups:
    values={'baseline':[],'candidate':[]}; expected=None
    for iteration in range(31):
        for mode in (('baseline','candidate') if iteration%2==0 else ('candidate','baseline')):
            start=time.perf_counter(); result=(baseline if mode=='baseline' else candidate)(faces); values[mode].append((time.perf_counter()-start)*1000)
            if expected is not None and result!=expected: raise RuntimeError('boundary mismatch')
            expected=result
    output.append({'faces':len(faces),'median_ms':{k:statistics.median(v) for k,v in values.items()},'samples_ms':values})
print(json.dumps({'patches':len(patches),'groups':output,'parity':True}))
'''
    with tempfile.TemporaryDirectory(prefix='scan2cad-planar-threshold-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        run = subprocess.run([sys.executable, '-c', child, str(dll), str(root / 'fixtures/real_scans/fandisk.ply')], cwd=temp,
                             env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
