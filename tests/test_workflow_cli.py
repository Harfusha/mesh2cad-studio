from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import uvicorn

from scan2cad_recovery import launcher, workflow_cli
from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import utc

pytestmark = pytest.mark.unit


@pytest.fixture
def api_server():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            if self.headers.get("Authorization") != "Bearer cli-secret":
                status, body = 401, {"detail": {"code": "UNAUTHORIZED"}}
            else:
                workflow_id = "wf-adaptive" if "wf-adaptive" in self.path else "wf/1"
                status, body = 200, {
                    "workflow_id": workflow_id,
                    "project_id": "project/1",
                    "type": (
                        "ADAPTIVE_RECONSTRUCTION"
                        if workflow_id == "wf-adaptive"
                        else "SMART_GPU_RECONSTRUCTION"
                    ),
                    "status": "RUNNING",
                }
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            seen.append((self.path, self.headers.get("Authorization")))
            if "/bad-status/" in self.path:
                self.connection.sendall(b"bad status\r\n")
                self.close_connection = True
                return
            if "/redirect/" in self.path:
                self.send_response(307)
                self.send_header("Location", "http://192.0.2.1/steal")
                self.end_headers()
                return
            if "/slow/" in self.path:
                self.send_response(200)
                self.send_header("Content-Length", "8")
                self.end_headers()
                time.sleep(0.2)
                try:
                    self.wfile.write(b"too late")
                except OSError:
                    pass
                return
            if "/reset/" in self.path:
                self.send_response(200)
                self.send_header("Content-Length", "128")
                self.end_headers()
                self.connection.close()
                return
            if "/echo/" in self.path:
                secret = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
                status, body = 500, {"detail": {f"key {secret}": f"echo {secret}"}}
            elif self.headers.get("Authorization") != "Bearer cli-secret":
                status, body = 401, {"detail": {"code": "UNAUTHORIZED"}}
            elif "/adaptive/" in self.path:
                status, body = 409, {"detail": {"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"}}
            elif "/large/" in self.path:
                status, body = 200, {"data": "x" * (workflow_cli._MAX_RESPONSE_BYTES + 10)}
            else:
                action = self.path.rsplit("/", 1)[-1]
                status, body = {
                    "pause": (200, {"id": "wf/1", "status": "PAUSED"}),
                    "resume": (200, {"id": "wf/1", "status": "RUNNING"}),
                    "cancel": (200, {"id": "wf/1", "status": "CANCEL_REQUESTED"}),
                }.get(action, (409, {"detail": {"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"}}))
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", seen
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize("action,status", [("pause", "PAUSED"), ("resume", "RUNNING"), ("cancel", "CANCEL_REQUESTED")])
def test_workflow_action_passes_id_and_returns_server_status(api_server, monkeypatch, capsys, action, status):
    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    code = workflow_cli.main([action, "wf/1", "--endpoint", endpoint])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"http_status": 200, "body": {"id": "wf/1", "status": status}}
    assert seen == [(f"/api/v1/workflows/wf%2F1/{action}", "Bearer cli-secret")]


def test_server_error_and_auth_status_are_preserved(api_server, monkeypatch, capsys):
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "wrong-token")

    assert workflow_cli.main(["pause", "missing", "--endpoint", endpoint]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "http_status": 401,
        "body": {"detail": {"code": "UNAUTHORIZED"}},
    }


def test_adaptive_unsupported_error_is_preserved(api_server, monkeypatch):
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    status, result = workflow_cli._request(endpoint, "cli-secret", "adaptive", "pause")
    assert status == 1
    assert result["body"] == {"detail": {"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"}}


@pytest.mark.parametrize(
    "action,status",
    [("pause", "PAUSED"), ("resume", "RUNNING"), ("cancel", "CANCEL_REQUESTED")],
)
def test_mcp_targeted_workflow_uses_authenticated_api_owner(
    api_server, monkeypatch, action, status
):
    from scan2cad_recovery import mcp_server

    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", endpoint)
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    result = getattr(mcp_server, f"workflow_{action}")("project/1", "wf/1")

    assert result == {"id": "wf/1", "status": status, "project_id": "project/1"}
    assert seen == [
        ("/api/v1/projects/project%2F1/workflows/wf%2F1", "Bearer cli-secret"),
        (f"/api/v1/workflows/wf%2F1/{action}", "Bearer cli-secret"),
    ]


