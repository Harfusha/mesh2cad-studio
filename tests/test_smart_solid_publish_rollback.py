from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from scan2cad_recovery import job_objects, smart_cad_engine

pytestmark = pytest.mark.integration


def _install_fake_worker(monkeypatch):
    class Guard:
        def __init__(self, memory_budget_mb):
            assert memory_budget_mb == 0

        def assign_process(self, process):
            return True

        def close(self):
            pass

    class Process:
        def __init__(self, command, **_kwargs):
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


def test_publish_rollback_failure_keeps_every_original_backup(tmp_path, monkeypatch):
    step_path = tmp_path / "model.step"
    stl_path = tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")

    _install_fake_worker(monkeypatch)
    real_replace = smart_cad_engine.os.replace

    def fail_publish_and_restore(source, target):
        source_name = Path(source).name
        target_path = Path(target)
        if source_name == "model.stl" and target_path == stl_path:
            raise OSError("second export publish failed")
        if ".rollback-" in source_name:
            raise OSError("restore failed")
        return real_replace(source, target)

    monkeypatch.setattr(smart_cad_engine.os, "replace", fail_publish_and_restore)
    with pytest.raises(RuntimeError, match="SMART_SOLID_PUBLISH_ROLLBACK_FAILED") as error:
        smart_cad_engine._run_smart_solid_worker(
            [[0.0, 0.0, 0.0]],
            [[0, 0, 0]],
            {"all_components_watertight": False},
            step_path,
            stl_path,
        )

    backups = list(tmp_path.glob(".model.*.rollback-*"))
    assert len(backups) == 2
    assert {backup.read_bytes() for backup in backups} == {b"old-step", b"old-stl"}
    assert all(str(backup) in str(error.value) for backup in backups)
    assert not list(tmp_path.glob(".smart-solid-*"))


def test_failed_initial_backup_move_removes_empty_placeholder(tmp_path, monkeypatch):
    step_path = tmp_path / "model.step"
    stl_path = tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    _install_fake_worker(monkeypatch)
    real_replace = smart_cad_engine.os.replace

    def fail_first_backup(source, target):
        if Path(source) == step_path and ".rollback-" in Path(target).name:
            raise OSError("backup move failed")
        return real_replace(source, target)

    monkeypatch.setattr(smart_cad_engine.os, "replace", fail_first_backup)
    with pytest.raises(OSError, match="backup move failed"):
        smart_cad_engine._run_smart_solid_worker(
            [[0.0, 0.0, 0.0]],
            [[0, 0, 0]],
            {"all_components_watertight": False},
            step_path,
            stl_path,
        )
    assert step_path.read_bytes() == b"old-step"
    assert stl_path.read_bytes() == b"old-stl"
    assert not list(tmp_path.glob(".model.*.rollback-*"))
    assert not list(tmp_path.glob(".smart-solid-*"))


def test_successful_publish_removes_temporary_backups(tmp_path, monkeypatch):
    step_path = tmp_path / "model.step"
    stl_path = tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    _install_fake_worker(monkeypatch)
    result = smart_cad_engine._run_smart_solid_worker(
        [[0.0, 0.0, 0.0]],
        [[0, 0, 0]],
        {"all_components_watertight": False},
        step_path,
        stl_path,
    )
    assert result["solid_status"] == "OPEN_SURFACE"
    assert step_path.read_bytes() == b"new-step"
    assert stl_path.read_bytes() == b"new-stl"
    assert not list(tmp_path.glob(".model.*.rollback-*"))
