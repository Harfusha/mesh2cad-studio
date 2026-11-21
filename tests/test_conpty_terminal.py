"""Tests for Windows ConPTY terminal and WebSocket integration (§33)."""
from __future__ import annotations
import base64
import asyncio, threading, time
import sys
import pytest
from fastapi.testclient import TestClient
from scan2cad_recovery import api
from scan2cad_recovery.api import create_app
from scan2cad_recovery import conpty_terminal
from scan2cad_recovery.conpty_terminal import ConPTYSession
pytestmark = pytest.mark.integration


@pytest.mark.skipif(sys.platform != "win32", reason="Windows native ConPTY required")
def test_windows_conpty_is_not_redirected_and_resize_reaches_powershell():
    chunks = bytearray()
    marker_seen = threading.Event()
    marker = b"PTY_EXECUTED_314159"
    session = ConPTYSession(cols=80, rows=24)

    def on_out(data: bytes):
        chunks.extend(data)
        if marker in chunks:
            marker_seen.set()

    assert session.start(output_callback=on_out)
    try:
        session.resize(100, 35)
        script = (
            "$size=$Host.UI.RawUI.WindowSize; "
            "[Console]::WriteLine('PTY=' + [Console]::IsInputRedirected.ToString() + ';' + "
            "$size.Width + 'x' + $size.Height + ';PTY_EXECUTED_314159')"
        )
        encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
        session.write(
            "Invoke-Expression ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("
            f"'{encoded}')))\r"
        )
        assert marker_seen.wait(timeout=8), bytes(chunks).decode("utf-8", errors="replace")
        output = bytes(chunks).decode("utf-8", errors="replace")
        assert "PTY=False;100x35;PTY_EXECUTED_314159" in output
        assert session.is_alive()
    finally:
        session.close()


@pytest.mark.parametrize("cols,rows", [(0, 24), (501, 24), (80, 0), (80, 201)])
def test_conpty_resize_rejects_out_of_range_dimensions(cols: int, rows: int):
    with pytest.raises(ValueError, match="INVALID_TERMINAL_SIZE"):
        ConPTYSession().resize(cols, rows)


def test_terminal_resize_message_parsing_handles_whitespace_and_rejects_bool_dimensions():
    parse_resize = getattr(api, "_parse_terminal_resize_message", None)
    assert callable(parse_resize)
    assert parse_resize('{ "resize" : { "cols": 100, "rows": 30 } }') == (True, (100, 30))
    assert parse_resize('{"resize":{"cols":true,"rows":30}}') == (True, None)
    assert parse_resize("echo terminal") == (False, None)


def test_conpty_startup_failure_closes_spawned_process(monkeypatch):
    state = {"terminated": False, "closed": False}

    class Stream:
        def write(self, _data):
            pass

        def flush(self):
            pass

        def close(self):
            pass

        def read1(self, _size):
            return b""

    class Process:
        stdin = Stream()
        stdout = Stream()

        def poll(self):
            return None

        def terminate(self):
            state["terminated"] = True

        def wait(self, timeout=None):
            return 0

        def close(self):
            state["closed"] = True

    monkeypatch.setattr(ConPTYSession, "_spawn_process", lambda *args, **kwargs: Process())
    monkeypatch.setattr(conpty_terminal.threading.Thread, "start", lambda _self: (_ for _ in ()).throw(RuntimeError("thread startup failed")))
    session = ConPTYSession()

    assert session.start() is False
    assert state == {"terminated": True, "closed": True}
    assert session.process is None


def test_conpty_session_lifecycle():
    collected = []
    marker_seen = threading.Event()
    marker = b"CONPTY_VERIFIED_12345"

    def on_out(data: bytes):
        collected.append(data)
        if marker in b"".join(collected):
            marker_seen.set()

    session = ConPTYSession(cols=80, rows=24)
    started = session.start(output_callback=on_out)
    assert started is True
    assert session.is_alive() is True

    try:
        session.write("echo CONPTY_VERIFIED_12345\n")
        assert marker_seen.wait(timeout=5.0)

        session.resize(100, 30)
        assert session.cols == 100
        assert session.rows == 30
    finally:
        session.close()
    assert session.is_alive() is False

    text_received = "".join(c.decode("utf-8", errors="replace") for c in collected)
    assert marker.decode("ascii") in text_received


