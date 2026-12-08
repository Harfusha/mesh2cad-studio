"""Verify installed heatmap output against the original scalar implementation."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from pathlib import Path


def main() -> None:
    wheel = Path(sys.argv[1]).resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    with zipfile.ZipFile(wheel) as archive:
        assert archive.read('scan2cad_recovery/heatmap_generator.py') == (root / 'scan2cad_recovery/heatmap_generator.py').read_bytes()
        assert archive.read('scan2cad_recovery/planar_patches.py') == (root / 'scan2cad_recovery/planar_patches.py').read_bytes()
        assert archive.read('scan2cad_recovery/mesh_components.py') == (root / 'scan2cad_recovery/mesh_components.py').read_bytes()
        assert archive.read('scan2cad_recovery/photo_projection.py') == (root / 'scan2cad_recovery/photo_projection.py').read_bytes()
        assert archive.read('scan2cad_recovery/scan_cleaning.py') == (root / 'scan2cad_recovery/scan_cleaning.py').read_bytes()
    child = r"""
import hashlib,inspect,json,sys,warnings
from pathlib import Path
import numpy as np
from scan2cad_recovery import heatmap_generator,importers,mesh_components,photo_projection,planar_patches,rust_geometry,scan_cleaning
module=Path(heatmap_generator.__file__).resolve()
if not module.is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('not installed module')
code=inspect.getsource(heatmap_generator.HeatmapGenerator.generate_heatmap)
begin='        if n < 64:'; end='        # 4. Optional PLY export'
if code.count(begin)!=1 or code.count(end)!=1: raise RuntimeError('unexpected coloring implementation')
prefix,tail=code.split(begin,1); _,suffix=tail.split(end,1)
old='''        for i, val in enumerate(distances):
            r, g, b = _scalar_to_rgb(float(val), v_min, v_max, tol=self.tolerance_band_mm)
            colors[i, 0] = r
            colors[i, 1] = g
            colors[i, 2] = b'''
code=prefix+old+'\n\n'+end+suffix
begin='            for start in range(0, n, 4096):'; end='            out_p.write_text('
if code.count(begin)!=1 or code.count(end)!=1: raise RuntimeError('unexpected export implementation')
prefix,tail=code.split(begin,1); _,suffix=tail.split(end,1)
old='''            for i in range(n):
                lines.append(f"{pts[i, 0]:.4f} {pts[i, 1]:.4f} {pts[i, 2]:.4f} "
                             f"{colors[i, 0]} {colors[i, 1]} {colors[i, 2]}")
'''
namespace=dict(vars(heatmap_generator)); exec(compile('if True:\n'+prefix+old+end+suffix,heatmap_generator.__file__,'exec'),namespace)
baseline=namespace['generate_heatmap']; generator=heatmap_generator.HeatmapGenerator()
workspace=Path(sys.argv[2]); points=importers.load_scan(workspace/'bunny.ply','ply'); reference=points[::20]
old=baseline(generator,points,reference,workspace/'old.ply'); new=generator.generate_heatmap(points,reference,workspace/'new.ply')
for key in old:
    if key=='output_ply': continue
    if isinstance(old[key],np.ndarray): np.testing.assert_array_equal(old[key],new[key])
    elif old[key]!=new[key]: raise RuntimeError('result mismatch: '+key)
old_bytes=(workspace/'old.ply').read_bytes(); new_bytes=(workspace/'new.ply').read_bytes()
if old_bytes!=new_bytes: raise RuntimeError('PLY mismatch')
import scipy.spatial
value=np.float32(.05); distances=np.resize(np.array([np.nextafter(value,np.float32(-np.inf)),value,np.nextafter(value,np.float32(np.inf))],dtype=np.float32),90)
class Tree:
    def __init__(self, _points): pass
    def query(self, _points, *, k): return distances,np.zeros(len(distances),dtype=np.int64)
