"""Verify photo checkpoint resume across an actual process exit."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    env = {
        **os.environ,
        "PYTHONPATH": str(root),
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "CUDA_VISIBLE_DEVICES": "-1",
    }
    report = {}
    with tempfile.TemporaryDirectory(prefix="scan2cad-photo-process-") as temp_dir:
        for label in ("production",):
            directory = Path(temp_dir) / label
            extra = ["--production"]
            base = [
                sys.executable,
                "scripts/check_checkpoint_photo_pipeline_resume.py",
                "--directory",
                str(directory),
                *extra,
            ]
            crash = subprocess.run(
                [*base, "--child", "crash"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                timeout=120,
            )
            assert crash.returncode == 71, (
                label,
                crash.returncode,
                crash.stderr[-1500:],
            )
            checkpoint = directory / "photo-resume" / "adaptive_step_000001.s2ccp"
            assert checkpoint.is_file()
            resume = subprocess.run(
                [*base, "--child", "resume"],
                cwd=root,
                env=env,
                text=True,
                capture_output=True,
                timeout=120,
            )
            if label == "baseline":
                assert resume.returncode != 0 and "CHECKPOINT_INVALID" in resume.stderr
                report[label] = {
                    "crash_exit": crash.returncode,
                    "resume_exit": resume.returncode,
                    "resume_error": "CHECKPOINT_INVALID",
                    "checkpoint_file_bytes": checkpoint.stat().st_size,
                }
            else:
                assert resume.returncode == 0, resume.stderr[-1500:]
                result = json.loads(resume.stdout.strip().splitlines()[-1])
                assert (
                    result["checkpoint_resumed"]
                    and result["image_and_mask_arrays_preserved"]
                )
                report[label] = {
                    "crash_exit": crash.returncode,
                    "resume_exit": resume.returncode,
                    "checkpoint_file_bytes": checkpoint.stat().st_size,
                    **result,
                }
    report["limitations"] = "synthetic image; stub decision and backend"
    Path(
        "docs/superpowers/evidence/checkpoint-photo-production-process-restart-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
