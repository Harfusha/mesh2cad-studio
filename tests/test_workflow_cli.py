from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import httpx
from mcp.types import TextContent
import pytest
import uvicorn

from scan2cad_recovery import launcher, workflow_cli
from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import utc

pytestmark = pytest.mark.unit


@pytest.fixture
def api_server() -> Iterator[tuple[str, list[tuple[str, str | None]]]]:
    seen: list[tuple[str, str | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append((self.path, self.headers.get("Authorization")))
            status: int
            body: dict[str, Any]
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

        def do_POST(self) -> None:
            seen.append((self.path, self.headers.get("Authorization")))
            status: int
            body: dict[str, Any]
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
            elif "/adaptive/" in self.path and "/projects/" not in self.path:
                status, body = 409, {"detail": {"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"}}
            elif "/projects/" in self.path:
                workflow_id = "wf-adaptive"
                status, body = 200, {
                    "workflow_id": workflow_id,
                    "status": "CANCELLED",
                }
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

        def log_message(self, _format: str, *args: object) -> None:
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
def test_workflow_action_passes_id_and_returns_server_status(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    action: str,
    status: str,
) -> None:
    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    code = workflow_cli.main([action, "wf/1", "--endpoint", endpoint])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"http_status": 200, "body": {"id": "wf/1", "status": status}}
    assert seen == [(f"/api/v1/workflows/wf%2F1/{action}", "Bearer cli-secret")]


def test_server_error_and_auth_status_are_preserved(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "wrong-token")

    assert workflow_cli.main(["pause", "missing", "--endpoint", endpoint]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "http_status": 401,
        "body": {"detail": {"code": "UNAUTHORIZED"}},
    }


def test_adaptive_unsupported_error_is_preserved(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    status, result = workflow_cli._request(endpoint, "cli-secret", "adaptive", "pause")
    assert status == 1
    assert isinstance(result, dict)
    assert result["body"] == {"detail": {"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"}}


@pytest.mark.parametrize(
    "action,status",
    [("pause", "PAUSED"), ("resume", "RUNNING"), ("cancel", "CANCEL_REQUESTED")],
)
def test_mcp_targeted_workflow_uses_authenticated_api_owner(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    status: str,
) -> None:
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


def test_mcp_targeted_workflow_checks_project_before_control(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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


def test_mcp_targeted_adaptive_workflow_uses_project_route(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import mcp_server

    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", endpoint)
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    result = mcp_server.workflow_cancel("project/1", "wf-adaptive")

    assert result == {
        "workflow_id": "wf-adaptive",
        "status": "CANCELLED",
        "project_id": "project/1",
    }
    assert seen == [
        ("/api/v1/projects/project%2F1/workflows/wf-adaptive", "Bearer cli-secret"),
        ("/api/v1/projects/project%2F1/workflows/wf-adaptive/cancel", "Bearer cli-secret"),
    ]


def test_mcp_redacts_token_in_unexpected_workflow_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scan2cad_recovery import mcp_server

    monkeypatch.setenv("SCAN2CAD_API_ENDPOINT", "http://127.0.0.1:8000")
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    def request(
        _endpoint: str,
        _token: str,
        _workflow_id: str,
        _action: str,
        _project_id: str | None = None,
        *,
        method: str = "POST",
    ) -> tuple[int, dict[str, Any]]:
        if method == "GET":
            return 0, {"body": {
                "project_id": "project", "workflow_id": "workflow", "type": "cli-secret",
            }}
        return 1, {"http_status": 409, "body": {"detail": {"code": "WORKFLOW_NOT_ADAPTIVE"}}}

    monkeypatch.setattr(workflow_cli, "_request", request)

    result = mcp_server.workflow_cancel("project", "workflow")
    assert result["status"] == "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE"
    assert "cli-secret" not in json.dumps(result)


def test_mcp_targeted_workflow_fails_closed_without_api_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
def test_rejects_non_verified_loopback_endpoint(
    endpoint: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "secret")
    with pytest.raises(SystemExit) as failure:
        workflow_cli.main(["pause", "wf", "--endpoint", endpoint])
    assert failure.value.code == 2


def test_redirect_does_not_forward_token(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    assert workflow_cli._request(endpoint, "cli-secret", "redirect", "pause")[0] == 1
    assert seen == [("/api/v1/workflows/redirect/pause", "Bearer cli-secret")]
    assert "cli-secret" not in capsys.readouterr().out


def test_token_missing_and_never_printed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("SCAN2CAD_SESSION_TOKEN", raising=False)
    assert workflow_cli.main(["pause", "wf", "--endpoint", "http://127.0.0.1:8000"]) == 2
    captured = capsys.readouterr()
    assert "SCAN2CAD_SESSION_TOKEN is required" in captured.err
    assert "Bearer" not in captured.err


def test_server_response_cannot_echo_token(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    assert workflow_cli.main(["pause", "echo", "--endpoint", endpoint]) == 1
    output = capsys.readouterr().out
    assert "cli-secret" not in output
    assert "[REDACTED]" in output


@pytest.mark.parametrize("secret", ['quote"and\\slash', "séc-ret"])
def test_escaped_token_is_redacted_from_error_body_keys_and_values(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    secret: str,
) -> None:
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", secret)

    assert workflow_cli.main(["pause", "echo", "--endpoint", endpoint]) == 1
    output = capsys.readouterr().out
    assert secret not in output
    assert "[REDACTED]" in output


@pytest.mark.parametrize("secret", ["token\rvalue", "token\nvalue"])
def test_token_line_break_is_rejected_without_traceback_or_leak(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    secret: str,
) -> None:
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", secret)

    assert workflow_cli.main(["pause", "wf", "--endpoint", "http://127.0.0.1:8000"]) == 2
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    assert "invalid line breaks" in output.err


@pytest.mark.parametrize("secret", ["token\u0100", "token🔑"])
def test_unsupported_unicode_token_is_rejected_without_traceback_or_leak(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    secret: str,
) -> None:
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", secret)

    assert workflow_cli.main(["pause", "wf", "--endpoint", "http://127.0.0.1:8000"]) == 2
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    assert "unsupported characters" in output.err


def test_oversized_response_is_bounded_and_reported(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")

    assert workflow_cli.main(["pause", "large", "--endpoint", endpoint]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "http_status": 200,
        "error": "RESPONSE_TOO_LARGE",
        "max_bytes": workflow_cli._MAX_RESPONSE_BYTES,
    }


@pytest.mark.parametrize("workflow_id,error", [("slow", "READ_TIMEOUT"), ("reset", "CONNECTION_ERROR"), ("bad-status", "CONNECTION_ERROR")])
def test_read_timeout_and_connection_reset_are_bounded(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    workflow_id: str,
    error: str,
) -> None:
    endpoint, _seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    monkeypatch.setattr(workflow_cli, "_HTTP_TIMEOUT_SECONDS", 0.05)

    assert workflow_cli.main(["pause", workflow_id, "--endpoint", endpoint]) == 3
    assert json.loads(capsys.readouterr().out) == {"error": error}


@pytest.mark.parametrize("action", ["pause", "cancel"])
def test_project_option_targets_adaptive_lifecycle_routes(
    action: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    seen = []

    def request(
        _endpoint: str,
        token: str,
        workflow_id: str,
        selected_action: str,
        project_id: str | None = None,
    ) -> tuple[int, dict[str, str]]:
        seen.append((token, workflow_id, selected_action, project_id))
        return 0, {"workflow_id": workflow_id, "status": "CANCELLED"}

    monkeypatch.setattr(workflow_cli, "_request", request)
    assert workflow_cli.main(
        [action, "wf", "--endpoint", "http://127.0.0.1:8000", "--project", "p"]
    ) == 0
    assert seen == [("cli-secret", "wf", action, "p")]
    assert json.loads(capsys.readouterr().out) == {"workflow_id": "wf", "status": "CANCELLED"}


def test_launcher_dispatches_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workflow_cli, "main", lambda args: args)
    dispatch = cast(Any, launcher.main)
    assert dispatch(["workflow", "pause", "wf-1"]) == ["pause", "wf-1"]


def test_endpoint_is_required() -> None:
    with pytest.raises(SystemExit) as failure:
        workflow_cli.main(["pause", "wf"])
    assert failure.value.code == 2


def test_proxy_environment_cannot_intercept_bearer_request(
    api_server: tuple[str, list[tuple[str, str | None]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint, seen = api_server
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "cli-secret")
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://192.0.2.1:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)

    assert workflow_cli.main(["pause", "wf-1", "--endpoint", endpoint]) == 0
    assert seen == [("/api/v1/workflows/wf-1/pause", "Bearer cli-secret")]


@pytest.mark.integration
def test_cli_uses_real_app_lifecycle_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    token = "workflow-cli-integration-token-1234567890"
    worker_called = threading.Event()
    worker_calls: list[tuple[str, str]] = []

    def simulated_adaptive_worker(
        _store: Any, project_id: str, workflow_id: str
    ) -> dict[str, str]:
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
                ("wf-adaptive-running", "ADAPTIVE_RECONSTRUCTION"),
                ("wf-mcp-adaptive-running", "ADAPTIVE_RECONSTRUCTION"),
                ("wf-smart", "SMART_GPU_RECONSTRUCTION"),
                ("wf-smart-cli", "SMART_GPU_RECONSTRUCTION"),
            ):
                connection.execute(
                    "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (
                        workflow_id,
                        "project-cli",
                        workflow_type,
                        "PAUSED"
                        if workflow_id in ("wf-adaptive", "wf-smart", "wf-smart-cli")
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
                (
                    "wf-adaptive-mode",
                    "project-cli",
                    "DESIGN_AROUND",
                    "PAUSED",
                    "ADAPTIVE_RECONSTRUCTION",
                    json.dumps({"mode": "ADAPTIVE_RECONSTRUCTION"}),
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

        for action in ("pause", "resume", "cancel"):
            assert workflow_cli.main([action, "wf-adaptive", "--endpoint", endpoint]) == 1
            assert json.loads(capsys.readouterr().out) == {
                "http_status": 409,
                "body": {"detail": {"code": "WORKFLOW_LIFECYCLE_UNSUPPORTED"}},
            }

        for action, expected in (("pause", "PAUSE_REQUESTED"), ("cancel", "CANCEL_REQUESTED")):
            assert workflow_cli.main(
                [action, "wf-adaptive-running", "--endpoint", endpoint, "--project", "project-cli"]
            ) == 0
            assert json.loads(capsys.readouterr().out) == {
                "http_status": 200,
                "body": {"workflow_id": "wf-adaptive-running", "status": expected},
            }
        assert workflow_cli.main(
            ["cancel", "wf-adaptive", "--endpoint", endpoint, "--project", "project-cli"]
        ) == 0
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 200,
            "body": {"workflow_id": "wf-adaptive", "status": "CANCELLED"},
        }
        assert workflow_cli.main(
            ["cancel", "wf-adaptive-mode", "--endpoint", endpoint, "--project", "project-cli"]
        ) == 0
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 200,
            "body": {"workflow_id": "wf-adaptive-mode", "status": "CANCELLED"},
        }
        assert workflow_cli.main(
            ["cancel", "wf-normal", "--endpoint", endpoint, "--project", "project-cli"]
        ) == 1
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 409,
            "body": {"error": {"code": "WORKFLOW_NOT_ADAPTIVE"}},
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
        assert mcp_server.workflow_pause("project-cli", "wf-mcp-adaptive-running") == {
            "workflow_id": "wf-mcp-adaptive-running",
            "status": "PAUSE_REQUESTED",
            "project_id": "project-cli",
        }
        assert mcp_server.workflow_cancel("project-cli", "wf-mcp-adaptive-running") == {
            "workflow_id": "wf-mcp-adaptive-running",
            "status": "CANCEL_REQUESTED",
            "project_id": "project-cli",
        }
        assert workflow_cli.main(
            ["cancel", "wf-smart-cli", "--endpoint", endpoint]
        ) == 0
        assert json.loads(capsys.readouterr().out) == {
            "http_status": 200,
            "body": {"id": "wf-smart-cli", "status": "CANCELLED"},
        }
        assert mcp_server.workflow_cancel("project-cli", "wf-smart-other") == {
            "status": "PROJECT_OR_WORKFLOW_NOT_FOUND",
            "project_id": "project-cli",
        }
        assert mcp_server.workflow_cancel("project-cli", "wf-normal") == {
            "status": "UNSUPPORTED_EXPLICIT_WORKFLOW_TYPE",
            "project_id": "project-cli",
            "workflow_id": "wf-normal",
            "type": "REVERSE_ENGINEERING",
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
        assert adaptive_status == "CANCELLED"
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
            "wf-adaptive": "CANCELLED",
            "wf-adaptive-mode": "CANCELLED",
            "wf-adaptive-running": "CANCEL_REQUESTED",
            "wf-mcp-adaptive-running": "CANCEL_REQUESTED",
            "wf-smart": "CANCELLED",
            "wf-smart-cli": "CANCELLED",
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
def test_mcp_stdio_targeted_workflow_cancel_uses_real_api(tmp_path: Path) -> None:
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
    child_errlog = (tmp_path / "mcp-cancel-child.stderr.log").open(
        "w", encoding="utf-8"
    )

    async def exercise_stdio() -> None:
        child_handle = None
        kernel = None
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_dir)],
            cwd=ROOT,
            env=child_env,
        )
        try:
            async with stdio_client(params, errlog=child_errlog) as (
                read_stream,
                write_stream,
            ):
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
                    assert isinstance(cancel.content[0], TextContent)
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
                    assert isinstance(foreign.content[0], TextContent)
                    assert json.loads(foreign.content[0].text) == {
                        "status": "PROJECT_OR_WORKFLOW_NOT_FOUND",
                        "project_id": "project-main",
                    }
                    adaptive = await session.call_tool(
                        "workflow_cancel",
                        {"project_id": "project-main", "workflow_id": "wf-adaptive"},
                    )
                    assert not adaptive.isError and adaptive.content, adaptive
                    assert isinstance(adaptive.content[0], TextContent)
                    assert json.loads(adaptive.content[0].text) == {
                        "workflow_id": "wf-adaptive",
                        "status": "CANCELLED",
                        "project_id": "project-main",
                    }
        finally:
            if child_handle:
                try:
                    assert kernel is not None
                    assert kernel.WaitForSingleObject(child_handle, 5000) == 0, (
                        f"MCP stdio child process {child_pid} survived transport shutdown"
                    )
                finally:
                    assert kernel is not None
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
            "wf-adaptive": "CANCELLED",
        }
        assert events == [
            (
                "RECONSTRUCTION_CANCELLED",
                {"workflow_id": "wf-smart", "last_saved_stage": None},
            )
        ]
    finally:
        try:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
            assert not thread.is_alive()
        finally:
            child_errlog.close()


@pytest.mark.integration
@pytest.mark.parametrize("interrupt_before_resume", (False, True))
def test_mcp_stdio_smart_pause_resume_reuses_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    interrupt_before_resume: bool,
) -> None:
    import asyncio
    import os
    import sys
    from datetime import timedelta

    import httpx
    import numpy as np
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from conftest import PLY, ROOT
    from scan2cad_recovery import api

    checkpoint_saved = threading.Event()
    checkpoint_resumed = threading.Event()
    stop_test_engine = threading.Event()
    engine_stops: list[str | None] = []
    checkpoints_seen: list[str | None] = []

    class BlockedCheckpointEngine:
        def process_and_reconstruct(
            self,
            _source: Path,
            _output: Path,
            *,
            checkpoint_store: Any,
            progress_callback: Any,
            control_callback: Any,
            **_kwargs: Any,
        ) -> dict[str, Any]:
            latest = checkpoint_store.load_latest()
            stage = latest[0] if latest else None
            checkpoints_seen.append(stage)
            if stage is None:
                checkpoint_store.save(
                    "scan_loaded", {"points": np.zeros((1, 3))}, {"kind": "ply"}
                )
                progress_callback(
                    {
                        "type": "STAGE_COMPLETED",
                        "stage": "scan_loaded",
                        "completed_stages": 1,
                        "total_stages": 7,
                    }
                )
                checkpoint_saved.set()
            else:
                progress_callback(
                    {
                        "type": "STAGE_STARTED",
                        "stage": "point_cloud_analyzed",
                        "completed_stages": 1,
                        "total_stages": 7,
                    }
                )
                checkpoint_resumed.set()
            try:
                while not stop_test_engine.wait(0.01):
                    control_callback()
                raise RuntimeError("Test cleanup stopped the simulated engine")
            except api.ReconstructionPauseRequested:
                engine_stops.append(stage)
                raise

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(api, "_new_smart_gpu_engine", BlockedCheckpointEngine)
    data_dir = tmp_path / "smart-mcp-api-store"
    token = "smart-mcp-stdio-integration-token-123456"
    app = create_app(data_dir, token)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}"
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()

    child_pid_file = tmp_path / "smart-mcp-child.pid"
    sitecustomize_dir = tmp_path / "smart-mcp-child-instrument"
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
    child_errlog = (tmp_path / "smart-mcp-child.stderr.log").open(
        "w", encoding="utf-8"
    )
    child_handle = None
    kernel = None
    child_pid = None

    def wait_for_status(
        client: httpx.Client,
        status_url: str,
        expected: str,
        timeout: float = 10,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            response = client.get(status_url)
            assert response.status_code == 200, response.text
            state = response.json()
            if state["status"] == expected:
                assert isinstance(state, dict)
                return state
            time.sleep(0.02)
        raise AssertionError(f"Workflow did not reach {expected}: {state}")

    def wait_for_worker_exit(workflow_id: str, timeout: float = 5) -> None:
        name = f"scan2cad-reconstruction-{workflow_id}"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not any(t.name == name and t.is_alive() for t in threading.enumerate()):
                return
            time.sleep(0.02)
        pytest.fail(f"Reconstruction worker {workflow_id} did not exit")

    async def exercise_mcp(
        workflow_id: str, project_id: str, status_url: str
    ) -> None:
        nonlocal child_handle, child_pid, kernel
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_dir)],
            cwd=ROOT,
            env=child_env,
        )
        try:
            async with stdio_client(params, errlog=child_errlog) as (
                read_stream,
                write_stream,
            ):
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

                    async def control(action: str) -> dict[str, Any]:
                        result = await session.call_tool(
                            f"workflow_{action}",
                            {"project_id": project_id, "workflow_id": workflow_id},
                        )
                        assert not result.isError and result.content, result
                        assert isinstance(result.content[0], TextContent)
                        payload = json.loads(result.content[0].text)
                        assert isinstance(payload, dict)
                        return payload

                    assert checkpoint_saved.wait(10), "Engine did not save its first checkpoint"
                    checkpoint_file = (
                        data_dir
                        / "reconstruction-jobs"
                        / project_id
                        / workflow_id
                        / "checkpoints"
                        / "scan_loaded.s2ccp"
                    )
                    assert checkpoint_file.is_file()
                    first_pause = await control("pause")
                    assert first_pause["status"] == "PAUSE_REQUESTED"
                    first_state = wait_for_status(client, status_url, "PAUSED")
                    wait_for_worker_exit(workflow_id)
                    assert first_state["last_saved_stage"] == "scan_loaded"
                    assert first_state["result"] is None and first_state["error"] is None

                    if interrupt_before_resume:
                        assert first_state["current_step"] == "scan_loaded"
                        assert first_state["result"] is None and first_state["error"] is None
                        checkpoint_bytes = checkpoint_file.read_bytes()

                        with app.state.project_store.transaction() as connection:
                            connection.execute(
                                "UPDATE workflows SET status='INTERRUPTED' WHERE id=? AND status='PAUSED'",
                                (workflow_id,),
                            )
                        interrupted_state = client.get(status_url).json()
                        assert interrupted_state["status"] == "INTERRUPTED"
                        assert interrupted_state["last_saved_stage"] == "scan_loaded"
                        assert interrupted_state["current_step"] == "scan_loaded"
                        if sys.platform == "win32":
                            abandoned_stage = checkpoint_file.parent.parent / "out" / ".smart-solid-abcdefgh"
                            abandoned_stage.mkdir(parents=True, exist_ok=True)
                            (abandoned_stage / "mesh.npz").write_bytes(b"abandoned worker input")
                        checkpoint_resumed.clear()
                        rest_resumed = client.post(
                            f"/api/v1/workflows/{workflow_id}/resume"
                        )
                        assert rest_resumed.status_code == 200, rest_resumed.text
                        assert rest_resumed.json() == {
                            "id": workflow_id,
                            "status": "RUNNING",
                            "resumed_from_saved_stage": True,
                        }
                        assert checkpoint_resumed.wait(10), "REST did not resume the checkpoint"
                        if sys.platform == "win32":
                            assert not abandoned_stage.exists()
                        assert checkpoints_seen[-1] == "scan_loaded"
                        running = wait_for_status(client, status_url, "RUNNING")
                        assert running["last_saved_stage"] == "scan_loaded"
                        assert running["result"] is None and running["error"] is None

                        rest_pause = await control("pause")
                        assert rest_pause["status"] == "PAUSE_REQUESTED"
                        rest_paused_state = wait_for_status(client, status_url, "PAUSED")
                        wait_for_worker_exit(workflow_id)
                        assert rest_paused_state["last_saved_stage"] == "scan_loaded"
                        assert rest_paused_state["result"] is None and rest_paused_state["error"] is None

                        with app.state.project_store.transaction() as connection:
                            connection.execute(
                                "UPDATE workflows SET status='INTERRUPTED' WHERE id=? AND status='PAUSED'",
                                (workflow_id,),
                            )
                        checkpoint_resumed.clear()
                        mcp_resumed = await control("resume")
                        assert mcp_resumed["status"] == "RUNNING"
                        assert mcp_resumed["resumed_from_saved_stage"] is True
                        assert checkpoint_resumed.wait(10), "MCP did not resume the checkpoint"
                        assert checkpoints_seen[-1] == "scan_loaded"
                        mcp_running = wait_for_status(client, status_url, "RUNNING")
                        assert mcp_running["last_saved_stage"] == "scan_loaded"
                        assert mcp_running["result"] is None and mcp_running["error"] is None

                        mcp_pause = await control("pause")
                        assert mcp_pause["status"] == "PAUSE_REQUESTED"
                        mcp_paused_state = wait_for_status(client, status_url, "PAUSED")
                        wait_for_worker_exit(workflow_id)
                        assert mcp_paused_state["last_saved_stage"] == "scan_loaded"
                        assert mcp_paused_state["result"] is None and mcp_paused_state["error"] is None

                        with app.state.project_store.transaction() as connection:
                            connection.execute(
                                "UPDATE workflows SET status='INTERRUPTED' WHERE id=? AND status='PAUSED'",
                                (workflow_id,),
                            )
                        monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", token)
                        checkpoint_resumed.clear()
                        assert workflow_cli.main(
                            ["resume", workflow_id, "--endpoint", endpoint]
                        ) == 0
                        cli_response = json.loads(capsys.readouterr().out)
                        assert cli_response["http_status"] == 200
                        assert cli_response["body"] == {
                            "id": workflow_id,
                            "status": "RUNNING",
                            "resumed_from_saved_stage": True,
                        }
                        assert checkpoint_resumed.wait(10), "CLI did not resume the checkpoint"
                        assert checkpoints_seen[-1] == "scan_loaded"
                        cli_running = wait_for_status(client, status_url, "RUNNING")
                        assert cli_running["last_saved_stage"] == "scan_loaded"
                        assert cli_running["current_step"] == "point_cloud_analyzed"

                        final_pause = await control("pause")
                        assert final_pause["status"] == "PAUSE_REQUESTED"
                        final_state = wait_for_status(client, status_url, "PAUSED")
                        wait_for_worker_exit(workflow_id)
                        assert final_state["last_saved_stage"] == "scan_loaded"
                        assert checkpoint_file.read_bytes() == checkpoint_bytes
                    else:
                        resumed = await control("resume")
                        assert resumed["status"] == "RUNNING"
                        assert resumed["resumed_from_saved_stage"] is True
                        assert checkpoint_resumed.wait(10), "Engine did not resume from checkpoint"
                        running = wait_for_status(client, status_url, "RUNNING")
                        assert running["last_saved_stage"] == "scan_loaded"
                        assert running["result"] is None and running["error"] is None

                        second_pause = await control("pause")
                        assert second_pause["status"] == "PAUSE_REQUESTED"
                        final_state = wait_for_status(client, status_url, "PAUSED")
                        wait_for_worker_exit(workflow_id)
                        assert final_state["last_saved_stage"] == "scan_loaded"
                        assert final_state["result"] is None and final_state["error"] is None
        finally:
            if child_handle:
                try:
                    assert kernel is not None
                    assert kernel.WaitForSingleObject(child_handle, 5000) == 0, (
                        f"MCP stdio child process {child_pid} survived transport shutdown"
                    )
                finally:
                    assert kernel is not None
                    kernel.CloseHandle(child_handle)
            elif os.name != "nt" and child_pid is not None:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        os.kill(child_pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.05)
                else:
                    pytest.fail(f"MCP stdio child process {child_pid} survived transport shutdown")

    workflow_id = None
    try:
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        with httpx.Client(
            base_url=endpoint,
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        ) as client:
            project = client.post("/api/v1/projects", json={"name": "MCP SMART checkpoint"})
            assert project.status_code == 201, project.text
            project_id = project.json()["id"]
            upload = client.post(
                f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=fixture.ply",
                content=PLY.read_bytes(),
                headers={"Content-Type": "application/octet-stream"},
            )
            assert upload.status_code == 201, upload.text
            asset_id = upload.json()["asset_id"]
            calibrated = client.post(
                f"/api/v1/projects/{project_id}/calibrate",
                json={
                    "expected_revision": 1,
                    "asset_id": asset_id,
                    "scale_mm_per_source_unit": 1.0,
                    "reference_id": "test physical reference",
                    "user_confirmed": True,
                },
            )
            assert calibrated.status_code == 200, calibrated.text
            created = client.post(
                f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs",
                json={
                    "expected_revision": 2,
                    "asset_id": asset_id,
                    "user_confirmed": True,
                    "enable_design_intent": False,
                },
            )
            assert created.status_code == 202, created.text
            workflow_id = created.json()["id"]
            status_url = (
                f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}"
            )
            assert checkpoint_saved.wait(10), "Engine did not save its first checkpoint"
            asyncio.run(exercise_mcp(workflow_id, project_id, status_url))

            state = client.get(status_url).json()
            assert state["status"] == "PAUSED"
            assert state["result"] is None and state["error"] is None
            resume_count = 3 if interrupt_before_resume else 1
            expected_stages: list[str | None] = [None, *(["scan_loaded"] * resume_count)]
            assert checkpoints_seen == expected_stages
            assert engine_stops == expected_stages
            with app.state.project_store.connect() as connection:
                events = []
                for row in connection.execute(
                    "SELECT type,payload FROM events WHERE project_id=?",
                    (project_id,),
                ):
                    if json.loads(row["payload"]).get("workflow_id") == workflow_id:
                        events.append(row["type"])
                candidate_id = json.loads(
                    connection.execute(
                        "SELECT payload FROM workflows WHERE id=?", (workflow_id,)
                    ).fetchone()[0]
                )["candidate_id"]
                artifact_count = connection.execute(
                    "SELECT COUNT(*) FROM artifacts WHERE candidate_id=?", (candidate_id,)
                ).fetchone()[0]
            assert events.count("RECONSTRUCTION_PAUSED") == resume_count + 1
            assert events.count("RECONSTRUCTION_RESUME_REQUESTED") == resume_count
            assert "RECONSTRUCTION_COMPLETED" not in events
            assert artifact_count == 0
    finally:
        stop_test_engine.set()
        try:
            if workflow_id is not None:
                wait_for_worker_exit(workflow_id)
        finally:
            try:
                server.should_exit = True
                thread.join(timeout=10)
                listener.close()
                assert not thread.is_alive()
            finally:
                child_errlog.close()
