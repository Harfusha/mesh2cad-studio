import signal
from io import BytesIO
from types import SimpleNamespace
from typing import cast

import pytest
import uvicorn

from scan2cad_recovery import server

pytestmark = pytest.mark.unit


@pytest.mark.skipif(not hasattr(signal, "SIGBREAK"), reason="Windows CTRL_BREAK only")
def test_ctrl_break_requests_graceful_uvicorn_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed: dict[int, signal.Handlers] = {}

    def install_handler(number: int, handler: signal.Handlers) -> signal.Handlers:
        installed[number] = handler
        return handler

    monkeypatch.setattr(server, "signal", signal, raising=False)
    monkeypatch.setattr(signal, "signal", install_handler)
    instance = cast(uvicorn.Server, SimpleNamespace(should_exit=False))

    server._install_ctrl_break_handler(instance)
    handler = installed[signal.SIGBREAK]
    assert callable(handler)
    handler(signal.SIGBREAK, None)

    assert instance.should_exit is True


def test_desktop_pipe_eof_requests_graceful_shutdown() -> None:
    instance = cast(uvicorn.Server, SimpleNamespace(should_exit=False))
    server._wait_for_parent_disconnect(instance, BytesIO(b"ignored"))
    assert instance.should_exit is True
