from __future__ import annotations
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import uvicorn
import webbrowser
from pathlib import Path
from typing import Any, Callable
import pytest
from conftest import ROOT, find_chrome
pytestmark = pytest.mark.browser

STARTUP_TIMEOUT = 120  # The desktop allows this long for the sidecar's port handshake.


def test_random_port_handshake_precedes_secret(tmp_path: Path) -> None:
    token='token-do-not-include-in-handshake-'+'x'*36
    p=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port','0'],
        env={**os.environ,'PYTHONPATH':str(ROOT),'SCAN2CAD_SESSION_TOKEN':token},
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
    assert p.stdout is not None
    stdout = p.stdout
    try:
        q: queue.Queue[str] = queue.Queue()
        t=threading.Thread(target=lambda:q.put(stdout.readline()),daemon=True)
        t.start()
        try:
            handshake=q.get(timeout=STARTUP_TIMEOUT)
        except queue.Empty:
            raise AssertionError('Timed out waiting for server handshake')
        data=json.loads(handshake)
        assert data['status']=='LISTEN_SOCKET_BOUND'
        assert data['listening_host']=='127.0.0.1' and data['port']>0
        assert type(data['pid']) is int and data['pid'] > 0
        assert token not in handshake
    finally:
        p.terminate()
        try:p.wait(timeout=8)
        except subprocess.TimeoutExpired:p.kill();p.wait(timeout=8)


def test_live_server_rejects_rebinding_host_foreign_origin_and_cookie_csrf(
    tmp_path: Path,
) -> None:
    import httpx

    token='live-security-token-'+'z'*40
    process=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port','0'],
        env={**os.environ,'PYTHONPATH':str(ROOT),'SCAN2CAD_SESSION_TOKEN':token},
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
    assert process.stdout is not None
    stdout = process.stdout
    try:
        ready: queue.Queue[str] = queue.Queue()
        reader=threading.Thread(target=lambda:ready.put(stdout.readline()),daemon=True)
        reader.start()
        try:handshake=ready.get(timeout=STARTUP_TIMEOUT)
        except queue.Empty:raise AssertionError('Timed out waiting for live server handshake')
        binding=json.loads(handshake)
        assert binding['status']=='LISTEN_SOCKET_BOUND'
        assert binding['listening_host']=='127.0.0.1'
        base=f"http://127.0.0.1:{binding['port']}"
        auth={'Authorization':f'Bearer {token}'}
        with httpx.Client(base_url=base,timeout=5,trust_env=False) as client:
            assert client.get('/health').status_code==200
            rebound_host=f"rebind.attacker.invalid:{binding['port']}"
            rebound=client.get('/health',headers={'Host':rebound_host,'Origin':f'http://{rebound_host}'})
            assert rebound.status_code==403 and rebound.json()['error']['code']=='HOST_DENIED'
            foreign_origin=client.get('/health',headers={**auth,'Origin':'http://attacker.invalid'})
            assert foreign_origin.status_code==403
            assert foreign_origin.json()['error']['code']=='ORIGIN_DENIED'
            csrf=client.post('/api/v1/projects',headers={'Cookie':f'scan2cad_session={token}'},
                json={'name':'must-not-be-created'})
            assert csrf.status_code==403 and csrf.json()['error']['code']=='ORIGIN_REQUIRED'
            projects=client.get('/api/v1/projects',headers=auth)
            assert projects.status_code==200
            assert 'must-not-be-created' not in projects.text
    finally:
        process.terminate()
        try:process.wait(timeout=8)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=8)


def test_chromium_rejects_dns_rebinding_hostname_mapped_to_loopback(
    tmp_path: Path,
) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    token='live-dns-rebinding-token-'+'r'*40
    process=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port','0'],
        env={**os.environ,'PYTHONPATH':str(ROOT),'SCAN2CAD_SESSION_TOKEN':token},
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
    assert process.stdout is not None
    stdout = process.stdout
    try:
        ready: queue.Queue[str] = queue.Queue()
        reader=threading.Thread(target=lambda:ready.put(stdout.readline()),daemon=True)
        reader.start()
        try:handshake=ready.get(timeout=STARTUP_TIMEOUT)
        except queue.Empty:raise AssertionError('Timed out waiting for live server handshake')
        binding=json.loads(handshake)
        assert binding['status']=='LISTEN_SOCKET_BOUND'
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True,args=[
                '--no-sandbox','--no-proxy-server',
                '--host-resolver-rules=MAP rebind.attacker.invalid 127.0.0.1'])
            try:
                page=browser.new_page()
                response=page.goto(f"http://rebind.attacker.invalid:{binding['port']}/health",
                    wait_until='domcontentloaded',timeout=15_000)
                assert response is not None and response.status==403
                assert 'HOST_DENIED' in response.text()
            finally:browser.close()
    finally:
        process.terminate()
        try:process.wait(timeout=8)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=8)


