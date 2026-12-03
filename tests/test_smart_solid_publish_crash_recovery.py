from __future__ import annotations

import io
import json
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scan2cad_recovery import job_objects, smart_cad_engine


pytestmark = pytest.mark.integration


def _install_fake_worker(monkeypatch, step_path, stl_path, *, before_worker=None):
    class Guard:
        def __init__(self, memory_budget_mb):
            assert memory_budget_mb == 0

        def assign_process(self, _process):
            return True

        def close(self):
            pass

    class Process:
        def __init__(self, command, **_kwargs):
            if before_worker is not None:
                before_worker()
            output = Path(command[command.index("--output") + 1])
            (output / "model.step").write_bytes(b"new-step")
            (output / "model.stl").write_bytes(b"new-stl")
            (output / "result.json").write_text(
                json.dumps(
                    {
                        "solid_status": "OPEN_SURFACE",
                        "solid_count": 0,
                        "volume_mm3": 0.0,
                    }
                ),
                encoding="utf-8",
            )
            self.stdin = io.BytesIO()

        def wait(self):
            return 0

        def poll(self):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(job_objects, "JobObjectGuard", Guard)
    monkeypatch.setattr(smart_cad_engine.subprocess, "Popen", Process)


def _run(step_path, stl_path):
    return smart_cad_engine._run_smart_solid_worker(
        [[0.0, 0.0, 0.0]],
        [[0, 0, 0]],
        {"all_components_watertight": False},
        step_path,
        stl_path,
    )


def _crash_after_replace(monkeypatch, *, step_path, stl_path, stage):
    real_replace = smart_cad_engine.os.replace
    triggered = False
    journal_writes = 0

    def replace_then_crash(source, target):
        nonlocal triggered, journal_writes
        source_path, target_path = Path(source), Path(target)
        result = real_replace(source, target)
        if triggered:
            return result
        journal_write = ".smart-solid-publish-" in target_path.name and target_path.suffix == ".json"
        if journal_write:
            journal_writes += 1
        backup_move = source_path in (step_path, stl_path) and ".rollback-" in target_path.name
        publish = source_path.name == "model.step" and target_path == step_path
        publish_stl = source_path.name == "model.stl" and target_path == stl_path
        if (
            (stage == "journal" and journal_write and journal_writes == 1)
            or (stage == "publishing_journal" and journal_write and journal_writes == 2)
            or (stage == "committed_journal" and journal_write and journal_writes == 3)
            or (stage == "step_backup" and source_path == step_path and backup_move)
            or (stage == "stl_backup" and source_path == stl_path and backup_move)
            or (stage == "step_publish" and publish)
            or (stage == "stl_publish" and publish_stl)
        ):
            triggered = True
            raise SystemExit("simulated parent termination")
        return result

    monkeypatch.setattr(smart_cad_engine.os, "replace", replace_then_crash)
    return (lambda: triggered), real_replace


@pytest.mark.parametrize(
    "stage",
    [
        "journal",
        "step_backup",
        "stl_backup",
        "publishing_journal",
        "step_publish",
        "stl_publish",
        "committed_journal",
    ],
)
def test_solid_publication_crash_recovers_original_pair_before_retry(
    tmp_path, monkeypatch, stage
):
    step_path, stl_path = tmp_path / "model.step", tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    _install_fake_worker(monkeypatch, step_path, stl_path)
    crashed, real_replace = _crash_after_replace(
        monkeypatch, step_path=step_path, stl_path=stl_path, stage=stage
    )

    with pytest.raises(SystemExit, match="simulated parent termination"):
        _run(step_path, stl_path)
    assert crashed()

    monkeypatch.setattr(smart_cad_engine.os, "replace", real_replace)

    expected_pair = (
        (b"new-step", b"new-stl")
        if stage == "committed_journal"
        else (b"old-step", b"old-stl")
    )

    def assert_recovered_pair():
        assert step_path.read_bytes() == expected_pair[0]
        assert stl_path.read_bytes() == expected_pair[1]

    _install_fake_worker(
        monkeypatch, step_path, stl_path, before_worker=assert_recovered_pair
    )
    result = _run(step_path, stl_path)

    assert result["solid_status"] == "OPEN_SURFACE"
    assert step_path.read_bytes() == b"new-step"
    assert stl_path.read_bytes() == b"new-stl"
    assert not list(tmp_path.glob(".model.*.rollback-*"))
    assert not list(tmp_path.glob(".model.step.smart-solid-publish-*.json"))


