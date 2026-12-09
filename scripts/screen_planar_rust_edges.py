"""Screen the existing Rust edge grouping kernel for planar boundaries."""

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
    parser.add_argument('--missing', action='store_true')
    parser.add_argument('--fixture', choices=('bunny', 'fandisk'), default='fandisk')
    parser.add_argument('--samples', type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.samples <= 7:
        parser.error('samples must be 1..7')
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r"""
import hashlib,inspect,json,statistics,sys,time
from pathlib import Path
import numpy as np,trimesh
from scan2cad_recovery import planar_patches,rust_geometry
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust DLL unavailable')
if sys.argv[3]=='missing': rust_geometry._RUST_LIB=None; rust_geometry._get_rust_lib=lambda: None
kernel=rust_geometry.feature_edge_groups_rust; calls=[]
def observed(faces):
    result=kernel(faces); calls.append(result is not None); return result
source=inspect.getsource(planar_patches._boundary_loops)
old='''    edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    edges.sort(axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    if np.any(counts > 2):
        return None
    boundary = unique[counts == 1]'''
new='''    groups = None
    if (1 <= len(faces) <= 250_000 and faces.dtype == np.int64 and rust_geometry.rust_library_loaded()
            and getattr(rust_geometry._get_rust_lib(), "s2c_rust_feature_edge_groups", None) is not None):
        groups = rust_geometry.feature_edge_groups_rust(faces)
    if groups is None:
        edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        edges.sort(axis=1)
        unique, counts = np.unique(edges, axis=0, return_counts=True)
        if np.any(counts > 2):
            return None
        boundary = unique[counts == 1]
    else:
        if np.any(groups[:, 4] > 2):
            return None
        boundary = groups[groups[:, 4] == 1, :2]
        boundary = boundary[np.lexsort((boundary[:, 1], boundary[:, 0]))]'''
if source.count(new)!=1: raise RuntimeError('unexpected planar boundary source')
namespace=dict(vars(planar_patches))
exec(compile(source.replace(new,old),planar_patches.__file__,'exec'),namespace)
baseline=namespace['_boundary_loops']; candidate=planar_patches._boundary_loops
rust_geometry.feature_edge_groups_rust=observed
mesh=trimesh.load(sys.argv[2],file_type='ply',force='mesh',process=True)
samples={'baseline':[],'candidate':[]}; expected=None
for iteration in range(int(sys.argv[4])):
    for mode in (('baseline','candidate') if iteration%2==0 else ('candidate','baseline')):
        planar_patches._boundary_loops=baseline if mode=='baseline' else candidate
        start=time.perf_counter(); result=planar_patches.group_coplanar_triangle_patches(np.asarray(mesh.vertices),np.asarray(mesh.faces),tolerance=1e-5); samples[mode].append((time.perf_counter()-start)*1000)
        encoded=json.dumps(result,sort_keys=True).encode()
        if expected is not None and expected!=encoded: raise RuntimeError('grouping mismatch')
        expected=encoded
if (sys.argv[3]=='missing' and calls) or (sys.argv[3]!='missing' and (not calls or not all(calls))): raise RuntimeError('native edge dispatch mismatch')
count_calls=len(calls); rng=np.random.default_rng(20261202)
for _ in range(1000):
    faces=rng.integers(-5,25,size=(int(rng.integers(1,128)),3),dtype=np.int64)
    if baseline(faces)!=candidate(faces): raise RuntimeError('boundary parity mismatch')
for n in (127,128,129,512,4096):
    for _ in range(4):
        faces=rng.integers(-5,n+5,size=(n,3),dtype=np.int64)
        if baseline(faces)!=candidate(faces): raise RuntimeError('large boundary parity mismatch')
print(json.dumps({'points':len(mesh.vertices),'faces':len(mesh.faces),'patches':len(result),'native_calls':count_calls,'fuzz_cases':1020,'result_sha256':hashlib.sha256(expected).hexdigest(),'parity':True,'samples_ms':samples,'median_ms':{k:statistics.median(v) for k,v in samples.items()}}))
"""
    with tempfile.TemporaryDirectory(prefix='scan2cad-planar-edges-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        run = subprocess.run([sys.executable, '-c', child, str(dll), str(root / 'fixtures/real_scans' / f'{args.fixture}.ply'), 'missing' if args.missing else 'available', str(args.samples)], cwd=temp,
                             env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
        result['fixture'] = args.fixture
        result['missing'] = args.missing
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
