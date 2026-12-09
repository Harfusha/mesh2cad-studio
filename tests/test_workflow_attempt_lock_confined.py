from __future__ import annotations

import os
from pathlib import Path

import pytest

from scan2cad_recovery import path_policy, workflow_attempt_lock


pytestmark = pytest.mark.integration


def test_workflow_lock_confines_lock_directory_during_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    lock_dir = root / ".scan2cad-workflow-locks"
    moved_dir = root / "held-lock-directory"
    outside = tmp_path / "outside"
    outside.mkdir()
    real_open = path_policy.open_confined
    observed: dict[str, bool] = {
        "called": False,
        "rename_blocked": False,
        "renamed": False,
    }

    def race_lock_directory(
        path: str | Path,
        allowed_root: str | Path,
        flags: int,
        mode: int = 0o600,
    ) -> int:
        observed["called"] = True
        try:
            lock_dir.rename(moved_dir)
        except OSError:
            observed["rename_blocked"] = True
        else:
            observed["renamed"] = True
            lock_dir.symlink_to(outside, target_is_directory=True)
        try:
            return real_open(path, allowed_root, flags, mode)
        finally:
            if observed["renamed"]:
                lock_dir.unlink()
                moved_dir.rename(lock_dir)

    monkeypatch.setattr(path_policy, "open_confined", race_lock_directory)
    lock = None
    try:
        if os.name == "nt":
            lock = workflow_attempt_lock.WorkflowAttemptLock.acquire(root, "workflow")
            assert observed["called"] and observed["rename_blocked"]
        else:
            with pytest.raises(OSError):
                workflow_attempt_lock.WorkflowAttemptLock.acquire(root, "workflow")
            assert observed["called"] and observed["renamed"]
            assert list(outside.iterdir()) == []
    finally:
        if lock is not None:
            lock.release()
        if lock_dir.is_symlink():
            lock_dir.unlink()
        if moved_dir.exists() and not lock_dir.exists():
            moved_dir.rename(lock_dir)

    monkeypatch.setattr(path_policy, "open_confined", real_open)
    lock = workflow_attempt_lock.WorkflowAttemptLock.acquire(root, "workflow")
    lock.release()