def test_mcp_targeted_workflow_checks_project_before_control(api_server, monkeypatch):
    from scan2cad_recovery import mcp_server

    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", endpoint)
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    result = mcp_server.workflow_cancel("other-project", "wf/1")

    assert result == {
        "status": "PROJECT_OR_WORKFLOW_NOT_FOUND",
        "project_id": "other-project",
    }
    assert len(seen) == 1
    assert seen[0][0] == "/api/v1/projects/other-project/workflows/wf%2F1"


def test_mcp_targeted_workflow_rejects_non_smart_type(api_server, monkeypatch):
    from scan2cad_recovery import mcp_server

    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", endpoint)
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    result = mcp_server.workflow_cancel("project/1", "wf-adaptive")

    assert result == {
        "status": "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE",
        "project_id": "project/1",
        "workflow_id": "wf-adaptive",
        "type": "ADAPTIVE_RECONSTRUCTION",
    }
    assert len(seen) == 1


def test_mcp_redacts_token_in_unexpected_workflow_type(monkeypatch):
    from scan2cad_recovery import mcp_server

    monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", "http://127.0.0.1:8000")
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    monkeypatch.setattr(
        workflow_cli,
        "_request",
        lambda *_args, **_kwargs: (0, {"body": {
            "project_id": "project", "workflow_id": "workflow", "type": "cli-secret",
        }}),
    )

    result = mcp_server.workflow_cancel("project", "workflow")
    assert result["status"] == "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE"
    assert "cli-secret" not in json.dumps(result)


def test_mcp_targeted_workflow_fails_closed_without_api_config(monkeypatch):
    from scan2cad_recovery import mcp_server

    monkeypatch.delenv("SCAN2CAD_API_ENDPOINT", raising=False)
    monkeypatch.delenv("SCAN2CAD_SESSION_TOKEN", raising=False)

    assert mcp_server.workflow_pause("project/1", "wf/1") == {
        "status": "API_CONTROL_UNAVAILABLE",
        "code": "API_CREDENTIALS_REQUIRED",
    }


@pytest.mark.parametrize("endpoint", [
    "http://example.com:8000",
    "http://127.0.0.1",
    "https://127.0.0.1:8000",
    "http://localhost:8000",
    "http://user:secret@127.0.0.1:8000",
    "http://127.0.0.1:8000/base",
    "http://127.0.0.1:8000?query=1",
    "http://127.0.0.1:8000#fragment",
])
def test_rejects_non_verified_loopback_endpoint(endpoint, monkeypatch):
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "secret")
    with pytest.raises(SystemExit) as failure:
        workflow_cli.main(["pause", "wf", "--endpoint", endpoint])
    assert failure.value.code == 2


def test_redirect_does_not_forward_token(api_server, monkeypatch, capsys):
    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    assert workflow_cli._request(endpoint, "cli-secret", "redirect", "pause")[0] == 1
    assert seen == [("/api/v1/workflows/redirect/pause", "Bearer cli-secret")]
    assert "cli-secret" not in capsys.readouterr().out


def test_token_missing_and_never_printed(monkeypatch, capsys):
    monkeypatch.delenv("SCAN2CAD_SESSION_TOKEN", raising=False)
    assert workflow_cli.main(["pause", "wf", "--endpoint", "http://127.0.0.1:8000"]) == 2
    captured = capsys.readouterr()
    assert "SCAN2CAD_SESSION_TOKEN is required" in captured.err
    assert "Bearer" not in captured.err


def test_server_response_cannot_echo_token(api_server, monkeypatch, capsys):
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    assert workflow_cli.main(["pause", "echo", "--endpoint", endpoint]) == 1
    output = capsys.readouterr().out
    assert "cli-secret" not in output
    assert "[REDACTED]" in output


@pytest.mark.parametrize("secret", ['quote"and\\slash', "séc-ret"])
def test_escaped_token_is_redacted_from_error_body_keys_and_values(api_server, monkeypatch, capsys, secret):
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", secret)

    assert workflow_cli.main(["pause", "echo", "--endpoint", endpoint]) == 1
    output = capsys.readouterr().out
    assert secret not in output
    assert "[REDACTED]" in output


@pytest.mark.parametrize("secret", ["token\rvalue", "token\nvalue"])
def test_token_line_break_is_rejected_without_traceback_or_leak(monkeypatch, capsys, secret):
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", secret)

    assert workflow_cli.main(["pause", "wf", "--endpoint", "http://127.0.0.1:8000"]) == 2
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    assert "invalid line breaks" in output.err


@pytest.mark.parametrize("secret", ["token\u0100", "token🔑"])
def test_unsupported_unicode_token_is_rejected_without_traceback_or_leak(monkeypatch, capsys, secret):
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", secret)

    assert workflow_cli.main(["pause", "wf", "--endpoint", "http://127.0.0.1:8000"]) == 2
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    assert "unsupported characters" in output.err


