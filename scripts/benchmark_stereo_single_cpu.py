"""Run matcher prototype with process affinity restricted to one Windows CPU."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    child = r"""
import ctypes,runpy
k=ctypes.WinDLL('kernel32',use_last_error=True)
k.GetCurrentProcess.restype=ctypes.c_void_p
k.GetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_size_t),ctypes.POINTER(ctypes.c_size_t)]
k.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
p=k.GetCurrentProcess(); available=ctypes.c_size_t(); system=ctypes.c_size_t()
if not k.GetProcessAffinityMask(p,ctypes.byref(available),ctypes.byref(system)): raise ctypes.WinError(ctypes.get_last_error())
one=available.value & -available.value
if not one or not k.SetProcessAffinityMask(p,one): raise ctypes.WinError(ctypes.get_last_error())
print('SINGLE_CPU_MASK='+str(one))
runpy.run_path('scripts/screen_stereo_parallel_matchers.py',run_name='__main__')
"""
    with tempfile.TemporaryDirectory(prefix="scan2cad-stereo-affinity-") as temp_dir:
        output = Path(temp_dir) / "results.json"
        env = {
            **os.environ,
            "PYTHONPATH": str(root),
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "CUDA_VISIBLE_DEVICES": "-1",
            "SCAN2CAD_STEREO_MATCHER_OUTPUT": str(output),
        }
        run = subprocess.run(
            [sys.executable, "-c", child],
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        mask_line = next(
            line
            for line in run.stdout.splitlines()
            if line.startswith("SINGLE_CPU_MASK=")
        )
        evidence = json.loads(output.read_text(encoding="utf-8"))
        evidence["single_cpu_affinity_mask"] = int(mask_line.split("=", 1)[1])
    Path(
        "docs/superpowers/evidence/stereo-single-cpu-screen-2026-12-01.json"
    ).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
