from __future__ import annotations

import signal
from types import SimpleNamespace

import pytest

from scan2cad_recovery import launcher, server

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("command", ["server", "serve", "studio"])
def test_launcher_routes_server_aliases(monkeypatch, command: str) -> None:
    calls = []
    monkeypatch.setattr(server, "main", lambda args: calls.append(args) or 12)

    assert launcher.main([command, "--port", "0"]) == 12
    assert calls == [["--port", "0"]]


@pytest.mark.parametrize(
    "flag",
    [
        "--port=0",
        "--token",
        "--browser",
        "--desktop",
        "--data-dir",
        "--enable-terminal",
    ],
)
def test_launcher_routes_server_flags(monkeypatch, flag: str) -> None:
    calls = []
    monkeypatch.setattr(server, "main", lambda args: calls.append(args) or 13)

    assert launcher.main([flag]) == 13
    assert calls == [[flag]]


@pytest.mark.parametrize("command", ["reconstruct", "cli"])
def test_launcher_routes_reconstruction_aliases(monkeypatch, command: str) -> None:
    from scan2cad_recovery import cli

    calls = []
    monkeypatch.setattr(cli, "main", lambda args: calls.append(args) or 14)

    assert launcher.main([command, "input.ply"]) == 14
    assert calls == [["input.ply"]]


def test_launcher_defaults_to_cli(monkeypatch) -> None:
    from scan2cad_recovery import cli

    calls = []
    monkeypatch.setattr(cli, "main", lambda args: calls.append(args) or 15)

    assert launcher.main(["input.ply"]) == 15
    assert calls == [["input.ply"]]


def test_launcher_reads_process_arguments_by_default(monkeypatch) -> None:
    from scan2cad_recovery import cli

    calls = []
    monkeypatch.setattr(launcher.sys, "argv", ["scan2cad", "input.ply"])
    monkeypatch.setattr(cli, "main", lambda args: calls.append(args) or 16)

    assert launcher.main() == 16
    assert calls == [["input.ply"]]


@pytest.mark.parametrize("browser_option", [None, "--browser", "--desktop"])
def test_server_starts_on_loopback_with_explicit_token_and_closes_socket(
    monkeypatch, tmp_path, capsys, browser_option: str | None
) -> None:
    calls = {}
    opened = []

    class FakeSocket:
        def setsockopt(self, *_args):
            pass

        def bind(self, address):
            calls["bind"] = address

        def listen(self, backlog):
            calls["backlog"] = backlog

        def getsockname(self):
            return "127.0.0.1", 43210

        def close(self):
            calls["closed"] = True

    class FakeServer:
        def __init__(self, config):
            self.config = config

        def run(self, sockets):
            calls["server"] = self.config
            calls["sockets"] = sockets

    class FakeThread:
        def __init__(self, target, daemon):
            calls["daemon"] = daemon
            self.target = target

        def start(self):
            self.target()

    socket = FakeSocket()
    monkeypatch.setattr(server.socket, "socket", lambda *_args: socket)
    monkeypatch.setattr(server.uvicorn, "Server", FakeServer)
    monkeypatch.setattr(
        server,
        "create_app",
        lambda *args, **kwargs: calls.update(app=(args, kwargs)) or object(),
    )
    monkeypatch.setattr(server, "resolve_data_dir", lambda path: path)
    monkeypatch.setattr(server, "_install_ctrl_break_handler", lambda _server: None)
    monkeypatch.setattr(server, "threading", SimpleNamespace(Thread=FakeThread))
    monkeypatch.setattr(server.webbrowser, "open", opened.append)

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
    assert calls["sockets"] == [socket]
    assert calls["closed"] is True
    assert opened == (["http://127.0.0.1:43210/studio/"] if browser_option else [])
    if browser_option:
        assert calls["daemon"] is True
    assert "secret" not in capsys.readouterr().out


def test_server_rejects_invalid_port_before_opening_socket(monkeypatch) -> None:
    monkeypatch.setattr(
        server.socket, "socket", lambda *_args: pytest.fail("socket must not open")
    )

    with pytest.raises(SystemExit):
        server.main(["--port", "65536"])


def test_server_closes_socket_when_uvicorn_fails(monkeypatch, tmp_path) -> None:
    calls = {"closed": False}

    class FakeSocket:
        def setsockopt(self, *_args):
            pass

        def bind(self, _address):
            pass

        def listen(self, _backlog):
            pass

        def getsockname(self):
            return "127.0.0.1", 43210

        def close(self):
            calls["closed"] = True

    class FailingServer:
        def __init__(self, _config):
            pass

        def run(self, sockets):
            raise RuntimeError("uvicorn failure")

    monkeypatch.setattr(server.socket, "socket", lambda *_args: FakeSocket())
    monkeypatch.setattr(server.uvicorn, "Server", FailingServer)
    monkeypatch.setattr(server, "create_app", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(server, "resolve_data_dir", lambda path: path)
    monkeypatch.setattr(server, "_install_ctrl_break_handler", lambda _server: None)

    with pytest.raises(RuntimeError, match="uvicorn failure"):
        server.main(["--data-dir", str(tmp_path), "--port", "0"])

    assert calls["closed"] is True


def test_ctrl_break_requests_graceful_shutdown(monkeypatch) -> None:
    registered = {}
    fake_signal = SimpleNamespace(
        SIGBREAK=123,
        signal=lambda number, handler: registered.update({number: handler}),
    )
    monkeypatch.setattr(server, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(server, "signal", fake_signal)
    instance = SimpleNamespace(should_exit=False)

    server._install_ctrl_break_handler(instance)
    registered[123](123, None)

    assert instance.should_exit is True
