from __future__ import annotations

import json

import pytest


pytestmark = pytest.mark.integration


def test_rest_lifecycle_routes_are_scoped_by_workflow_family(tmp_path):
    from scan2cad_recovery.api import create_app

    app = create_app(tmp_path / "data", "lifecycle-contract-token-0123456789abcdef")
    paths = set(app.openapi()["paths"])

    assert "/api/v1/workflows/{wid}/pause" in paths
    assert "/api/v1/workflows/{wid}/resume" in paths
    assert "/api/v1/workflows/{wid}/cancel" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/resume" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/pause" not in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/cancel" not in paths


def test_cli_reconstruct_help_does_not_claim_durable_lifecycle_controls(capsys):
    from scan2cad_recovery.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert "--adaptive" in help_text
    for action in ("--pause", "--resume", "--cancel", "--recover"):
        assert action not in help_text


def test_adaptive_resume_rejects_non_adaptive_workflow_without_transition(
    tmp_path, monkeypatch
):
    from scan2cad_recovery.adaptive import workflow_service
    from scan2cad_recovery.store import Conflict, Store, utc

    store = Store(tmp_path / "data")
    now = utc()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-guided-resume", "Guided", 1, now),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "workflow-guided-resume",
                "project-guided-resume",
                "REVERSE_ENGINEERING",
                "PAUSED",
                "REQUEST_CALIBRATION",
                "{}",
                now,
                now,
            ),
        )
    monkeypatch.setattr(
        workflow_service,
        "run_adaptive_workflow_worker",
        lambda *_args: {"status": "RUNNING"},
    )

    with pytest.raises(Conflict, match="WORKFLOW_NOT_ADAPTIVE"):
        workflow_service.resume_adaptive_workflow(
            store, "project-guided-resume", "workflow-guided-resume", run_async=False
        )

    with store.connect() as connection:
        saved = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?",
            ("workflow-guided-resume",),
        ).fetchone()
    assert saved["status"] == "PAUSED"
    assert saved["payload"] == "{}"


def test_mcp_lifecycle_tools_skip_worker_backed_and_review_workflows(
    tmp_path, monkeypatch
):
    from scan2cad_recovery import mcp_server
    from scan2cad_recovery.store import Store, ident, utc

    data_dir = tmp_path / "mcp"
    store = Store(data_dir)
    monkeypatch.setattr(mcp_server, "_data_dir", data_dir)
    monkeypatch.setattr(mcp_server, "_store_instance", store)
    project_id = ident("project")
    now = utc()
    rows = (
        ("wf-guided", "REVERSE_ENGINEERING", "RUNNING", "{}"),
        (
            "wf-adaptive",
            "ADAPTIVE_RECONSTRUCTION",
            "RUNNING",
            '{"mode":"ADAPTIVE_RECONSTRUCTION"}',
        ),
        (
            "wf-adaptive-mode",
            "REVERSE_ENGINEERING",
            "RUNNING",
            '{"mode":"ADAPTIVE_RECONSTRUCTION"}',
        ),
        ("wf-smart", "SMART_GPU_RECONSTRUCTION", "RUNNING", "{}"),
        ("wf-cleaning", "FIXTURE_REMOVAL", "REVIEW_REQUIRED", "{}"),
    )
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Lifecycle", 1, now),
        )
        connection.executemany(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            [
                (workflow_id, project_id, kind, status, "step", payload, now, now)
                for workflow_id, kind, status, payload in rows
            ],
        )

    paused = mcp_server.workflow_pause(project_id)
    assert paused["status"] == "PAUSED"
    assert paused["workflow_ids"] == ["wf-guided"]
    resumed = mcp_server.workflow_resume(project_id)
    assert resumed["status"] == "RUNNING"
    assert resumed["workflow_ids"] == ["wf-guided"]
    cancelled = mcp_server.workflow_cancel(project_id)
    assert cancelled["status"] == "CANCELLED"
    assert cancelled["workflow_ids"] == ["wf-guided"]
    unsupported_only = mcp_server.workflow_cancel(project_id)
    assert unsupported_only == {
        "status": "NO_MATCHING_WORKFLOW",
        "project_id": project_id,
        "expected_status": ["RUNNING", "PAUSED", "WAITING_FOR_INPUT"],
    }

    with store.connect() as connection:
        statuses = {
            row["id"]: row["status"]
            for row in connection.execute(
                "SELECT id,status FROM workflows WHERE project_id=?", (project_id,)
            )
        }
        events = [
            (row["type"], json.loads(row["payload"]))
            for row in connection.execute(
                "SELECT type,payload FROM events WHERE project_id=? ORDER BY rowid",
                (project_id,),
            )
        ]
    assert statuses == {
        "wf-guided": "CANCELLED",
        "wf-adaptive": "RUNNING",
        "wf-adaptive-mode": "RUNNING",
        "wf-smart": "RUNNING",
        "wf-cleaning": "REVIEW_REQUIRED",
    }
    assert events == [
        ("WORKFLOW_PAUSED", {"workflow_ids": ["wf-guided"]}),
        ("WORKFLOW_RESUMED", {"workflow_ids": ["wf-guided"]}),
        ("WORKFLOW_CANCELLED", {"workflow_ids": ["wf-guided"]}),
    ]
