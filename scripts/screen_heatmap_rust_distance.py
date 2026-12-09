"""Compare existing Rust-backed metrology against heatmap's trimesh distance."""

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
    parser.add_argument('--inside', action='store_true')
    parser.add_argument('--translated', action='store_true')
    parser.add_argument('--samples', type=int, default=3)
    args = parser.parse_args()
    if args.inside and args.translated:
        parser.error('choose --inside or --translated')
    if not 1 <= args.samples <= 7:
        parser.error('samples must be 1..7')
    wheel = args.wheel.resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    child = r'''
import hashlib,json,statistics,sys,time
import numpy as np,torch,trimesh
from scan2cad_recovery import rust_geometry
from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector
from scan2cad_recovery.heatmap_generator import _scalar_to_rgb
from scan2cad_recovery.metrology_benchmark import compute_point_to_mesh_distance
rust_geometry._find_rust_library=lambda: __import__('pathlib').Path(sys.argv[1])
rust_geometry._RUST_LIB=None
if rust_geometry._get_rust_lib() is None: raise RuntimeError('Rust DLL unavailable')
native=rust_geometry.point_triangle_minima_indexed_rust; native_calls=[]
def observe(*args):
    result=native(*args); native_calls.append(result); return result
rust_geometry.point_triangle_minima_indexed_rust=observe
mesh=trimesh.creation.icosphere(subdivisions=3,radius=1)
rng=np.random.default_rng(42); points=rng.normal(size=(3986,3)); points/=np.linalg.norm(points,axis=1)[:,None]
points*=0.1 if sys.argv[2]=='inside' else rng.uniform(.98,1.02,size=(len(points),1))
if sys.argv[2]=='translated':
    offset=np.array([1e9,-1e9,1e9]); mesh.apply_translation(offset); points+=offset
inspector=GPUMetrologyInspector(device=torch.device('cpu'))
samples={'trimesh':[],'rust':[]}; results={}
for iteration in range(int(sys.argv[3])):
    for mode in (('trimesh','rust') if iteration%2==0 else ('rust','trimesh')):
        start=time.perf_counter()
        if mode=='trimesh': value=compute_point_to_mesh_distance(points,mesh,batch_size=512)
        else: value=inspector.compute_deviation(points,mesh.vertices,mesh.faces)['distances']
        samples[mode].append((time.perf_counter()-start)*1000)
        if mode in results: np.testing.assert_array_equal(results[mode],value)
        results[mode]=value
if not native_calls or not all(native_calls): raise RuntimeError('native indexed dispatch absent')
a,b=results['trimesh'],results['rust']; delta=np.abs(a-b)
colors=lambda values: np.asarray([_scalar_to_rgb(float(v),float(values.min()),float(values.max()),0.05) for v in values],dtype=np.uint8)
color_mismatches=int(np.count_nonzero(np.any(colors(a)!=colors(b),axis=1)))
indices=np.flatnonzero((a!=b)&(a>0)&(b>a))
witness=None if not len(indices) else {'index':int(indices[0]),'tolerance':float(a[indices[0]]),'trimesh_in_tolerance':bool(a[indices[0]]<=a[indices[0]]),'rust_in_tolerance':bool(b[indices[0]]<=a[indices[0]])}
print(json.dumps({'points':len(points),'faces':len(mesh.faces),'max_abs_delta':float(delta.max()),'bit_exact':bool(np.array_equal(a,b)),'color_mismatches':color_mismatches,'threshold_witness':witness,'native_calls':len(native_calls),'samples_ms':samples,'median_ms':{k:statistics.median(v) for k,v in samples.items()},'trimesh_sha256':hashlib.sha256(a.tobytes()).hexdigest(),'rust_sha256':hashlib.sha256(b.tobytes()).hexdigest()}))
'''
    with tempfile.TemporaryDirectory(prefix='scan2cad-rust-heatmap-') as temp:
        dll = Path(temp) / 'scan2cad_geometry_core.dll'
        with zipfile.ZipFile(wheel) as archive:
            dll.write_bytes(archive.read(wheel_package_member(archive, 'scan2cad_recovery/scan2cad_geometry_core.dll')))
        env = {**os.environ, 'PYTHONPATH': str(root), 'CUDA_VISIBLE_DEVICES': '-1'}
        case = 'inside' if args.inside else 'translated' if args.translated else 'surface'
        run = subprocess.run([sys.executable, '-c', child, str(dll), case, str(args.samples)],
                             cwd=temp, env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
        result['dll_sha256'] = hashlib.sha256(dll.read_bytes()).hexdigest()
    result['inside'] = args.inside
    result['translated'] = args.translated
    result['wheel_sha256'] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