def test_oversized_response_is_bounded_and_reported(api_server, monkeypatch, capsys):
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    assert workflow_cli.main(["pause", "large", "--endpoint", endpoint]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "http_status": 200,
        "error": "RESPONSE_TOO_LARGE",
        "max_bytes": workflow_cli._MAX_RESPONSE_BYTES,
    }


@pytest.mark.parametrize("workflow_id,error", [("slow", "READ_TIMEOUT"), ("reset", "CONNECTION_ERROR"), ("bad-status", "CONNECTION_ERROR")])
def test_read_timeout_and_connection_reset_are_bounded(api_server, monkeypatch, capsys, workflow_id, error):
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    monkeypatch.setattr(workflow_cli, "_HTTP_TIMEOUT_SECONDS", 0.05)

    assert workflow_cli.main(["pause", workflow_id, "--endpoint", endpoint]) == 3
    assert json.loads(capsys.readouterr().out) == {"error": error}


@pytest.mark.parametrize("action", ["pause", "cancel"])
def test_project_option_is_rejected_for_non_resume(action, monkeypatch):
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    with pytest.raises(SystemExit) as failure:
        workflow_cli.main([action, "wf", "--endpoint", "http://127.0.0.1:8000", "--project", "p"])
    assert failure.value.code == 2


def test_launcher_dispatches_workflow(monkeypatch):
    monkeypatch.setattr(workflow_cli, "main", lambda args: args)
    assert launcher.main(["workflow", "pause", "wf-1"]) == ["pause", "wf-1"]


def test_endpoint_is_required():
    with pytest.raises(SystemExit) as failure:
        workflow_cli.main(["pause", "wf"])
    assert failure.value.code == 2


def test_proxy_environment_cannot_intercept_bearer_request(api_server, monkeypatch):
    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://192.0.2.1:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)

    assert workflow_cli.main(["pause", "wf-1", "--endpoint", endpoint]) == 0
    assert seen == [("/api/v1/workflows/wf-1/pause", "Bearer cli-secret")]


