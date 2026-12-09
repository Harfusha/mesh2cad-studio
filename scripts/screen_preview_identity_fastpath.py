"""Screen a small-preview identity path with independent cold worker processes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np


if TYPE_CHECKING or __package__:
    from scripts.wheel_package_members import wheel_package_member
else:
    from wheel_package_members import wheel_package_member


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--points", type=int, default=2_000)
    parser.add_argument("--fixture", choices=("bunny", "fandisk", "cycloidal", "fuze",
                                               "many_small_holes", "screwdriver", "suzanne"))
    parser.add_argument("--face-scalars", action="store_true")
    parser.add_argument("--samples", type=int, default=7)
    args = parser.parse_args()
    if args.face_scalars and args.fixture != "cycloidal":
        parser.error("--face-scalars requires --fixture cycloidal")
    if not 100 <= args.points <= 500_000:
        parser.error("points must be between 100 and 500000")
    if not 1 <= args.samples <= 25:
        parser.error("samples must be between 1 and 25")
    root = Path(__file__).resolve().parents[1]
    source = (root / "scan2cad_recovery/preview_worker.py").read_text(encoding="utf-8")
    old = """    from .viewer_preview import sample_point_cloud_feature_aware

    sample_res = sample_point_cloud_feature_aware(
        pts, max_points=max_points, roi_box=roi
    )
    sampled = np.asarray(sample_res["display_points"], dtype=np.float64)
"""
    new = """    if len(pts) <= max_points and roi is None:
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0:
            raise ValueError("POINTS_MUST_BE_NONEMPTY_NX3")
        if not np.isfinite(pts).all():
            raise ValueError("POINTS_CONTAIN_NONFINITE_VALUES")
        sample_res = {"sampling_method": "IDENTITY_WITHIN_BUDGET"}
        sampled = pts.round(5)
    else:
        from .viewer_preview import sample_point_cloud_feature_aware

        sample_res = sample_point_cloud_feature_aware(
            pts, max_points=max_points, roi_box=roi
        )
        sampled = np.asarray(sample_res["display_points"], dtype=np.float64)
