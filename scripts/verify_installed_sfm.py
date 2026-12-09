"""Verify grouped SfM against dense SciPy from an isolated wheel installation."""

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
from typing import TYPE_CHECKING


if TYPE_CHECKING or __package__:
    from scripts.wheel_package_members import wheel_package_member
else:
    from wheel_package_members import wheel_package_member


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    wheel = Path(sys.argv[1]).resolve(strict=True)
    module = "scan2cad_recovery/adaptive/photogrammetry.py"
    with zipfile.ZipFile(wheel) as archive:
        if archive.read(wheel_package_member(archive, module)) != (root / module).read_bytes():
            raise RuntimeError("Wheel photogrammetry source differs from workspace")
    child = r'''
import hashlib,json,runpy,sys,time
from pathlib import Path
import cv2,numpy as np,scipy.optimize
from scan2cad_recovery.adaptive import photogrammetry
if not Path(photogrammetry.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve()): raise RuntimeError('not installed photogrammetry')
images,matrix=runpy.run_path('sfm_fixture.py')['_render_textured_plane_views']()
h,w=images[-1].shape[:2]; images.append(cv2.warpAffine(images[-1],np.float32([[1,0,3],[0,1,-2]]),(w,h)))
original=scipy.optimize.least_squares; original_jac=photogrammetry._grouped_bundle_jacobian
results={}
for count in (2,4):
    observed=[]
    def grouped(*args):
        observed.append(True); return original_jac(*args)
    photogrammetry._grouped_bundle_jacobian=grouped
    def run(dense):
        def solve(fun,x,*args,**kwargs):
            if dense: kwargs.pop('jac',None)
            return original(fun,x,*args,**kwargs)
        scipy.optimize.least_squares=solve; cv2.setRNGSeed(20261203)
        engine=photogrammetry.PhotogrammetryEngine(); engine._ensure_detectors()
        if engine._sift.getNFeatures()!=2000: raise RuntimeError('unexpected detector cap')
        start=time.perf_counter(); result=engine.reconstruct_unposed_multiview(images[:count],matrix,min_inliers=10)
        return result,(time.perf_counter()-start)*1000
    try:
        baseline,dense_ms=run(True)
        if observed: raise RuntimeError('dense path unexpectedly used grouped jacobian')
        candidate,grouped_ms=run(False)
    finally:
        scipy.optimize.least_squares=original; photogrammetry._grouped_bundle_jacobian=original_jac
    if not observed or not baseline.diagnostics.get('bundle_adjusted') or candidate.status!=baseline.status or candidate.diagnostics!=baseline.diagnostics: raise RuntimeError('SfM status or jacobian mismatch')
    np.testing.assert_array_equal(baseline.points_3d.view(np.uint32),candidate.points_3d.view(np.uint32))
    np.testing.assert_array_equal(baseline.confidence.view(np.uint32),candidate.confidence.view(np.uint32))
    for a,b in zip(baseline.camera_poses,candidate.camera_poses,strict=True):
        np.testing.assert_array_equal(a.r_mat.view(np.uint64),b.r_mat.view(np.uint64)); np.testing.assert_array_equal(a.t_vec.view(np.uint64),b.t_vec.view(np.uint64))
    results[str(count)]={'status':candidate.status,'diagnostics':candidate.diagnostics,'jacobian_calls':len(observed),'dense_ms':dense_ms,'grouped_ms':grouped_ms,'exact_parity':True,'points_sha256':hashlib.sha256(candidate.points_3d.tobytes()).hexdigest()}
print(json.dumps({'module':photogrammetry.__file__,'results':results}))
'''
    with tempfile.TemporaryDirectory(prefix="scan2cad-installed-sfm-") as temp:
        workspace = Path(temp)
        environment = workspace / "venv"
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(environment)], check=True)
        python = environment / "Scripts/python.exe"
        subprocess.run(["uv", "pip", "install", "--offline", "--no-cache", "--no-deps", "--python", str(python), str(wheel)], check=True)
        dependencies = sysconfig.get_paths()["purelib"]
        (environment / "Lib/site-packages/codex-dependencies.pth").write_text(f"import sys; sys.path.append({ascii(dependencies)})\n", encoding="ascii")
        fixture = root / "tests/test_w2_reconstruction_algorithms.py"
        shutil.copyfile(fixture, workspace / "sfm_fixture.py")
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        env.pop("PYTHONPATH", None)
        run = subprocess.run([str(python), "-c", child, str(environment)], cwd=workspace,
                             env=env, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout.splitlines()[-1])
    result["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    result["fixture_sha256"] = hashlib.sha256(fixture.read_bytes()).hexdigest()
    result["dependencies"] = "borrowed from development environment"
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