def test_conpty_child_environment_excludes_parent_secrets(monkeypatch):
    captured = {}

    class Stream:
        def write(self, _data):
            pass

        def flush(self):
            pass

        def close(self):
            pass

        def read1(self, _size):
            return b""

    class Process:
        stdin = Stream()
        stdout = Stream()

        def poll(self):
            return 0

    def fake_spawn(_session, command, env):
        captured["command"] = command
        captured["env"] = env
        return Process()

    monkeypatch.setenv("PATH", "C:\\Windows\\System32")
    monkeypatch.setenv("OPENAI_API_KEY", "parent-secret")
    monkeypatch.setattr(ConPTYSession, "_spawn_process", fake_spawn)
    session = ConPTYSession(env={"TERMINAL_CUSTOM_SECRET": "custom-secret"})

    assert session.start() is True
    try:
        assert "-NoProfile" in captured["command"]
        assert captured["env"]["PATH"] == "C:\\Windows\\System32"
        assert "OPENAI_API_KEY" not in captured["env"]
        assert "TERMINAL_CUSTOM_SECRET" not in captured["env"]
    finally:
        session.close()


def test_terminal_websocket_unauthorized(tmp_path):
    ws_dir = tmp_path / "ws"
    token = "conpty-test-token-" + ("X" * 40)
    app = create_app(ws_dir, token, enable_terminal=True)
    client = TestClient(app, base_url="http://127.0.0.1")

    with pytest.raises(Exception):
        with client.websocket_connect("/api/v1/terminal/ws?token=bad-token") as ws:
            ws.receive_text()


def test_terminal_websocket_roundtrip(tmp_path):
    ws_dir = tmp_path / "ws"
    token = "conpty-test-token-" + ("Y" * 40)
    app = create_app(ws_dir, token, enable_terminal=True)
    client = TestClient(app, base_url="http://127.0.0.1")
    client.cookies.set("scan2cad_session", token)

    with client.websocket_connect("ws://127.0.0.1/api/v1/terminal/ws", headers={"origin": "http://127.0.0.1"}) as ws:
        # Resize message
        ws.send_text('{"resize": {"cols": 100, "rows": 30}}')
        # Command
        ws.send_text("echo WS_TERMINAL_ONLINE\n")
        
        # Read output chunks
        found = False
        t0 = time.time()
        while time.time() - t0 < 4.0:
            try:
                msg = ws.receive_text()
                if "WS_TERMINAL_ONLINE" in msg or "OpenCode" in msg or "Studio" in msg:
                    found = True
                    break
            except Exception:
                break
        assert found is True, "Expected terminal handshake or echo output over WebSocket"


def test_terminal_websocket_disabled_by_default(tmp_path):
    token = "conpty-test-token-" + ("Z" * 40)
    client = TestClient(create_app(tmp_path / "ws-disabled", token), base_url="http://127.0.0.1")
    client.cookies.set("scan2cad_session", token)
    with pytest.raises(Exception):
        with client.websocket_connect("/api/v1/terminal/ws"):
            pass


def test_terminal_websocket_rejects_foreign_origin(tmp_path):
    token = "conpty-test-token-" + ("O" * 40)
    client = TestClient(create_app(tmp_path / "ws-origin", token, enable_terminal=True), base_url="http://127.0.0.1")
    client.cookies.set("scan2cad_session", token)
    with pytest.raises(Exception):
        with client.websocket_connect(
            "ws://127.0.0.1/api/v1/terminal/ws", headers={"origin": "http://attacker.test"}
        ):
            pass


def test_terminal_websocket_rejects_foreign_host_with_matching_origin(tmp_path, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    token = "conpty-test-token-" + ("H" * 40)
    client = TestClient(create_app(tmp_path / "ws-host", token, enable_terminal=True), base_url="http://127.0.0.1")
    client.cookies.set("scan2cad_session", token)

    def fail_if_started(*_args, **_kwargs):
        raise AssertionError("foreign Host must be rejected before terminal startup")

    monkeypatch.setattr(ConPTYSession, "start", fail_if_started)
    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect(
            "/api/v1/terminal/ws",
            headers={"host": "attacker.test", "origin": "http://attacker.test"},
        ):
            pass
    assert closed.value.code == 1008
    assert closed.value.reason == "HOST_DENIED"


def test_terminal_websocket_requires_origin_for_cookie_auth(tmp_path):
    from starlette.websockets import WebSocketDisconnect

    token = "conpty-test-token-" + ("M" * 40)
    client = TestClient(create_app(tmp_path / "ws-missing-origin", token, enable_terminal=True), base_url="http://127.0.0.1")
    client.cookies.set("scan2cad_session", token)

    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect("ws://127.0.0.1/api/v1/terminal/ws"):
            pass

    assert closed.value.code == 1008
    assert closed.value.reason == "ORIGIN_REQUIRED"
