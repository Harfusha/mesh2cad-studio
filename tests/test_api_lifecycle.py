import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import Store, utc

pytestmark = pytest.mark.integration


def _insert_running_workflow(store: Store) -> str:
    project_id = "project-lifecycle-test"
    workflow_id = "workflow-lifecycle-test"
    now = utc()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Lifecycle test", 0, now),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                "ADAPTIVE_RECONSTRUCTION",
                "RUNNING",
                "FIT",
                json.dumps({"last_saved_stage": "FIT"}),
                now,
                now,
            ),
        )
    return workflow_id


def _workflow_status(store: Store, workflow_id: str) -> str:
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
    assert row is not None
    return str(row[0])


def test_workspace_recovery_is_exclusive_and_restarts_after_clean_stop(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    first = create_app(workspace, token="A" * 48)
    with TestClient(first):
        workflow_id = _insert_running_workflow(first.state.project_store)
        second = create_app(workspace, token="B" * 48)
        with pytest.raises(RuntimeError, match="API_WORKSPACE_ALREADY_RUNNING"):
            with TestClient(second):
                pass
        assert _workflow_status(first.state.project_store, workflow_id) == "RUNNING"

    restarted = create_app(workspace, token="C" * 48)
    with TestClient(restarted):
        assert (
            _workflow_status(restarted.state.project_store, workflow_id)
            == "INTERRUPTED"
        )


def test_new_process_recovers_mode_selected_adaptive_workflow(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    store = Store(workspace)
    now = utc()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-design-around", "Adaptive recovery", 1, now),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "workflow-design-around-adaptive",
                "project-design-around",
                "DESIGN_AROUND",
                "RUNNING",
                "FIT",
                json.dumps(
                    {"mode": "ADAPTIVE_RECONSTRUCTION", "last_saved_stage": "FIT"}
                ),
                now,
                now,
            ),
        )

    ready = tmp_path / "api-started"
    shutdown = tmp_path / "stop-api"
    token = "process-recovery-token-0123456789abcdef"
    code = """
import asyncio, sys
from pathlib import Path
from scan2cad_recovery.api import create_app
app = create_app(sys.argv[1], sys.argv[2])
async def main():
    async with app.router.lifespan_context(app):
        Path(sys.argv[3]).write_text("ready")
        while not Path(sys.argv[4]).exists():
            await asyncio.sleep(0.01)
asyncio.run(main())
"""
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(workspace), token, str(ready), str(shutdown)],
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    started = False
    stdout = stderr = ""
    try:
        deadline = time.monotonic() + 30
        while (
            not ready.exists()
            and process.poll() is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.02)
        started = ready.exists() and process.poll() is None
        if started:
            with store.connect() as connection:
                row = connection.execute(
                    "SELECT status,payload FROM workflows WHERE id=?",
                    ("workflow-design-around-adaptive",),
                ).fetchone()
                assert row is not None
                events = connection.execute(
                    "SELECT type,payload FROM events WHERE project_id=? ORDER BY rowid",
                    ("project-design-around",),
                ).fetchall()
            assert row["status"] == "INTERRUPTED"
            assert json.loads(row["payload"]) == {
                "last_saved_stage": "FIT",
                "mode": "ADAPTIVE_RECONSTRUCTION",
                "wf_status_before_interrupt": "REVIEW_REQUIRED",
            }
            assert [
                (event["type"], json.loads(event["payload"])) for event in events
            ] == [
                (
                    "RECONSTRUCTION_INTERRUPTED",
                    {
                        "workflow_id": "workflow-design-around-adaptive",
                        "reason": "SERVER_RESTARTED",
                        "last_saved_stage": "FIT",
                    },
                )
            ]
    finally:
        shutdown.write_text("stop")
        try:
            stdout, stderr = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate(timeout=5)
    assert started, (
        f"API child failed to start (exit {process.returncode}, stdout={stdout!r}, stderr={stderr!r})"
    )
    assert process.returncode == 0, f"API child failed to stop cleanly: {stderr!r}"


def test_api_lifespans_allow_distinct_workspaces(tmp_path: Path) -> None:
    first = create_app(tmp_path / "first", token="A" * 48)
    second = create_app(tmp_path / "second", token="B" * 48)
    with TestClient(first), TestClient(second):
        assert first.state.project_store.root != second.state.project_store.root


def test_workspace_lock_is_shared_across_different_temp_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_temp = tmp_path / "temp-first"
    second_temp = tmp_path / "temp-second"
    first_temp.mkdir()
    second_temp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(first_temp))
    workspace = tmp_path / "workspace"
    first = create_app(workspace, token="A" * 48)
    with TestClient(first):
        workflow_id = _insert_running_workflow(first.state.project_store)
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(second_temp))
        second = create_app(workspace, token="B" * 48)
        with pytest.raises(RuntimeError, match="API_WORKSPACE_ALREADY_RUNNING"):
            with TestClient(second):
                pass
        assert _workflow_status(first.state.project_store, workflow_id) == "RUNNING"


def test_workspace_lock_is_released_when_owner_process_dies(
    tmp_path: Path,
) -> None:
    from scan2cad_recovery.workspace_api_lock import WorkspaceApiLock

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ready = tmp_path / "lock-ready"
    code = """
import pathlib, sys, time
from scan2cad_recovery.workspace_api_lock import WorkspaceApiLock
lock = WorkspaceApiLock(pathlib.Path(sys.argv[1]))
pathlib.Path(sys.argv[2]).write_text("ready")
time.sleep(60)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(workspace), str(ready)],
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        startup_deadline = time.monotonic() + 10
        while (
            not ready.exists()
            and process.poll() is None
            and time.monotonic() < startup_deadline
        ):
            time.sleep(0.02)
        ready_before_cleanup = ready.exists()
        alive_at_deadline = process.poll() is None
    finally:
        if process.poll() is None:
            process.kill()
        stdout, stderr = process.communicate(timeout=5)
    assert ready_before_cleanup, (
        f"lock child not ready within 10s; alive_at_deadline={alive_at_deadline}, "
        f"exit={process.returncode}, stdout={stdout!r}, stderr={stderr!r}"
    )

    release_deadline = time.monotonic() + 10
    while True:
        try:
            lock = WorkspaceApiLock(workspace)
            break
        except RuntimeError as lock_error:
            if time.monotonic() >= release_deadline:
                raise AssertionError(
                    "OS lock remained held 10s after owner process exit"
                ) from lock_error
            time.sleep(0.05)
    lock.close()
