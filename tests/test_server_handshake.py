from __future__ import annotations
import json,os,subprocess,sys
from pathlib import Path
from types import SimpleNamespace
from conftest import ROOT


def test_random_port_handshake_precedes_secret(tmp_path):
    token='token-do-not-include-in-handshake-'+'x'*36
    p=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port','0'],
        env={**os.environ,'PYTHONPATH':str(ROOT),'SCAN2CAD_SESSION_TOKEN':token},
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
    try:
        import queue, threading
        q=queue.Queue()
        t=threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True)
        t.start()
        try:
            handshake=q.get(timeout=20)
        except queue.Empty:
            raise AssertionError('Timed out waiting for server handshake')
        data=json.loads(handshake)
        assert data['status']=='LISTEN_SOCKET_BOUND'
        assert data['listening_host']=='127.0.0.1' and data['port']>0
        assert token not in handshake
    finally:
        p.terminate()
        try:p.wait(timeout=8)
        except subprocess.TimeoutExpired:p.kill();p.wait(timeout=8)


def test_browser_launch_keeps_session_token_out_of_url_and_console(monkeypatch, tmp_path, capsys):
    from scan2cad_recovery import server

    token = "test-token-that-must-not-be-shown-0123456789abcdef"
    opened = []

    class FakeSocket:
        def setsockopt(self, *_args): pass
        def bind(self, _address): pass
        def listen(self, _backlog): pass
        def getsockname(self): return ("127.0.0.1", 43210)
        def close(self): pass

    class FakeThread:
        def __init__(self, target, daemon): self.target = target
        def start(self): self.target()

    class FakeServer:
        def __init__(self, _config): pass
        def run(self, sockets): pass

    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", token)
    monkeypatch.setattr(server, "create_app", lambda *_args: object())
    monkeypatch.setattr(server.socket, "socket", lambda *_args: FakeSocket())
    monkeypatch.setattr(server, "threading", SimpleNamespace(Thread=FakeThread))
    monkeypatch.setattr(server.uvicorn, "Server", FakeServer)
    monkeypatch.setattr(server.webbrowser, "open", opened.append)

    server.main(["--data-dir", str(tmp_path / "workspace"), "--port", "0", "--browser"])

    output = capsys.readouterr().out
    assert token not in output
    assert opened == ["http://127.0.0.1:43210/studio/"]
