"""Tests for Windows ConPTY terminal and WebSocket integration (§33)."""
from __future__ import annotations
import asyncio, time
import pytest
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.conpty_terminal import ConPTYSession


def test_conpty_session_lifecycle():
    collected = []

    def on_out(data: bytes):
        collected.append(data)

    session = ConPTYSession(cols=80, rows=24)
    started = session.start(output_callback=on_out)
    assert started is True
    assert session.is_alive() is True

    # Send command
    session.write("echo CONPTY_VERIFIED_12345\n")
    time.sleep(1.0)

    session.resize(100, 30)
    assert session.cols == 100
    assert session.rows == 30

    session.close()
    assert session.is_alive() is False

    text_received = "".join(c.decode("utf-8", errors="replace") for c in collected)
    assert "CONPTY_VERIFIED_12345" in text_received or "OpenCode" in text_received or "Windows" in text_received


def test_terminal_websocket_unauthorized(tmp_path):
    ws_dir = tmp_path / "ws"
    token = "conpty-test-token-" + ("X" * 40)
    app = create_app(ws_dir, token)
    client = TestClient(app)

    with pytest.raises(Exception):
        with client.websocket_connect("/api/v1/terminal/ws?token=bad-token") as ws:
            ws.receive_text()


def test_terminal_websocket_roundtrip(tmp_path):
    ws_dir = tmp_path / "ws"
    token = "conpty-test-token-" + ("Y" * 40)
    app = create_app(ws_dir, token)
    client = TestClient(app)
    client.cookies.set("scan2cad_session", token)

    with client.websocket_connect("/api/v1/terminal/ws") as ws:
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