"""
    assert source.count(new) == 1
    child = r'''
import ctypes,json,sys,time,types
from pathlib import Path
from scan2cad_recovery import importers,preview_worker
if sys.argv[6] and not Path(preview_worker.__file__).resolve().is_relative_to(Path(sys.argv[6]).resolve()):
    raise RuntimeError('worker module did not load from installed environment')
source=Path(sys.argv[1]).read_text(encoding='utf-8')
if sys.argv[2]=='baseline' and sys.argv[8]=='face-scalars':
    import inspect
    code=inspect.getsource(importers.read_ply_with_metadata)
    marker='and element["name"] == "face"'
    if code.count(marker)!=1: raise RuntimeError('binary PLY branch missing')
    namespace=dict(vars(importers))
    exec(compile(code.replace(marker,'and False '+marker,1),importers.__file__,'exec'),namespace)
    importers.read_ply_with_metadata=namespace['read_ply_with_metadata']
    worker=preview_worker
elif sys.argv[2]=='baseline':
    namespace={'__name__':'scan2cad_recovery.preview_probe','__package__':'scan2cad_recovery'}
    exec(compile(source,sys.argv[1],'exec'),namespace)
    worker=types.SimpleNamespace(**namespace)
else: worker=preview_worker
class Counters(ctypes.Structure):
    _fields_=[('cb',ctypes.c_ulong),('PageFaultCount',ctypes.c_ulong)]+[
        (name,ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage',
        'QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
current=ctypes.windll.kernel32.GetCurrentProcess
current.restype=ctypes.c_void_p
query=ctypes.windll.psapi.GetProcessMemoryInfo
query.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]
query.restype=ctypes.c_int
def memory():
    counters=Counters();counters.cb=ctypes.sizeof(counters)
    if not query(current(),ctypes.byref(counters),counters.cb):raise OSError('GetProcessMemoryInfo failed')
    return {'working_set':counters.WorkingSetSize,'peak_working_set':counters.PeakWorkingSetSize}
before=memory()
start=time.perf_counter()
status=worker.main(['--source',sys.argv[3],'--kind','ply','--scale','1','--max-points',sys.argv[7],'--output',sys.argv[4],'--workspace-root',sys.argv[5]])
print(json.dumps({'status':status,'main_ms':(time.perf_counter()-start)*1000,'scipy_loaded':'scipy.spatial' in sys.modules,'memory_before':before,'memory_after':memory()}))
'''
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    loaded: dict[str, list[bool]] = {"baseline": [], "candidate": []}
    memory_samples: dict[str, list[dict[str, dict[str, int]]]] = {"baseline": [], "candidate": []}
    with tempfile.TemporaryDirectory(prefix="scan2cad-small-preview-") as temp:
        workspace = Path(temp)
        python = sys.executable
        environment = ""
        if args.wheel:
            wheel = args.wheel.resolve(strict=True)
            with zipfile.ZipFile(wheel) as archive:
                assert archive.read(
                    wheel_package_member(archive, "scan2cad_recovery/preview_worker.py")
                ) == (
                    root / "scan2cad_recovery/preview_worker.py"
                ).read_bytes()
                if args.face_scalars:
                    assert archive.read(
                        wheel_package_member(archive, "scan2cad_recovery/importers.py")
                    ) == (
                        root / "scan2cad_recovery/importers.py"
                    ).read_bytes()
            venv = workspace / "venv"
            subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
            python = str(venv / "Scripts/python.exe")
            subprocess.run(["uv", "pip", "install", "--offline", "--no-cache", "--no-deps",
                            "--python", python, str(wheel)], check=True)
            dependencies = sysconfig.get_paths()["purelib"]
            (venv / "Lib/site-packages/codex-dependencies.pth").write_text(
                f"import sys; sys.path.append({ascii(dependencies)})\n", encoding="ascii")
            environment = str(venv)
        probe = workspace / "candidate.py"
        probe.write_text(source.replace(new, old), encoding="utf-8")
        ply = workspace / "scan.ply"
        if args.fixture:
            shutil.copyfile(root / "fixtures/real_scans" / f"{args.fixture}.ply", ply)
            budget = 500_000
        else:
            points = np.random.default_rng(42).normal(size=(args.points, 3)).astype("<f4")
            ply.write_bytes(b"ply\nformat binary_little_endian 1.0\nelement vertex " + str(args.points).encode() + b"\n"
                            b"property float x\nproperty float y\nproperty float z\nend_header\n" + points.tobytes())
            budget = max(2500, args.points)
        input_sha256 = hashlib.sha256(ply.read_bytes()).hexdigest()
        expected = None
        for i in range(args.samples):
            for mode in (("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")):
                output = workspace / f"{mode}-{i}.json"
                env = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1"}
                env.pop("PYTHONPATH", None)
                if not args.wheel:
                    env["PYTHONPATH"] = str(root)
                run = subprocess.run([python, "-c", child, str(probe), mode, str(ply), str(output), str(workspace), environment, str(budget), "face-scalars" if args.face_scalars else "identity"],
                                     cwd=workspace, env=env, check=True, capture_output=True, text=True)
                observation = json.loads(run.stdout.splitlines()[-1])
                if observation["status"] != 0:
                    raise RuntimeError(f"{args.fixture or 'synthetic'} {mode} worker failed: {run.stdout} {run.stderr}")
                encoded = output.read_bytes()
                result = json.loads(encoded)
                assert result["sampling_method"] == "IDENTITY_WITHIN_BUDGET"
                if expected is not None:
                    assert expected == encoded
                expected = encoded
                samples[mode].append(observation["main_ms"])
                loaded[mode].append(observation["scipy_loaded"])
                memory_samples[mode].append({"before": observation["memory_before"], "after": observation["memory_after"]})
    assert expected is not None
    print(json.dumps({"points": result["total_sampled_surface_points"], "fixture": args.fixture,
                      "optimization": "face-scalars" if args.face_scalars else "identity",
                      "input_sha256": input_sha256, "exact_byte_parity": True,
                      "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest() if args.wheel else None,
                      "dependencies": "borrowed from development environment" if args.wheel else "development environment",
                      "result_sha256": hashlib.sha256(expected).hexdigest(),
                      "samples_ms": samples, "scipy_loaded": loaded,
                      "process_memory_bytes": memory_samples,
                      "median_ms": {name: statistics.median(values) for name, values in samples.items()}}, indent=2))


if __name__ == "__main__":
    main()
