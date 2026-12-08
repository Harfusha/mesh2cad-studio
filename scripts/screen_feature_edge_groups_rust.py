"""Screen a temporary Rust edge grouper inside complete CPU extraction."""

from __future__ import annotations

import ctypes
import argparse
import hashlib
import inspect
import json
import statistics
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path
from typing import cast

import numpy as np
import trimesh

from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--production-dll", type=Path)
    args = parser.parse_args()
    original = FeatureEdgeExtractor.extract_features
    source = textwrap.dedent(inspect.getsource(original))
    start, end = source.index("    # 2. Build"), source.index("    # 4. Chain")
    replacement = """    rows = native_groups(tris)
    crease_edges, boundary_edges = [], []
    for i0, i1, f0, f1, count in rows.tolist():
        if count == 1:
            boundary_edges.append((i0, i1))
        elif count == 2 and valid_faces[f0] and valid_faces[f1]:
            if float(np.dot(face_normals[f0], face_normals[f1])) < self.threshold_cos:
                crease_edges.append((i0, i1))
    edge_total = len(rows)

"""
    source = (source[:start] + replacement + source[end:]).replace('"total_edges": len(edge_map)', '"total_edges": edge_total')
    path = Path("fixtures/real_scans/bunny.ply")
    mesh = cast(trimesh.Trimesh, trimesh.load(path, process=True))
    extractor = FeatureEdgeExtractor()
    with tempfile.TemporaryDirectory(prefix="scan2cad-edge-screen-") as temp:
        dll = args.production_dll.resolve(strict=True) if args.production_dll else Path(temp) / "edge_screen.dll"
        if not args.production_dll:
            subprocess.run(["rustc", "-O", "--crate-type", "cdylib", "scripts/prototype_feature_edge_groups.rs", "-o", str(dll)], check=True)
        # Release the DLL in a child process before the temporary directory is removed on Windows.
        child = r'''
import ctypes,json,statistics,sys,time
import numpy as np
from scan2cad_recovery.feature_extractor import FeatureEdgeExtractor
data=np.load(sys.argv[2]); lib=ctypes.CDLL(sys.argv[1]); production=sys.argv[4]=='production'; fun=lib.s2c_rust_feature_edge_groups if production else lib.edge_groups
ptr=ctypes.POINTER(ctypes.c_int64); fun.argtypes=[ptr,ctypes.c_size_t,ptr,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t)] if production else [ptr,ctypes.c_size_t,ptr]; fun.restype=ctypes.c_int if production else ctypes.c_size_t
def native_groups(faces):
    faces=np.ascontiguousarray(faces,dtype=np.int64); out=np.empty((len(faces)*3,5),dtype=np.int64)
    if production:
        count=ctypes.c_size_t(); status=fun(faces.ctypes.data_as(ptr),faces.size,out.ctypes.data_as(ptr),out.size,ctypes.byref(count))
        if status: raise RuntimeError(f'native status {status}')
        return out[:count.value]
    count=fun(faces.ctypes.data_as(ptr),len(faces),out.ctypes.data_as(ptr)); return out[:count]
scope={'np':np,'Any':object,'native_groups':native_groups};exec(open(sys.argv[3],encoding='utf8').read(),scope)
candidate=scope['extract_features']; original=FeatureEdgeExtractor.extract_features; extractor=FeatureEdgeExtractor(); times={'baseline':[],'candidate':[]}; expected=None
rng=np.random.default_rng(20261201); parity_cases=0
for trial in range(128):
    vertices=rng.normal(size=(12,3)); faces=rng.integers(-12,12,size=(1+trial%45,3),dtype=np.int64)
    if len(faces)>3:
        faces[1]=faces[0]; faces[2]=faces[0][::-1]; faces[3,1]=faces[3,0]
    if trial%8==0: vertices[0,0]=float('nan')
    subject=FeatureEdgeExtractor(threshold_deg=[0,35,90,180][trial%4])
    for simplify in (False,True):
        a=original(subject,vertices,faces,simplify=simplify);b=candidate(subject,vertices,faces,simplify=simplify)
        if json.dumps(a,sort_keys=True)!=json.dumps(b,sort_keys=True): raise RuntimeError(f'parity failure {trial} {simplify}')
        parity_cases+=1
for bad in (12,-13):
    outcomes=[]
    for f in (original,candidate):
        try: f(extractor,np.zeros((12,3)),np.array([[0,1,bad]],dtype=np.int64))
        except Exception as exc: outcomes.append((type(exc).__name__,str(exc)))
    if len(outcomes)!=2 or outcomes[0]!=outcomes[1]: raise RuntimeError('invalid index mismatch')
for i in range(7):
    for name in (('baseline','candidate') if i%2==0 else ('candidate','baseline')):
        start=time.perf_counter(); result=(original if name=='baseline' else candidate)(extractor,data['vertices'],data['faces']);times[name].append((time.perf_counter()-start)*1000)
        encoded=json.dumps(result,sort_keys=True,separators=(',',':'))
        if expected is not None and encoded!=expected: raise RuntimeError('output mismatch')
        expected=encoded
print(json.dumps({'exact_parity':True,'adversarial_cases':parity_cases,'invalid_index_cases':2,'samples_ms':times,'median_ms':{n:statistics.median(v) for n,v in times.items()}}))
'''
        inputs, candidate_path = Path(temp) / "mesh.npz", Path(temp) / "candidate.py"
        np.savez(inputs, vertices=mesh.vertices, faces=mesh.faces)
        candidate_path.write_text(source, encoding="utf-8")
        result = json.loads(subprocess.check_output([__import__("sys").executable, "-c", child, str(dll), str(inputs), str(candidate_path), "production" if args.production_dll else "prototype"], text=True))
        result.update({"fixture": str(path), "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "vertices": len(mesh.vertices), "faces": len(mesh.faces), "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest()})
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