@pytest.mark.integration
def test_cli_uses_real_app_lifecycle_routes(tmp_path, monkeypatch, capsys):
    token = "workflow-cli-integration-token-1234567890"
    worker_called = threading.Event()
    worker_calls = []

    def simulated_adaptive_worker(_store, project_id, workflow_id):
        worker_calls.append((project_id, workflow_id))
        worker_called.set()
        return {"workflow_id": workflow_id, "status": "RUNNING", "resume_mode": "PENDING"}

    from scan2cad_recovery.adaptive import workflow_service

    monkeypatch.setattr(workflow_service, "run_adaptive_workflow_worker", simulated_adaptive_worker)
    app = create_app(tmp_path / "store", token)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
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
        with store.transaction() as connection:
            now = utc()
            connection.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                ("project-cli", "Workflow CLI integration", 0, now),
            )
            connection.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                ("project-other", "Other project", 0, now),
            )
            for workflow_id, workflow_type in (
                ("wf-normal", "REVERSE_ENGINEERING"),
                ("wf-adaptive", "ADAPTIVE_RECONSTRUCTION"),
                ("wf-smart", "SMART_GPU_RECONSTRUCTION"),
            ):
                connection.execute(
                    "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (
                        workflow_id,
                        "project-cli",
                        workflow_type,
                        "PAUSED"
                        if workflow_id in ("wf-adaptive", "wf-smart")
                        else "RUNNING",
                        "step",
                        "{}",
                        now,
                        now,
                    ),
                )
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                ("wf-resume", "project-cli", "ADAPTIVE_RECONSTRUCTION", "INTERRUPTED", "step", "{}", now, now),
            )
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                ("wf-foreign", "project-other", "ADAPTIVE_RECONSTRUCTION", "INTERRUPTED", "step", "{}", now, now),
            )
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                ("wf-smart-other", "project-other", "SMART_GPU_RECONSTRUCTION", "PAUSED", "step", "{}", now, now),
            )

        monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", token)
        monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", endpoint)
        for action, expected in (("pause", "PAUSED"), ("resume", "RUNNING"), ("cancel", "CANCELLED")):
            assert workflow_cli.main([action, "wf-normal", "--endpoint", endpoint]) == 0
            assert json.loads(capsys.readouterr().out) == {
                "http_status": 200,
                "body": {"id": "wf-normal", "status": expected},
            }

        for action, expected in (
            ("pause", "WORKFLOW_LIFECYCLE_UNSUPPORTED"),
            ("resume", "WORKFLOW_LIFECYCLE_UNSUPPORTED"),
            ("cancel", "WORKFLOW_LIFECYCLE_UNSUPPORTED"),
        ):
            assert workflow_cli.main([action, "wf-adaptive", "--endpoint", endpoint]) == 1
            assert json.loads(capsys.readouterr().out) == {
                "http_status": 409,
                "body": {"detail": {"code": expected}},
            }

        assert workflow_cli.main(
            ["resume", "wf-resume", "--endpoint", endpoint, "--project", "project-cli"]
        ) == 0
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 200,
            "body": {
                "workflow_id": "wf-resume",
                "project_id": "project-cli",
                "status": "RUNNING",
                "current_step": "RESUME_PENDING",
                "resume_mode": "PENDING",
            },
        }

        from scan2cad_recovery import mcp_server

        assert mcp_server.workflow_cancel("project-cli", "wf-smart") == {
            "id": "wf-smart",
            "status": "CANCELLED",
            "project_id": "project-cli",
        }
        assert mcp_server.workflow_cancel("project-cli", "wf-smart-other") == {
            "status": "PROJECT_OR_WORKFLOW_NOT_FOUND",
            "project_id": "project-cli",
        }
        assert mcp_server.workflow_cancel("project-cli", "wf-adaptive") == {
            "status": "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE",
            "project_id": "project-cli",
            "workflow_id": "wf-adaptive",
            "type": "ADAPTIVE_RECONSTRUCTION",
        }
        with store.connect() as connection:
            smart_status = connection.execute(
                "SELECT status FROM workflows WHERE id='wf-smart'"
            ).fetchone()[0]
            smart_events = []
            for row in connection.execute(
                "SELECT type,payload FROM events WHERE project_id='project-cli'"
            ):
                payload = json.loads(row["payload"])
                if payload.get("workflow_id") == "wf-smart":
                    smart_events.append((row["type"], payload))
            adaptive_status = connection.execute(
                "SELECT status FROM workflows WHERE id='wf-adaptive'"
            ).fetchone()[0]
            foreign_smart_status = connection.execute(
                "SELECT status FROM workflows WHERE id='wf-smart-other'"
            ).fetchone()[0]
        assert smart_status == "CANCELLED"
        assert smart_events == [
            (
                "RECONSTRUCTION_CANCELLED",
                {"workflow_id": "wf-smart", "last_saved_stage": None},
            )
        ]
        assert adaptive_status == "PAUSED"
        assert foreign_smart_status == "PAUSED"
        assert worker_called.wait(2)
        assert worker_calls == [("project-cli", "wf-resume")]

        for project_id, workflow_id, expected in (
            ("project-other", "wf-resume", "WORKFLOW_NOT_FOUND"),
            ("project-cli", "wf-foreign", "WORKFLOW_NOT_FOUND"),
            ("missing-project", "wf-resume", "PROJECT_NOT_FOUND"),
        ):
            assert workflow_cli.main(
                ["resume", workflow_id, "--endpoint", endpoint, "--project", project_id]
            ) == 1
            assert json.loads(capsys.readouterr().out) == {
                "http_status": 404,
                "body": {"error": {"code": expected}},
            }

        assert workflow_cli.main(
            ["resume", "wf-resume", "--endpoint", endpoint, "--project", "project-cli"]
        ) == 1
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 409,
            "body": {"error": {"code": "WORKFLOW_ALREADY_RUNNING"}},
        }

        with store.connect() as connection:
            statuses = {
                row["id"]: row["status"]
                for row in connection.execute("SELECT id,status FROM workflows")
            }
        assert statuses == {
            "wf-normal": "CANCELLED",
            "wf-adaptive": "PAUSED",
            "wf-smart": "CANCELLED",
            "wf-resume": "RUNNING",
            "wf-foreign": "INTERRUPTED",
            "wf-smart-other": "PAUSED",
        }
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        assert not thread.is_alive()


