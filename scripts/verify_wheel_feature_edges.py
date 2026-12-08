"""Check native feature-edge dispatch from an isolated wheel installation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    code = r'''
import hashlib,json,sys
from pathlib import Path
import trimesh
from scan2cad_recovery import feature_extractor, rust_geometry
root=Path(sys.argv[1]).resolve(); module=Path(rust_geometry.__file__).resolve()
feature_module=Path(feature_extractor.__file__).resolve()
if not all(path.is_relative_to(root) for path in (module,feature_module)): raise RuntimeError('wrong source')
lib=rust_geometry._get_rust_lib()
if not lib or not hasattr(lib,'s2c_rust_feature_edge_groups'): raise RuntimeError('missing ABI')
native=lib.s2c_rust_feature_edge_groups;calls=[]
def observed(faces, length, *output):
    status=native(faces,length,*output);calls.append((length//3,status));return status
lib.s2c_rust_feature_edge_groups=observed
classify=feature_extractor._classify_native_edge_groups;batch_calls=[]
def observed_batch(groups, *args):
    batch_calls.append(len(groups));return classify(groups,*args)
feature_extractor._classify_native_edge_groups=observed_batch
mesh=trimesh.load(Path(sys.argv[2]),process=False)
extractor=feature_extractor.FeatureEdgeExtractor()
fast=extractor.extract_features(mesh.vertices,mesh.faces)
if calls!=[(len(mesh.faces),0)] or batch_calls!=[fast['total_edges']]:
    raise RuntimeError(f'native and batch dispatch absent: {calls}, {batch_calls}')
if not fast['crease_segments_count'] or not fast['boundary_segments_count']:
    raise RuntimeError('fixture must exercise crease and boundary classification')
rust_geometry._get_rust_lib=lambda:None
slow=extractor.extract_features(mesh.vertices,mesh.faces)
encode=lambda result:json.dumps(result,sort_keys=True,separators=(',',':')).encode()
if encode(fast)!=encode(slow) or len(batch_calls)!=1: raise RuntimeError('feature parity failed')
print(json.dumps({'module':str(module),'feature_module':str(feature_module),'native_calls':calls,
    'batch_calls':batch_calls,'faces':len(mesh.faces),'crease_segments':fast['crease_segments_count'],
    'boundary_segments':fast['boundary_segments_count'],'exact_parity':True,
    'result_sha256':hashlib.sha256(encode(fast)).hexdigest()}))
'''
    with tempfile.TemporaryDirectory(prefix="scan2cad-feature-wheel-") as temp:
        root = Path(temp)
        environment = root / "venv"
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(environment)], check=True)
        python = environment / "Scripts/python.exe"
        subprocess.run(["uv", "pip", "install", "--offline", "--no-cache", "--python", str(python),
                        "--no-deps", str(wheel)], check=True)
        dependencies = sysconfig.get_paths()["purelib"]
        (environment / "Lib/site-packages/codex-dependencies.pth").write_text(
            f"import sys; sys.path.append({ascii(dependencies)})\n", encoding="ascii")
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1"}
        env.pop("PYTHONPATH", None)
        fixture = Path(__file__).resolve().parents[1] / "fixtures/real_scans/bunny.ply"
        result = json.loads(subprocess.check_output(
            [str(python), "-c", code, str(environment), str(fixture)], cwd=root, env=env, text=True
        ))
        result["fixture_sha256"] = hashlib.sha256(fixture.read_bytes()).hexdigest()
        result["dependencies"] = "borrowed from development environment"
        result["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
