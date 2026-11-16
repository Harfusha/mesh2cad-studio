"""Tests for Windows ConPTY terminal and WebSocket integration (§33)."""
from __future__ import annotations
import asyncio, threading, time
import pytest
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.conpty_terminal import ConPTYSession
pytestmark = pytest.mark.integration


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
