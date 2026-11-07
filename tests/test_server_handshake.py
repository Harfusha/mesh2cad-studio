from __future__ import annotations
import json,os,subprocess,sys
from pathlib import Path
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