def test_chromium_cookie_csrf_from_foreign_origin_is_rejected(
    tmp_path: Path,
) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    token='live-browser-csrf-token-'+'c'*40
    process=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port','0'],
        env={**os.environ,'PYTHONPATH':str(ROOT),'SCAN2CAD_SESSION_TOKEN':token},
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
    assert process.stdout is not None
    stdout = process.stdout
    attacker=None
    try:
        ready: queue.Queue[str] = queue.Queue()
        threading.Thread(target=lambda:ready.put(stdout.readline()),daemon=True).start()
        try:handshake=ready.get(timeout=STARTUP_TIMEOUT)
        except queue.Empty:raise AssertionError('Timed out waiting for live server handshake')
        binding=json.loads(handshake)
        assert binding['status']=='LISTEN_SOCKET_BOUND'
        target=f"http://127.0.0.1:{binding['port']}/api/v1/projects"

        class AttackerHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path=='/':
                    body=(f'<form method="post" action="{target}">'
                          '<input name="name" value="csrf-must-not-create"></form>'
                          '<script>document.forms[0].submit()</script>').encode()
                else:body=b'<!doctype html><title>Cross-origin fetch probe</title>'
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, _format: str, *_args: object) -> None:
                pass

        attacker=ThreadingHTTPServer(('127.0.0.1',0),AttackerHandler)
        threading.Thread(target=attacker.serve_forever,daemon=True).start()
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--no-proxy-server'])
            try:
                context=browser.new_context()
                context.add_cookies([{'name':'scan2cad_session','value':token,'url':target,
                    'httpOnly':True,'sameSite':'Strict'}])
                assert any(cookie['name']=='scan2cad_session' and cookie['value']==token
                    for cookie in context.cookies(target))
                page=context.new_page()
                requests: list[Any] = []
                responses: list[Any] = []
                page.on('request',lambda request:requests.append(request) if request.url==target else None)
                page.on('response',lambda response:responses.append(response) if response.url==target else None)
                page.goto(f"http://127.0.0.1:{attacker.server_port}/",wait_until='domcontentloaded')
                page.wait_for_url(target,timeout=10_000)
                response=next((item for item in responses if item.status==403),None)
                assert response is not None and 'ORIGIN_DENIED' in response.text()
                request=next((item for item in requests if item.url==target),None)
                request_headers=request.all_headers() if request is not None else {}
                assert request is not None and f'scan2cad_session={token}' in request_headers.get('cookie','')
                fetch_url=f"http://127.0.0.1:{attacker.server_port}/fetch"
                page.goto(fetch_url,wait_until='domcontentloaded')
                fetch_outcome=page.evaluate("""async target=>{
                    try{await fetch(target,{method:'POST',credentials:'omit',
                        headers:{'Content-Type':'application/x-www-form-urlencoded'},body:'name=cors-probe'});
                        return 'EXPOSED'}
                    catch(_error){return 'CORS_BLOCKED'}
                }""",target)
                assert fetch_outcome=='CORS_BLOCKED'
                fetch_request=next((item for item in requests if item.url==target and item.method=='POST'),None)
                fetch_headers=fetch_request.all_headers() if fetch_request is not None else {}
                assert fetch_request is not None
                assert fetch_headers.get('origin')==f"http://127.0.0.1:{attacker.server_port}"
            finally:browser.close()
        import httpx
        with httpx.Client(base_url=f"http://127.0.0.1:{binding['port']}",trust_env=False) as client:
            projects=client.get('/api/v1/projects',headers={'Authorization':f'Bearer {token}'})
            assert projects.status_code==200 and 'csrf-must-not-create' not in projects.text
    finally:
        if attacker is not None:attacker.shutdown();attacker.server_close()
        process.terminate()
        try:process.wait(timeout=8)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=8)