original_tree=scipy.spatial.cKDTree; scipy.spatial.cKDTree=Tree
try: injected=generator.generate_heatmap(np.zeros((90,3)),np.zeros((1,3)))
finally: scipy.spatial.cKDTree=original_tree
if injected['in_tolerance_percentage']!=33.33 or int(np.count_nonzero(injected['vertex_colors_rgb'][:,0]==30))!=30: raise RuntimeError('float32 tolerance mismatch')
large=np.tile([1e153,0.0,0.0],(1000,1)); large[::2]=0
rms=generator.generate_heatmap(large,np.zeros((1,3)))['rms_deviation_mm']
if not np.isfinite(rms) or not np.isclose(rms,1e153/np.sqrt(2.0)): raise RuntimeError('large finite RMS mismatch')
if not Path(planar_patches.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('planar module is not installed')
code=inspect.getsource(planar_patches._boundary_loops)
begin=code.index('    loops: list[list[int]] = []')
end=code.index('    return loops',begin)
old='''    remaining = {tuple(map(int, edge)) for edge in boundary}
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
                                if tuple(sorted((current, neighbor))) in remaining
                                and neighbor != previous)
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
'''
if '    visited: set[int] = set()' not in code: raise RuntimeError('installed planar optimization missing')
namespace=dict(vars(planar_patches)); exec(compile(code[:begin]+old+code[end:],planar_patches.__file__,'exec'),namespace)
original=planar_patches._boundary_loops; baseline=namespace['_boundary_loops']
side=32; vertices=np.asarray([(float(x),float(y),0.0) for y in range(side+1) for x in range(side+1)]); faces=[]
for y in range(side):
    for x in range(side):
        if 1<=x<side-1 and 1<=y<side-1 and x%3==1 and y%3==1: continue
        a=y*(side+1)+x; faces.extend(((a,a+1,a+side+2),(a,a+side+2,a+side+1)))
faces=np.asarray(faces,dtype=np.int64)
planar_patches._boundary_loops=baseline
try: old_patches=planar_patches.group_coplanar_triangle_patches(vertices,faces,tolerance=1e-8)
finally: planar_patches._boundary_loops=original
new_patches=planar_patches.group_coplanar_triangle_patches(vertices,faces,tolerance=1e-8)
if json.dumps(old_patches,sort_keys=True)!=json.dumps(new_patches,sort_keys=True) or len(new_patches)!=1 or len(new_patches[0]['boundary_loops'])!=101: raise RuntimeError('installed planar loop parity failed')
if not Path(mesh_components.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('component module is not installed')
lib=rust_geometry._get_rust_lib()
if lib is None or getattr(lib,'s2c_rust_face_components',None) is None: raise RuntimeError('installed component kernel missing')
if not Path(lib._name).resolve().is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('native library is not installed')
loaded=rust_geometry.rust_library_loaded; kernel=rust_geometry.connected_face_components_fast; calls=[]
def observed(n,pairs):
    result=kernel(n,pairs); calls.append(result is not None); return result
rust_geometry.connected_face_components_fast=observed
rng=np.random.default_rng(20261202)
try:
    for n in range(2,128):
        for _ in range(3):
            pairs=rng.integers(0,n,size=(int(rng.integers(1,2*n+1)),2),dtype=np.int64)
            rust_geometry.rust_library_loaded=lambda: False
            old_count,old_labels=mesh_components.connected_face_components(n,pairs)
            rust_geometry.rust_library_loaded=loaded
            new_count,new_labels=mesh_components.connected_face_components(n,pairs)
            if old_count!=new_count: raise RuntimeError('component count mismatch')
            np.testing.assert_array_equal(old_labels,new_labels)
finally: rust_geometry.rust_library_loaded=loaded; rust_geometry.connected_face_components_fast=kernel
if len(calls)!=378 or not all(calls): raise RuntimeError('installed small-graph kernel did not execute')
import trimesh
mesh=trimesh.load(workspace/'fandisk.ply',file_type='ply',force='mesh',process=True)
rust_geometry.rust_library_loaded=lambda: False
try: old_fandisk=planar_patches.group_coplanar_triangle_patches(np.asarray(mesh.vertices),np.asarray(mesh.faces),tolerance=1e-5)
finally: rust_geometry.rust_library_loaded=loaded
fandisk_calls=[]; edge_calls=[]; edge_kernel=rust_geometry.feature_edge_groups_rust
def observe_fandisk(n,pairs):
    result=kernel(n,pairs)
    if n<128: fandisk_calls.append(result is not None)
    return result
rust_geometry.connected_face_components_fast=observe_fandisk
def observe_edges(faces):
    result=edge_kernel(faces); edge_calls.append((len(faces),result is not None)); return result
rust_geometry.feature_edge_groups_rust=observe_edges
try: new_fandisk=planar_patches.group_coplanar_triangle_patches(np.asarray(mesh.vertices),np.asarray(mesh.faces),tolerance=1e-5)
finally: rust_geometry.connected_face_components_fast=kernel; rust_geometry.feature_edge_groups_rust=edge_kernel
if json.dumps(old_fandisk,sort_keys=True)!=json.dumps(new_fandisk,sort_keys=True) or not fandisk_calls or not all(fandisk_calls) or not edge_calls or not all(ok for _,ok in edge_calls) or not any(n>=128 for n,_ in edge_calls): raise RuntimeError(f'installed fandisk native parity failed: equal={json.dumps(old_fandisk,sort_keys=True)==json.dumps(new_fandisk,sort_keys=True)} components={len(fandisk_calls)} component_failures={fandisk_calls.count(False)} edge_calls={len(edge_calls)} edge_failures={sum(not ok for _,ok in edge_calls)} max_edge_faces={max((n for n,_ in edge_calls), default=0)}')
if not Path(photo_projection.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('photo projection module is not installed')
if not rust_geometry.triangle_visibility_batch_rust_available(): raise RuntimeError('installed photo batch export unavailable')
photo_projection._FACE_CHUNK_SIZE=2
offsets=np.array([[-.01,-.01,0],[.01,-.01,0],[0,.01,0]])
photo_vertices=np.vstack([(np.array([c*d,c*d,d])+offsets*d) for c in (.46,.50,.54) for d in (2.,4.)])
photo_faces=np.arange(18,dtype=np.int64).reshape(-1,3)
pose={'status':'READY_FOR_REVIEW','user_confirmed':True,'confidence':.9,'projection_matrix':[[1.,0.,0.,0.],[0.,1.,0.,0.],[0.,0.,1.,0.]],'rotation_world_to_camera':np.eye(3).tolist(),'translation_world_to_camera_mm':[0.,0.,0.]}
roi={'annotation_id':'installed','region_type':'fixture','polygon':[{'x':.4,'y':.4},{'x':.6,'y':.4},{'x':.6,'y':.6},{'x':.4,'y':.6}]}
def project(): return photo_projection.propose_photo_region_projection(photo_vertices,photo_faces,[roi],pose,image_width=1000,image_height=1000)
photo_projection.triangle_visibility_batch_rust_available=lambda: False
photo_old=project()
if photo_old['status']!='READY_FOR_REVIEW' or photo_old['regions'][0]['visible_face_indices']!=[0,2,4] or photo_old['regions'][0]['occluded_face_indices']!=[1,3,5]: raise RuntimeError('unexpected scalar photo result')
photo_projection.triangle_visibility_batch_rust_available=lambda: True
photo_native=photo_projection.classify_triangle_visibility_batch_rust; photo_calls=[]
def photo_observed(*args):
    photo_calls.append(len(args[0])); return photo_native(*args)
photo_projection.classify_triangle_visibility_batch_rust=photo_observed
if project()!=photo_old or photo_calls!=[2,2,2]: raise RuntimeError('installed photo batch parity failed')
photo_calls.clear()
def photo_fail_second(*args):
    photo_calls.append(len(args[0])); return None if len(photo_calls)==2 else photo_native(*args)
photo_projection.classify_triangle_visibility_batch_rust=photo_fail_second
if project()!=photo_old or photo_calls!=[2,2]: raise RuntimeError('installed photo fallback parity failed')
if not Path(scan_cleaning.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('cleaning module is not installed')
rot_source=inspect.getsource(scan_cleaning.propose_rotational_mesh)
guard='''        if not nearby and normals_safe:
            return []
'''
begin=rot_source.index('        expected_parts = np.asarray([tri, *(part for pattern in patterns for part in pattern)])')
end=rot_source.index('        groups = []',begin)
if rot_source.count(guard)!=1: raise RuntimeError('installed rotational guard missing')
rot_namespace=dict(vars(scan_cleaning)); exec(compile((rot_source[:begin]+rot_source[end:]).replace(guard,''),scan_cleaning.__file__,'exec'),rot_namespace)
rot_old=rot_namespace['propose_rotational_mesh']; rot_new=scan_cleaning.propose_rotational_mesh
rot_vertices=[]; rot_faces=[]
for height in (0.,4.):
    base=np.array([[2.,.3,height],[2.1,.4,height],[2.,.4,height+.1]])
    for sector in range(4):
        if height and sector==3: continue
        a=sector*np.pi/2; rotation=np.array([[np.cos(a),-np.sin(a),0],[np.sin(a),np.cos(a),0],[0,0,1]])
        rot_faces.append([len(rot_vertices),len(rot_vertices)+1,len(rot_vertices)+2]); rot_vertices.extend(base@rotation.T)
rot_vertices=np.asarray(rot_vertices); rot_faces=np.asarray(rot_faces)
rot_args={'axis_origin':[0,0,0],'axis_direction':[0,0,1],'tolerance':.01}
before=rot_old(rot_vertices,rot_faces,**rot_args); after=rot_new(rot_vertices,rot_faces,**rot_args)
if json.dumps(before,sort_keys=True,default=lambda x:x.tolist())!=json.dumps(after,sort_keys=True,default=lambda x:x.tolist()) or len(after['added_triangles'])!=1: raise RuntimeError('installed rotational repair parity failed')
extreme=np.array([[1e16,1e16,0],[1e16+2,1e16,0],[1e16,1e16+2,0]])
with warnings.catch_warnings(record=True) as caught, np.errstate(all='warn'):
    warnings.simplefilter('always'); rot_new(extreme,np.array([[0,1,2]]),**rot_args)
if len(caught)!=4 or any('invalid value encountered in divide' not in str(item.message) for item in caught): raise RuntimeError('installed rotational warning parity failed')
print(json.dumps({'module':str(module),'points':len(points),'ply_sha256':hashlib.sha256(new_bytes).hexdigest(),'exact_parity':True,'float32_tolerance_percent':injected['in_tolerance_percentage'],'float32_green_points':30,'large_rms':rms,'planar_loops':101,'planar_parity':True,'small_native_graphs':len(calls),'fandisk_patches':len(new_fandisk),'fandisk_native_calls':len(fandisk_calls),'fandisk_native_edge_calls':len(edge_calls),'fandisk_large_edge_calls':sum(n>=128 for n,_ in edge_calls),'fandisk_largest_native_faces':max(n for n,_ in edge_calls),'photo_batch_chunks':[2,2,2],'photo_fallback_chunks':photo_calls,'photo_parity':True,'rotational_repair_faces':len(after['added_triangles']),'rotational_warning_count':len(caught),'rotational_parity':True}))
"""
    with tempfile.TemporaryDirectory(prefix='scan2cad-installed-heatmap-') as temp:
        workspace = Path(temp)
        environment = workspace / 'venv'
        subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(environment)], check=True)
        python = environment / 'Scripts/python.exe'
        subprocess.run(['uv', 'pip', 'install', '--offline', '--no-cache', '--no-deps', '--python', str(python), str(wheel)], check=True)
        dependencies = sysconfig.get_paths()['purelib']
        (environment / 'Lib/site-packages/codex-dependencies.pth').write_text(f'import sys; sys.path.append({ascii(dependencies)})\n', encoding='ascii')
        shutil.copyfile(root / 'fixtures/real_scans/bunny.ply', workspace / 'bunny.ply')
        shutil.copyfile(root / 'fixtures/real_scans/fandisk.ply', workspace / 'fandisk.ply')
        env = {**os.environ, 'CUDA_VISIBLE_DEVICES': '-1'}
        env.pop('PYTHONPATH', None)
        run = subprocess.run([str(python), '-c', child, str(environment), str(workspace)], cwd=workspace,
                             env=env, capture_output=True, text=True, check=False)
        if run.returncode:
            raise RuntimeError(f"installed verifier failed ({run.returncode}): {run.stderr[-4000:]}")
        result = json.loads(run.stdout.splitlines()[-1])
    result['wheel_sha256'] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    result['dependencies'] = 'borrowed from development environment'
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
