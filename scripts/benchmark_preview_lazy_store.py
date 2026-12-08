"""Screen a deferred registration-store import in fresh preview processes."""

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    code = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from scan2cad_recovery.preview_worker import main
workspace = Path(sys.argv[2])
raise SystemExit(main(['--source', str(workspace / 'scan.ply'), '--kind', 'ply', '--scale', '1', '--max-points', '2500', '--output', str(workspace / sys.argv[3]), '--workspace-root', str(workspace)]))
"""
    with tempfile.TemporaryDirectory(prefix="scan2cad-lazy-store-") as temp:
        temp_root = Path(temp)
        packages: dict[str, Path] = {}
        for mode in ("baseline", "candidate"):
            path = temp_root / mode
            path.mkdir()
            shutil.copytree(
                root / "scan2cad_recovery",
                path / "scan2cad_recovery",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            packages[mode] = path
        module = packages["candidate"] / "scan2cad_recovery/frame_registration.py"
        source = module.read_text(encoding="utf-8")
        old = "from .store import Conflict, Corrupt"
        failure = (
            '        raise Corrupt("FRAME_REGISTRATION_PROVENANCE_INVALID") from exc'
        )
        if source.count(old) != 1 or source.count(failure) != 1:
            raise RuntimeError("Registration source changed; review candidate")
        source = source.replace(old, "").replace(
            failure, "        from .store import Corrupt\n\n" + failure
        )
        module.write_text(source, encoding="utf-8")
        workspace = temp_root / "workspace"
        workspace.mkdir()
        points = np.random.default_rng(42).normal(size=(60_000, 3)).astype("<f4")
        (workspace / "scan.ply").write_bytes(
            b"ply\nformat binary_little_endian 1.0\nelement vertex 60000\n"
            b"property float x\nproperty float y\nproperty float z\nend_header\n"
            + points.tobytes()
        )
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        times: dict[str, list[float]] = {"baseline": [], "candidate": []}
        reference: object | None = None
        for iteration in range(7):
            modes = (
                ("baseline", "candidate")
                if iteration % 2 == 0
                else ("candidate", "baseline")
            )
            for mode in modes:
                output = f"{mode}-{iteration}.json"
                start = time.perf_counter()
                subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        code,
                        str(packages[mode]),
                        str(workspace),
                        output,
                    ],
                    cwd=temp,
                    env=env,
                    check=True,
                    capture_output=True,
                )
                times[mode].append((time.perf_counter() - start) * 1000)
                result = json.loads((workspace / output).read_text(encoding="utf-8"))
                if reference is not None and result != reference:
                    raise RuntimeError("Preview parity failed")
                reference = result
        print(
            json.dumps(
                {
                    "samples_ms": times,
                    "median_ms": {
                        mode: statistics.median(values)
                        for mode, values in times.items()
                    },
                    "exact_preview_parity": True,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