def test_solid_publication_recovery_can_itself_be_interrupted(tmp_path, monkeypatch):
    step_path, stl_path = tmp_path / "model.step", tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    _install_fake_worker(monkeypatch, step_path, stl_path)
    crashed, real_replace = _crash_after_replace(
        monkeypatch,
        step_path=step_path,
        stl_path=stl_path,
        stage="step_publish",
    )
    with pytest.raises(SystemExit, match="simulated parent termination"):
        _run(step_path, stl_path)
    assert crashed()

    monkeypatch.setattr(smart_cad_engine.os, "replace", real_replace)
    restored_once = False

    def interrupt_recovery(source, target):
        nonlocal restored_once
        result = real_replace(source, target)
        if (
            not restored_once
            and ".rollback-" in Path(source).name
            and Path(target) == step_path
        ):
            restored_once = True
            raise SystemExit("simulated recovery termination")
        return result

    monkeypatch.setattr(smart_cad_engine.os, "replace", interrupt_recovery)
    with pytest.raises(SystemExit, match="simulated recovery termination"):
        _run(step_path, stl_path)
    assert step_path.read_bytes() == b"old-step"
    assert restored_once

    monkeypatch.setattr(smart_cad_engine.os, "replace", real_replace)

    def assert_original_pair():
        assert step_path.read_bytes() == b"old-step"
        assert stl_path.read_bytes() == b"old-stl"

    _install_fake_worker(
        monkeypatch, step_path, stl_path, before_worker=assert_original_pair
    )
    _run(step_path, stl_path)
    assert step_path.read_bytes() == b"new-step"
    assert stl_path.read_bytes() == b"new-stl"
    assert not list(tmp_path.glob(".model.*.rollback-*"))
    assert not list(tmp_path.glob(".model.step.smart-solid-publish-*.json"))


