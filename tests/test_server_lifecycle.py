import signal
from types import SimpleNamespace

import pytest

from scan2cad_recovery import server

pytestmark = pytest.mark.unit


@pytest.mark.skipif(not hasattr(signal, "SIGBREAK"), reason="Windows CTRL_BREAK only")
def test_ctrl_break_requests_graceful_uvicorn_shutdown(monkeypatch):
    installed = {}
    monkeypatch.setattr(server, "signal", signal, raising=False)
    monkeypatch.setattr(signal, "signal", lambda number, handler: installed.update({number: handler}))
    instance = SimpleNamespace(should_exit=False)

    server._install_ctrl_break_handler(instance)
    installed[signal.SIGBREAK](signal.SIGBREAK, None)

    assert instance.should_exit is True


def test_desktop_pipe_eof_requests_graceful_shutdown():
    import io

    instance = SimpleNamespace(should_exit=False)
    server._wait_for_parent_disconnect(instance, io.BytesIO(b"ignored"))
    assert instance.should_exit is True