@pytest.mark.integration
def test_mcp_stdio_smart_workflow_cancel_uses_real_api(tmp_path):
    import asyncio
    import os
    import sys
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from conftest import ROOT
    from scan2cad_recovery.store import Store

    data_dir = tmp_path / "mcp-api-store"
    token = "mcp-stdio-integration-token-1234567890"
    store = Store(data_dir)
    now = utc()
    with store.transaction() as connection:
        connection.executemany(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            [
                ("project-main", "Main", 0, now),
                ("project-other", "Other", 0, now),
            ],
        )
        connection.executemany(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            [
                ("wf-smart", "project-main", "SMART_GPU_RECONSTRUCTION", "PAUSED", "scan_loaded", "{}", now, now),
                ("wf-smart-other", "project-other", "SMART_GPU_RECONSTRUCTION", "PAUSED", "scan_loaded", "{}", now, now),
                ("wf-adaptive", "project-main", "ADAPTIVE_RECONSTRUCTION", "PAUSED", "step", "{}", now, now),
            ],
        )

    app = create_app(data_dir, token)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}"
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    child_pid_file = tmp_path / "mcp-child.pid"
    sitecustomize_dir = tmp_path / "mcp-child-instrument"
    sitecustomize_dir.mkdir()
    (sitecustomize_dir / "sitecustomize.py").write_text(
        "import os\n"
        "from pathlib import Path\n"
        f"Path({json.dumps(str(child_pid_file))}).write_text(str(os.getpid()), encoding='ascii')\n",
        encoding="utf-8",
    )
    child_env = {
        "PYTHONPATH": os.pathsep.join((str(sitecustomize_dir), str(ROOT))),
        "SCAN2CAD_API_ENDPOINT": endpoint,
        "SCAN2CAD_SESSION_TOKEN": token,
    }

    async def exercise_stdio():
        child_handle = None
        kernel = None
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_dir)],
            cwd=ROOT,
            env=child_env,
        )
        try:
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(
                    read_stream,
                    write_stream,
                    read_timeout_seconds=timedelta(seconds=45),
                ) as session:
                    await session.initialize()
                    assert child_pid_file.is_file(), "MCP stdio child did not report its PID"
                    child_pid = int(child_pid_file.read_text(encoding="ascii"))
                    if os.name == "nt":
                        import ctypes
                        from ctypes import wintypes

                        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
                        kernel.OpenProcess.restype = wintypes.HANDLE
                        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
                        kernel.WaitForSingleObject.restype = wintypes.DWORD
                        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
                        kernel.CloseHandle.restype = wintypes.BOOL
                        child_handle = kernel.OpenProcess(0x00100000, False, child_pid)
                        assert child_handle, "Could not open MCP child for exit verification"
                    cancel = await session.call_tool(
                        "workflow_cancel",
                        {"project_id": "project-main", "workflow_id": "wf-smart"},
                    )
                    assert not cancel.isError and cancel.content, cancel
                    assert json.loads(cancel.content[0].text) == {
                        "id": "wf-smart",
                        "status": "CANCELLED",
                        "project_id": "project-main",
                    }
                    foreign = await session.call_tool(
                        "workflow_cancel",
                        {"project_id": "project-main", "workflow_id": "wf-smart-other"},
                    )
                    assert not foreign.isError and foreign.content, foreign
                    assert json.loads(foreign.content[0].text) == {
                        "status": "PROJECT_OR_WORKFLOW_NOT_FOUND",
                        "project_id": "project-main",
                    }
                    wrong_type = await session.call_tool(
                        "workflow_cancel",
                        {"project_id": "project-main", "workflow_id": "wf-adaptive"},
                    )
                    assert not wrong_type.isError and wrong_type.content, wrong_type
                    assert json.loads(wrong_type.content[0].text)["status"] == (
                        "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE"
                    )
        finally:
            if child_handle:
                try:
                    assert kernel.WaitForSingleObject(child_handle, 5000) == 0, (
                        f"MCP stdio child process {child_pid} survived transport shutdown"
                    )
                finally:
                    kernel.CloseHandle(child_handle)
            elif os.name != "nt" and child_pid_file.is_file():
                child_pid = int(child_pid_file.read_text(encoding="ascii"))
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        os.kill(child_pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.05)
                else:
                    pytest.fail(f"MCP stdio child process {child_pid} survived transport shutdown")

    try:
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        asyncio.run(exercise_stdio())
        with store.connect() as connection:
            statuses = {
                row["id"]: row["status"]
                for row in connection.execute("SELECT id,status FROM workflows")
            }
            events = [
                (row["type"], json.loads(row["payload"]))
                for row in connection.execute(
                    "SELECT type,payload FROM events WHERE project_id='project-main'"
                )
                if json.loads(row["payload"]).get("workflow_id") == "wf-smart"
            ]
        assert statuses == {
            "wf-smart": "CANCELLED",
            "wf-smart-other": "PAUSED",
            "wf-adaptive": "PAUSED",
        }
        assert events == [
            (
                "RECONSTRUCTION_CANCELLED",
                {"workflow_id": "wf-smart", "last_saved_stage": None},
            )
        ]
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        assert not thread.is_alive()
