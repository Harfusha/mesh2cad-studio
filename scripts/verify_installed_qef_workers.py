"""Verify installed wheel QEF worker selection and exact serial parity."""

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
    wheel = Path(sys.argv[1]).resolve(strict=True)
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "dist/codex-qef-workers-native-20261201/release/scan2cad_geometry_core.dll"
    )
    source = root / "scan2cad_recovery/adaptive/backends/surface_backends.py"
    fixture = root / "fixtures/real_scans/fandisk.ply"
    with zipfile.ZipFile(wheel) as archive:
        assert (
            archive.read(wheel_package_member(archive, "scan2cad_recovery/adaptive/backends/surface_backends.py"))
            == source.read_bytes()
        )
        assert (
            archive.read(wheel_package_member(archive, "scan2cad_recovery/scan2cad_geometry_core.dll"))
            == dll.read_bytes()
        )
    child = r"""
import hashlib, json, os, statistics, sys, time
from pathlib import Path
import numpy as np
import scipy.spatial
import trimesh
from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.contracts import Observation, ReconstructionRequest
from scan2cad_recovery.adaptive.backends import surface_backends as backends
env = Path(sys.argv[1]).resolve()
assert Path(backends.__file__).resolve().is_relative_to(env)
libpath = rust_geometry._find_rust_library().resolve()
assert libpath.is_relative_to(env)
assert hashlib.sha256(libpath.read_bytes()).hexdigest() == sys.argv[3]
assert rust_geometry._get_rust_lib() is not None
mesh = trimesh.load(sys.argv[2], file_type='ply', force='mesh', process=True)
points, normals = np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals)
assert len(points) >= 3000
names = ('qef_edge_cell_groups_rust', 'qef_cell_grouped_rust', 'qef_dual_contouring_faces_rust')
originals = {name: getattr(backends, name) for name in names}
calls = dict.fromkeys(names, 0)
for name in names:
    def observe(*args, _name=name, **kwargs):
        value = originals[_name](*args, **kwargs)
        assert value is not None
        calls[_name] += 1
        return value
    setattr(backends, name, observe)
original_tree = scipy.spatial.KDTree
mode = None
worker_observations = []
class ObservedTree(original_tree):
    def query(self, x, *args, **kwargs):
        if len(x) == 32**3:
            worker_observations.append([mode, kwargs.get('workers', 1)])
            if mode == 'serial': kwargs['workers'] = 1
        return super().query(x, *args, **kwargs)
scipy.spatial.KDTree = ObservedTree
timings = {'serial': [], 'production': []}
reference = None
try:
    for i in range(4):
        for mode in (('serial', 'production') if i % 2 == 0 else ('production', 'serial')):
            start = time.perf_counter()
            result = backends.run_qef_dual_contouring(points, normals, 32)
            elapsed = (time.perf_counter() - start) * 1000
            if reference is None:
                reference = np.asarray(result.vertices).copy(), np.asarray(result.faces).copy()
            else:
                np.testing.assert_array_equal(result.vertices, reference[0])
                np.testing.assert_array_equal(result.faces, reference[1])
            if i: timings[mode].append(elapsed)
    mode = 'backend'
    obs = Observation(id='fandisk', asset_hash=hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest(),
                      source_kind='FIXTURE', samples=points, normals=normals)
    backend_results = {}
    for requested in (32, 48, 64):
        request = ReconstructionRequest(request_id=f'qef-{requested}', observations=[obs],
                                        target_regions=[], parameters={'grid_resolution':requested})
        backend_result = backends.DualContouringSurfaceBackend().execute(request)
        assert backend_result.status == 'SUCCESS' and len(backend_result.candidates) == 1
        candidate = backend_result.candidates[0]
        assert candidate.is_solid is False and candidate.validation_status == 'UNVALIDATED'
        assert backend_result.diagnostic_details['grid_resolution'] == min(48, requested)
        assert backend_result.diagnostic_details['grid_resolution_requested'] == requested
        assert backend_result.diagnostic_details['is_watertight'] is False
        assert np.isfinite(candidate.metrics['source_fit_rms_mm'])
        backend_results[requested] = backend_result
    c32 = backend_results[32].candidates[0]
    c48 = backend_results[48].candidates[0]
    c64 = backend_results[64].candidates[0]
    np.testing.assert_array_equal(c32.geometry_ref.vertices, reference[0])
    np.testing.assert_array_equal(c32.geometry_ref.faces, reference[1])
    np.testing.assert_array_equal(c48.geometry_ref.vertices, c64.geometry_ref.vertices)
    np.testing.assert_array_equal(c48.geometry_ref.faces, c64.geometry_ref.faces)
    assert c48.geometry_hash == c64.geometry_hash
finally:
    scipy.spatial.KDTree = original_tree
    for name, func in originals.items(): setattr(backends, name, func)
expected = min(os.cpu_count() or 1, 4)
assert len(worker_observations) == 9 and all(count == expected for _,count in worker_observations)
assert all(value == 11 for value in calls.values())
print(json.dumps({'module_inside_isolated_venv':True,'dll_inside_isolated_venv':True,
  'dll_sha256':sys.argv[3], 'selected_workers':expected, 'native_calls':calls,
  'vertices':len(reference[0]), 'faces':len(reference[1]),
  'mesh_sha256':hashlib.sha256(reference[0].tobytes()+reference[1].tobytes()).hexdigest(),
  'mesh_watertight':bool(result.is_watertight), 'exact_serial_parity':True,
  'backend':{'status':backend_results[32].status, 'validation_status':c32.validation_status,
    'is_solid':c32.is_solid, 'open_boundary_count':c32.open_boundary_count,
    'source_fit_rms':c32.metrics['source_fit_rms_mm'],
    'diagnostics':{str(k):v.diagnostic_details for k,v in backend_results.items()},
    'resolution_48_64_exact_parity':True},
  'median_ms':{key:statistics.median(value) for key,value in timings.items()},'samples_ms':timings}))
"""
    with tempfile.TemporaryDirectory(prefix="scan2cad-installed-qef-") as temp:
        workspace = Path(temp)
        env = workspace / "venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(env)], check=True
        )
        python = env / "Scripts/python.exe"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--no-cache",
                "--no-deps",
                "--python",
                str(python),
                str(wheel),
            ],
            check=True,
        )
        dependencies = sysconfig.get_paths()["purelib"]
        (env / "Lib/site-packages/codex-dependencies.pth").write_text(
            f"import sys; sys.path.append({ascii(dependencies)})\n", encoding="ascii"
        )
        shutil.copyfile(fixture, workspace / "fandisk.ply")
        child_env = {
            **os.environ,
            "CUDA_VISIBLE_DEVICES": "-1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
        }
        child_env.pop("PYTHONPATH", None)
        digest = hashlib.sha256(dll.read_bytes()).hexdigest()
        run = subprocess.run(
            [
                str(python),
                "-c",
                child,
                str(env),
                str(workspace / "fandisk.ply"),
                digest,
            ],
            cwd=workspace,
            env=child_env,
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode:
            raise RuntimeError(
                f"installed QEF check failed ({run.returncode}): {run.stderr[-4000:]}"
            )
        report = json.loads(run.stdout.splitlines()[-1])
    report.update(
        wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
        fixture_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest(),
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        limits="Offline no-deps venv borrowing development dependencies; Fandisk only; CPU; no normal installation, GPU or VR.",
    )
    (
        root / "docs/superpowers/evidence/qef-backend-installed-wheel-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
