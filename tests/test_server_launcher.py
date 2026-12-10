from __future__ import annotations

import signal
import socket
import sys
import threading
import os
from types import SimpleNamespace
from typing import Any, Callable, cast
import webbrowser
from pathlib import Path

import pytest
import uvicorn

from scan2cad_recovery import launcher, server

pytestmark = pytest.mark.unit


def test_launcher_routes_server_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[list[str]] = []

    def fake_server_main(args: list[str]) -> None:
        received.append(args)

    monkeypatch.setattr(server, "main", fake_server_main)
    assert launcher.main(["server", "--port", "0"]) == 0
    assert received == [["--port", "0"]]


def test_launcher_routes_reconstruct_from_process_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery import cli

    received: list[list[str]] = []

    def fake_cli_main(args: list[str]) -> int:
        received.append(args)
        return 7

    monkeypatch.setattr(sys, "argv", ["scan2cad", "reconstruct", "input.ply"])
    monkeypatch.setattr(cli, "main", fake_cli_main)
    assert launcher.main() == 7
    assert received == [["input.ply"]]


@pytest.mark.parametrize("argv", [["serve"], ["studio"], ["cli"], ["--port=0"], ["input.ply"], []])
def test_launcher_rejects_implicit_commands_and_old_aliases(
    argv: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import cli

    def no_op_server(_args: list[str]) -> None:
        return None

    def no_op_cli(_args: list[str]) -> int:
        return 0

    monkeypatch.setattr(server, "main", no_op_server)
    monkeypatch.setattr(cli, "main", no_op_cli)
    with pytest.raises(SystemExit) as failure:
        launcher.main(argv)
    assert failure.value.code == 2


@pytest.mark.parametrize("browser_option", [None, "--browser"])
def test_server_starts_on_loopback_with_explicit_token_and_closes_socket(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    browser_option: str | None,
) -> None:
    calls: dict[str, Any] = {}
    opened: list[str] = []

    class FakeSocket:
        def setsockopt(self, _level: int, _option: int, _value: int) -> None:
            pass

        def bind(self, address: tuple[str, int]) -> None:
            calls["bind"] = address

        def listen(self, backlog: int) -> None:
            calls["backlog"] = backlog

        def getsockname(self) -> tuple[str, int]:
            return "127.0.0.1", 43210

        def close(self) -> None:
            calls["closed"] = True

    class FakeServer:
        def __init__(self, config: uvicorn.Config) -> None:
            self.config = config

        def run(self, sockets: list[FakeSocket]) -> None:
            calls["server"] = self.config
            calls["sockets"] = sockets

    class FakeThread:
        def __init__(self, target: Callable[[], None], daemon: bool) -> None:
            calls["daemon"] = daemon
            self.target = target

        def start(self) -> None:
            self.target()

    fake_socket = FakeSocket()
    monkeypatch.setattr(socket, "socket", lambda *_args: fake_socket)
    monkeypatch.setattr(uvicorn, "Server", FakeServer)
    monkeypatch.setattr(
        server,
        "create_app",
        lambda *args, **kwargs: calls.update(app=(args, kwargs)) or object(),
    )
    monkeypatch.setattr(server, "resolve_data_dir", lambda path: path)
    monkeypatch.setattr(server, "_install_ctrl_break_handler", lambda _server: None)
    monkeypatch.setattr(threading, "Thread", FakeThread)
    monkeypatch.setattr(webbrowser, "open", opened.append)

    args = [
        "--data-dir",
        str(tmp_path),
        "--port",
        "0",
        "--token",
        "secret",
        "--enable-terminal",
    ]
    if browser_option:
        args.append(browser_option)
    server.main(args)

    app_args, app_kwargs = calls["app"]
    assert app_args == (tmp_path, "secret")
    assert app_kwargs == {"enable_terminal": True}
    assert calls["bind"] == ("127.0.0.1", 0)
    assert calls["backlog"] == 128
    assert calls["server"].host == "127.0.0.1"
    assert calls["server"].port == 43210
    assert calls["sockets"] == [fake_socket]
    assert calls["closed"] is True
    assert opened == (["http://127.0.0.1:43210/studio/"] if browser_option else [])
    if browser_option:
        assert calls["daemon"] is True
    assert "secret" not in capsys.readouterr().out


def test_server_rejects_invalid_port_before_opening_socket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        socket, "socket", lambda *_args: pytest.fail("socket must not open")
    )

    with pytest.raises(SystemExit):
        server.main(["--port", "65536"])


def test_server_closes_socket_when_uvicorn_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: dict[str, bool] = {"closed": False}

    class FakeSocket:
        def setsockopt(self, _level: int, _option: int, _value: int) -> None:
            pass

        def bind(self, _address: tuple[str, int]) -> None:
            pass

        def listen(self, _backlog: int) -> None:
            pass

        def getsockname(self) -> tuple[str, int]:
            return "127.0.0.1", 43210

        def close(self) -> None:
            calls["closed"] = True

    class FailingServer:
        def __init__(self, _config: uvicorn.Config) -> None:
            pass

        def run(self, sockets: list[FakeSocket]) -> None:
            raise RuntimeError("uvicorn failure")

    monkeypatch.setattr(socket, "socket", lambda *_args: FakeSocket())
    monkeypatch.setattr(uvicorn, "Server", FailingServer)
    monkeypatch.setattr(server, "create_app", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(server, "resolve_data_dir", lambda path: path)
    monkeypatch.setattr(server, "_install_ctrl_break_handler", lambda _server: None)

    with pytest.raises(RuntimeError, match="uvicorn failure"):
        server.main(["--data-dir", str(tmp_path), "--port", "0"])

    assert calls["closed"] is True


def test_ctrl_break_requests_graceful_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    registered: dict[int, Any] = {}

    def register_handler(number: int, handler: Any) -> None:
        registered[number] = handler

    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(signal, "SIGBREAK", 123, raising=False)
    monkeypatch.setattr(signal, "signal", register_handler)
    instance = SimpleNamespace(should_exit=False)

    server._install_ctrl_break_handler(cast(uvicorn.Server, instance))
    registered[123](123, None)

    assert instance.should_exit is True
