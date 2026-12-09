"""Verify installed candidate checkpoint behavior in an isolated offline venv."""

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
    source_paths = (
        "scan2cad_recovery/adaptive/checkpoint.py",
        "scan2cad_recovery/reconstruction_checkpoints.py",
    )
    with zipfile.ZipFile(wheel) as archive:
        for path in source_paths:
            assert archive.read(wheel_package_member(archive, path)) == (root / path).read_bytes(), path
    child = r"""
import json,sys,tempfile
from pathlib import Path
import numpy as np
from scan2cad_recovery.adaptive import checkpoint
from scan2cad_recovery.adaptive.contracts import Observation
from scan2cad_recovery.adaptive.decision.action_ranker import ActionRanker
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore
assert Path(checkpoint.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve())
rng=np.random.default_rng(42); image=rng.integers(0,256,(480,640,3),dtype=np.uint8); mask=rng.integers(0,2,(480,640),dtype=np.uint8)
evidence=EvidenceMap(); evidence.add_observation(Observation(id='photo',asset_hash='hash',source_kind='REFERENCE_PHOTO',metadata={'image_bgr':image,'foreground_mask':mask}))
arrays,state=checkpoint.serialize_pipeline_state(evidence,[],step=1,action_trace=[],ranker=ActionRanker()); assert state['schema_version']==3
with tempfile.TemporaryDirectory(prefix='installed-checkpoint-') as tmp:
 store=ReconstructionCheckpointStore(Path(tmp),source_sha256='a'*64,parameters={}); store.save('adaptive_step_000001',arrays,state)
 saved=(Path(tmp)/'adaptive_step_000001.s2ccp').read_bytes(); restored,_,_=checkpoint.restore_pipeline_state(*store.load('adaptive_step_000001'))
 assert np.array_equal(restored.observations['photo'].metadata['image_bgr'],image)
 assert np.array_equal(restored.observations['photo'].metadata['foreground_mask'],mask)
 try: store.save('adaptive_step_000001',{}, {'big':'x'*1_000_000})
 except ValueError as exc: assert str(exc)=='CHECKPOINT_STATE_TOO_LARGE'
 else: raise AssertionError('oversized state accepted')
 assert (Path(tmp)/'adaptive_step_000001.s2ccp').read_bytes()==saved
 print(json.dumps({'module':str(Path(checkpoint.__file__).resolve()),'schema':3,'image_mask_equal':True,'oversize_preserved':True,'checkpoint_bytes':len(saved)}))
"""
    with tempfile.TemporaryDirectory(
        prefix="scan2cad-installed-checkpoint-"
    ) as temp_dir:
        workspace = Path(temp_dir)
        environment = workspace / "venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(environment)],
            check=True,
        )
        python = environment / "Scripts/python.exe"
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
        (environment / "Lib/site-packages/codex-dependencies.pth").write_text(
            f"import sys; sys.path.append({ascii(dependencies)})\n", encoding="ascii"
        )
        env = {
            **os.environ,
            "CUDA_VISIBLE_DEVICES": "-1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
        }
        env.pop("PYTHONPATH", None)
        run = subprocess.run(
            [str(python), "-c", child, str(environment)],
            cwd=workspace,
            env=env,
            text=True,
            capture_output=True,
            check=True,
        )
        result = json.loads(run.stdout.strip().splitlines()[-1])
        scripts = workspace / "scripts"
        scripts.mkdir()
        shutil.copyfile(
            root / "scripts" / "check_checkpoint_photo_pipeline_resume.py",
            scripts / "check_checkpoint_photo_pipeline_resume.py",
        )
        process_env = dict(env)
        process_env["PYTHONPATH"] = str(workspace)
        work = workspace / "checkpoint-work"
        command = [
            str(python),
            str(scripts / "check_checkpoint_photo_pipeline_resume.py"),
            "--directory",
            str(work),
            "--expect-installed-root",
            str(environment),
        ]
        crash = subprocess.run(
            [*command, "--child", "crash"],
            cwd=workspace,
            env=process_env,
            text=True,
            capture_output=True,
            timeout=120,
        )
        assert crash.returncode == 71, (crash.returncode, crash.stderr[-1500:])
        resume = subprocess.run(
            [*command, "--child", "resume"],
            cwd=workspace,
            env=process_env,
            text=True,
            capture_output=True,
            timeout=120,
        )
        assert resume.returncode == 0, (resume.returncode, resume.stderr[-1500:])
        result["process_restart"] = json.loads(resume.stdout.strip().splitlines()[-1])
        assert result["process_restart"]["checkpoint_resumed"]
        assert result["process_restart"]["image_and_mask_arrays_preserved"]
    result["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    result["dependencies"] = "borrowed development environment; offline no-deps install"
    Path(
        "docs/superpowers/evidence/checkpoint-installed-wheel-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