def test_solid_publication_process_exit_recovers_in_fresh_process(tmp_path):
    step_path, stl_path = tmp_path / "model.step", tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    repository = Path(__file__).resolve().parents[1]
    crash_script = r'''
import io, json, os, sys
from pathlib import Path
from scan2cad_recovery import job_objects, smart_cad_engine

step_path, stl_path = (Path(arg).absolute() for arg in sys.argv[1:3])
class Guard:
    def __init__(self, memory_budget_mb): pass
    def assign_process(self, process): return True
    def close(self): pass
class Process:
    def __init__(self, command, **kwargs):
        output = Path(command[command.index("--output") + 1])
        (output / "model.step").write_bytes(b"new-step")
        (output / "model.stl").write_bytes(b"new-stl")
        (output / "result.json").write_text(json.dumps({
            "solid_status": "OPEN_SURFACE", "solid_count": 0, "volume_mm3": 0.0
        }), encoding="utf-8")
        self.stdin = io.BytesIO()
    def wait(self): return 0
    def poll(self): return 0
    def kill(self): pass

job_objects.JobObjectGuard = Guard
smart_cad_engine.subprocess.Popen = Process
real_replace = os.replace
def exit_after_first_publish(source, target):
    result = real_replace(source, target)
    if Path(source).name == "model.step" and Path(target) == step_path:
        os._exit(73)
    return result
smart_cad_engine.os.replace = exit_after_first_publish
smart_cad_engine._run_smart_solid_worker(
    [[0.0, 0.0, 0.0]], [[0, 0, 0]], {"all_components_watertight": False},
    step_path, stl_path,
)
'''
    crashed = subprocess.run(
        [sys.executable, "-c", crash_script, str(step_path), str(stl_path)],
        cwd=repository,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert crashed.returncode == 73, crashed.stderr
    assert step_path.read_bytes() == b"new-step"
    assert not stl_path.exists()

    recover_script = r'''
import sys
from pathlib import Path
from scan2cad_recovery.smart_cad_engine import _recover_pending_smart_solid_publications

_recover_pending_smart_solid_publications(Path(sys.argv[1]), Path(sys.argv[2]))
'''
    recovered = subprocess.run(
        [sys.executable, "-c", recover_script, str(step_path), str(stl_path)],
        cwd=repository,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert recovered.returncode == 0, recovered.stderr
    assert step_path.read_bytes() == b"old-step"
    assert stl_path.read_bytes() == b"old-stl"
    assert not list(tmp_path.glob(".model.*.rollback-*"))
    assert not list(tmp_path.glob(".model.step.smart-solid-publish-*.json"))


def test_solid_publication_rejects_journal_for_different_targets(tmp_path, monkeypatch):
    step_path, stl_path = tmp_path / "model.step", tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    transaction = "a" * 32
    journal = tmp_path / f".model.step.smart-solid-publish-{transaction}.json"
    journal.write_text(
        json.dumps(
            {
                "version": 1,
                "transaction": transaction,
                "state": "prepared",
                "targets": [
                    {"name": "model.step", "existed": True},
                    {"name": "..\\outside.stl", "existed": True},
                ],
            }
        ),
        encoding="utf-8",
    )
    _install_fake_worker(monkeypatch, step_path, stl_path)

    with pytest.raises(RuntimeError, match="SMART_SOLID_PUBLISH_JOURNAL_INVALID"):
        _run(step_path, stl_path)

    assert step_path.read_bytes() == b"old-step"
    assert stl_path.read_bytes() == b"old-stl"


def test_solid_publication_does_not_follow_output_symlinks(tmp_path, monkeypatch):
    destination = tmp_path / "outside.step"
    destination.write_bytes(b"outside-original")
    step_path, stl_path = tmp_path / "model.step", tmp_path / "model.stl"
    real_lstat = Path.lstat

    def lstat_with_output_symlink(path):
        if path == step_path:
            return SimpleNamespace(st_mode=stat.S_IFLNK)
        return real_lstat(path)

    monkeypatch.setattr(Path, "lstat", lstat_with_output_symlink)
    _install_fake_worker(monkeypatch, step_path, stl_path)

    with pytest.raises(RuntimeError, match="SMART_SOLID_PUBLISH_RECOVERY_UNSAFE_PATH"):
        _run(step_path, stl_path)

    assert destination.read_bytes() == b"outside-original"


def test_solid_publication_does_not_follow_journal_symlinks(tmp_path, monkeypatch):
    step_path, stl_path = tmp_path / "model.step", tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    transaction = "b" * 32
    journal = tmp_path / f".model.step.smart-solid-publish-{transaction}.json"
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    journal.write_text("outside file must not be read", encoding="utf-8")
    real_lstat = Path.lstat
    real_read_text = Path.read_text
    read_attempts = []

    def lstat_with_journal_symlink(path):
        if path == journal:
            return SimpleNamespace(st_mode=stat.S_IFLNK)
        return real_lstat(path)

    def read_text_without_journal_follow(path, *args, **kwargs):
        if path == journal:
            read_attempts.append(path)
            raise AssertionError("symlink journal must not be opened")
        return real_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", lstat_with_journal_symlink)
    monkeypatch.setattr(Path, "read_text", read_text_without_journal_follow)
    _install_fake_worker(monkeypatch, step_path, stl_path)

    with pytest.raises(RuntimeError, match="SMART_SOLID_PUBLISH_JOURNAL_INVALID"):
        _run(step_path, stl_path)

    assert outside.read_text(encoding="utf-8") == "{}"
    assert not read_attempts
    assert step_path.read_bytes() == b"old-step"
    assert stl_path.read_bytes() == b"old-stl"
