from __future__ import annotations

import json
import socket
import threading
import time
from urllib.request import Request, urlopen

import pytest
import uvicorn

from scan2cad_recovery import workflow_cli
from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import utc


pytestmark = pytest.mark.integration


def test_interrupted_workflow_cancel_has_equivalent_rest_cli_mcp_state(
    tmp_path, monkeypatch, capsys
):
    from scan2cad_recovery import api, mcp_server

    token = "surface-parity-token-0123456789abcdef"
    data_dir = tmp_path / "store"
    studio_root = tmp_path / "web"
    studio_root.mkdir()
    (studio_root / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(api, "resolve_studio_web_root", lambda *_args: studio_root)
    app = create_app(data_dir, token)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}"
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started

        store = app.state.project_store
        project_id = "project-surface-parity"
        workflow_ids = ("wf-rest", "wf-cli", "wf-mcp")
        now = utc()
        payload = {
            "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
            "operator_note": "keep checkpoint context",
            "_scan_to_cad_claim": {"token": "expired-claim"},
        }
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                (project_id, "Surface parity", 0, now),
            )
            connection.executemany(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                [
                    (
                        workflow_id,
                        project_id,
                        "REVERSE_ENGINEERING",
                        "INTERRUPTED",
                        "saved_stage",
                        json.dumps(payload),
                        now,
                        now,
                    )
                    for workflow_id in workflow_ids
                ],
            )

        monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", token)
        monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", endpoint)
        monkeypatch.setattr(mcp_server, "_store_instance", store)
        monkeypatch.setattr(mcp_server, "_data_dir", data_dir)

        response = urlopen(
            Request(
                f"{endpoint}/api/v1/workflows/wf-rest/cancel",
                data=b"",
                headers={"Authorization": f"Bearer {token}"},
                method="POST",
            ),
            timeout=10,
        )
        assert json.loads(response.read()) == {"id": "wf-rest", "status": "CANCELLED"}

        assert workflow_cli.main(["cancel", "wf-cli", "--endpoint", endpoint]) == 0
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 200,
            "body": {"id": "wf-cli", "status": "CANCELLED"},
        }

        assert mcp_server.workflow_cancel(project_id) == {
            "status": "CANCELLED",
            "project_id": project_id,
            "workflow_ids": ["wf-mcp"],
        }

        with store.connect() as connection:
            rows = connection.execute(
                "SELECT id,status,current_step,payload FROM workflows WHERE project_id=? ORDER BY id",
                (project_id,),
            ).fetchall()
            events = connection.execute(
                "SELECT type,payload FROM events WHERE project_id=? ORDER BY rowid",
                (project_id,),
            ).fetchall()

        assert {row["id"]: row["status"] for row in rows} == {
            workflow_id: "CANCELLED" for workflow_id in workflow_ids
        }
        for row in rows:
            assert row["current_step"] == "saved_stage"
            assert json.loads(row["payload"]) == {
                "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
                "operator_note": "keep checkpoint context",
            }
        normalized_events = []
        for event in events:
            event_payload = json.loads(event["payload"])
            workflow_id = event_payload.get("workflow_id")
            if workflow_id is None:
                assert len(event_payload["workflow_ids"]) == 1
                workflow_id = event_payload["workflow_ids"][0]
            normalized_events.append((event["type"], workflow_id))
        assert normalized_events == [
            ("WORKFLOW_CANCELLED", "wf-rest"),
            ("WORKFLOW_CANCELLED", "wf-cli"),
            ("WORKFLOW_CANCELLED", "wf-mcp"),
        ]
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        assert not thread.is_alive()
