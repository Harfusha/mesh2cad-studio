"""Screen the existing Rust component kernel for small planar subgraphs."""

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
    parser.add_argument('--minimum', type=int, default=2)
    parser.add_argument('--samples', type=int, default=5)
    parser.add_argument('--missing', action='store_true')
    args = parser.parse_args()
    if not 2 <= args.minimum <= 127 or not 1 <= args.samples <= 7:
        parser.error('minimum must be 2..127 and samples 1..7')
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r"""
import hashlib,inspect,json,statistics,sys,time
from pathlib import Path
import numpy as np,trimesh
from scan2cad_recovery import mesh_components,planar_patches,rust_geometry
rust_geometry._find_rust_library=lambda: Path(sys.argv[1]); rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust DLL unavailable')
if sys.argv[5]=='missing': rust_geometry._RUST_LIB=None; rust_geometry._get_rust_lib=lambda: None
mesh=trimesh.load(sys.argv[2],file_type='ply',force='mesh',process=True)
source=inspect.getsource(mesh_components.connected_face_components)
new='''    use_native = face_count >= 128 and len(pairs) >= 128
    if not use_native and 2 <= face_count < 128 and rust_geometry.rust_library_loaded():
        use_native = getattr(rust_geometry._get_rust_lib(), "s2c_rust_face_components", None) is not None
    if use_native:'''
old='''    if face_count >= 128 and len(pairs) >= 128:'''
if source.count(new)!=1: raise RuntimeError('small-graph branch missing')
namespace=dict(vars(mesh_components)); exec(compile(source.replace(new,old),mesh_components.__file__,'exec'),namespace)
original=namespace['connected_face_components']; production=mesh_components.connected_face_components
native_calls=[]; attempts=[]; kernel=rust_geometry.connected_face_components_fast
def observed_kernel(n,pairs):
    value=kernel(n,pairs)
    if n<128 and value is not None: native_calls.append((n,len(pairs)))
    return value
rust_geometry.connected_face_components_fast=observed_kernel
def candidate(n,pairs):
    if int(sys.argv[3])<=n<128 and len(pairs):
        attempts.append((n,len(pairs)))
        return production(n,pairs)
    return original(n,pairs)
samples={'baseline':[],'candidate':[]}; expected=None
for iteration in range(int(sys.argv[4])):
    for mode in (('baseline','candidate') if iteration%2==0 else ('candidate','baseline')):
        planar_patches.connected_face_components=original if mode=='baseline' else candidate
        start=time.perf_counter(); result=planar_patches.group_coplanar_triangle_patches(np.asarray(mesh.vertices),np.asarray(mesh.faces),tolerance=1e-5); samples[mode].append((time.perf_counter()-start)*1000)
        encoded=json.dumps(result,sort_keys=True).encode()
        if expected is not None and expected!=encoded: raise RuntimeError('grouping mismatch')
        expected=encoded
if not attempts or (sys.argv[5]!='missing' and len(native_calls)!=len(attempts)) or (sys.argv[5]=='missing' and native_calls): raise RuntimeError('small-graph dispatch mismatch')
measured_native_calls=len(native_calls)
fuzz=0
if sys.argv[5]!='missing':
    rng=np.random.default_rng(20261202)
    for n in range(2,128):
        for _ in range(5):
            pairs=rng.integers(0,n,size=(int(rng.integers(1,2*n+1)),2),dtype=np.int64)
            expected_count,expected_labels=original(n,pairs)
            actual=rust_geometry.connected_face_components_fast(n,pairs)
            if actual is None or actual[0]!=expected_count: raise RuntimeError('native component count mismatch')
            np.testing.assert_array_equal(actual[1],expected_labels); fuzz+=1
print(json.dumps({'points':len(mesh.vertices),'faces':len(mesh.faces),'patches':len(result),'native_calls':measured_native_calls,'attempts':len(attempts),'fuzz_graphs':fuzz,'min_size':min(x[0] for x in attempts),'max_size':max(x[0] for x in attempts),'result_sha256':hashlib.sha256(expected).hexdigest(),'parity':True,'samples_ms':samples,'median_ms':{k:statistics.median(v) for k,v in samples.items()}}))
"""
    with tempfile.TemporaryDirectory(prefix='scan2cad-planar-native-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        run = subprocess.run([sys.executable, '-c', child, str(dll), str(root / 'fixtures/real_scans/fandisk.ply'), str(args.minimum), str(args.samples), 'missing' if args.missing else 'available'], cwd=temp, env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
