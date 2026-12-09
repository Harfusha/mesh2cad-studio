from __future__ import annotations

import os
from pathlib import Path

import pytest

from scan2cad_recovery import workflow_attempt_lock

pytestmark = pytest.mark.integration


@pytest.mark.skipif(os.name != "nt", reason="Windows directory handle cleanup")
def test_workflow_lock_closes_directory_guard_when_thread_setup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    moved = tmp_path / "moved-workspace"

    def fail_thread_lookup(_key: str) -> None:
        raise RuntimeError("synthetic thread-lock setup failure")

    monkeypatch.setattr(
        workflow_attempt_lock._thread_locks, "get", fail_thread_lookup
    )

    with pytest.raises(RuntimeError, match="synthetic thread-lock setup failure"):
        workflow_attempt_lock.WorkflowAttemptLock.acquire(workspace, "workflow")

    workspace.rename(moved)
    assert moved.is_dir()