def test_live_websocket_rejects_bad_host_origin_and_auth_before_accept(
    tmp_path: Path,
) -> None:
    import importlib.util

    assert importlib.util.find_spec('websockets') or importlib.util.find_spec('wsproto'), \
        'The server requires an installed Uvicorn WebSocket backend'

    token='live-websocket-guard-token-'+'w'*40
    process=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port','0','--enable-terminal'],
        env={**os.environ,'PYTHONPATH':str(ROOT),'SCAN2CAD_SESSION_TOKEN':token},
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
    assert process.stdout is not None
    stdout = process.stdout
    try:
        ready: queue.Queue[str] = queue.Queue()
        threading.Thread(target=lambda:ready.put(stdout.readline()),daemon=True).start()
        try:handshake=ready.get(timeout=STARTUP_TIMEOUT)
        except queue.Empty:raise AssertionError('Timed out waiting for live server handshake')
        binding=json.loads(handshake)
        assert binding['status']=='LISTEN_SOCKET_BOUND'
        port=binding['port']

        def request_websocket(
            host: str,
            origin: str | None,
            authorization: str | None = None,
            cookie: str | None = None,
        ) -> str:
            headers=[f'Host: {host}','Upgrade: websocket','Connection: Upgrade',
                'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==','Sec-WebSocket-Version: 13']
            if origin is not None:headers.append(f'Origin: {origin}')
            if authorization is not None:headers.append(f'Authorization: {authorization}')
            if cookie is not None:headers.append(f'Cookie: {cookie}')
            payload=(f'GET /api/v1/terminal/ws HTTP/1.1\r\n'+'\r\n'.join(headers)+'\r\n\r\n').encode()
            with socket.create_connection(('127.0.0.1',port),timeout=5) as connection:
                connection.settimeout(5)
                connection.sendall(payload)
                return connection.recv(2048).decode('latin-1')

        bad_host=request_websocket(f'evil.invalid:{port}',f'http://evil.invalid:{port}',f'Bearer {token}')
        assert ' 403 ' in bad_host and '101 Switching Protocols' not in bad_host
        bad_origin=request_websocket(f'127.0.0.1:{port}','http://evil.invalid',f'Bearer {token}')
        assert ' 403 ' in bad_origin and '101 Switching Protocols' not in bad_origin
        no_auth=request_websocket(f'127.0.0.1:{port}',f'http://127.0.0.1:{port}')
        assert ' 403 ' in no_auth and '101 Switching Protocols' not in no_auth
        cookie_without_origin=request_websocket(f'127.0.0.1:{port}',None,
            cookie=f'scan2cad_session={token}')
        assert ' 403 ' in cookie_without_origin and '101 Switching Protocols' not in cookie_without_origin
    finally:
        process.terminate()
        try:process.wait(timeout=8)
        except subprocess.TimeoutExpired:process.kill();process.wait(timeout=8)


def test_browser_launch_keeps_session_token_out_of_url_and_console(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from scan2cad_recovery import server

    token = "test-token-that-must-not-be-shown-0123456789abcdef"
    opened: list[str] = []

    class FakeSocket:
        def setsockopt(self, *_args: object) -> None: pass
        def bind(self, _address: tuple[str, int]) -> None: pass
        def listen(self, _backlog: int) -> None: pass
        def getsockname(self) -> tuple[str, int]: return ("127.0.0.1", 43210)
        def close(self) -> None: pass

    class FakeThread:
        def __init__(self, target: Callable[[], None], daemon: bool) -> None:
            self.target = target
        def start(self) -> None: self.target()

    class FakeServer:
        def __init__(self, _config: object) -> None: pass
        def run(self, sockets: list[object]) -> None: pass

    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", token)
    monkeypatch.setattr(server, "create_app", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(socket, "socket", lambda *_args: FakeSocket())
    monkeypatch.setattr(threading, "Thread", FakeThread)
    monkeypatch.setattr(uvicorn, "Server", FakeServer)
    monkeypatch.setattr(webbrowser, "open", opened.append)

    server.main(["--data-dir", str(tmp_path / "workspace"), "--port", "0", "--browser"])

    output = capsys.readouterr().out
    assert token not in output
    assert opened == ["http://127.0.0.1:43210/studio/"]
