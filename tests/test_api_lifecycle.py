import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery import api as api_module
from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import utc

pytestmark = pytest.mark.integration


def _insert_running_workflow(store):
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


def _workflow_status(store, workflow_id):
    with store.connect() as connection:
        return connection.execute(
            "SELECT status FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()[0]


def test_workspace_recovery_is_exclusive_and_restarts_after_clean_stop(tmp_path):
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
        assert _workflow_status(restarted.state.project_store, workflow_id) == "INTERRUPTED"


def test_api_lifespans_allow_distinct_workspaces(tmp_path):
    first = create_app(tmp_path / "first", token="A" * 48)
    second = create_app(tmp_path / "second", token="B" * 48)
    with TestClient(first), TestClient(second):
        assert first.state.project_store.root != second.state.project_store.root


def test_workspace_lock_is_shared_across_different_temp_roots(tmp_path, monkeypatch):
    first_temp = tmp_path / "temp-first"
    second_temp = tmp_path / "temp-second"
    first_temp.mkdir()
    second_temp.mkdir()
    monkeypatch.setattr(api_module.tempfile, "gettempdir", lambda: str(first_temp))
    workspace = tmp_path / "workspace"
    first = create_app(workspace, token="A" * 48)
    with TestClient(first):
        workflow_id = _insert_running_workflow(first.state.project_store)
        monkeypatch.setattr(api_module.tempfile, "gettempdir", lambda: str(second_temp))
        second = create_app(workspace, token="B" * 48)
        with pytest.raises(RuntimeError, match="API_WORKSPACE_ALREADY_RUNNING"):
            with TestClient(second):
                pass
        assert _workflow_status(first.state.project_store, workflow_id) == "RUNNING"


def test_workspace_lock_is_released_when_owner_process_dies(tmp_path):
    from scan2cad_recovery.api import _WorkspaceApiLock

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ready = tmp_path / "lock-ready"
    code = (
        "import pathlib, sys, time; "
        "from scan2cad_recovery.api import _WorkspaceApiLock; "
        "lock = _WorkspaceApiLock(pathlib.Path(sys.argv[1])); "
        "pathlib.Path(sys.argv[2]).write_text('ready'); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(workspace), str(ready)],
        cwd=Path(__file__).resolve().parents[1],
    )
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists(), f"lock owner exited with {process.poll()}"
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)

    deadline = time.monotonic() + 10
    while True:
        try:
            lock = _WorkspaceApiLock(workspace)
            break
        except RuntimeError as error:
            if time.monotonic() >= deadline:
                raise AssertionError("OS lock remained held after owner process exit") from error
            time.sleep(0.05)
    lock.close()
