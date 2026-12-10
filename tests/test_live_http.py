"""Live loopback TCP proof, not a browser click-through or Windows packaging test."""
import json,os,socket,subprocess,sys,time
from pathlib import Path
import httpx
from conftest import ROOT,PLY
import pytest
pytestmark = [pytest.mark.integration, pytest.mark.e2e, pytest.mark.slow]


def test_real_uvicorn_loopback_full_workflow(tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='actual-http-smoke-token-'+'x'*32
    command=[sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path/'tcp-workspace'),'--port',str(port)]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    proc=subprocess.Popen(command,cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=85,trust_env=False) as c:
            for _ in range(80):
                try:
                    health=c.get('/health')
                    if health.status_code==200:break
                except httpx.ConnectError:pass
                time.sleep(.1)
            assert health.json()['status']=='ok'
            assert c.get('/api/v1/projects').status_code==401
            c.headers.update({'Authorization':'Bearer '+token})
            p=c.post('/api/v1/projects',json={'name':'TCP smoke'})
            assert p.status_code==201,p.text
            pid=p.json()['id'];base='/api/v1/projects/'+pid
            asset=c.post(base+'/upload',params={'expected_revision':0,'filename':'plate.ply'},content=PLY.read_bytes())
            assert asset.status_code==201,asset.text;aid=asset.json()['asset_id']
            scale=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
                'scale_mm_per_source_unit':1.,'reference_id':'fixture-mm','user_confirmed':True})
            assert scale.status_code==200,scale.text
            proposal=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid,'family':'PLATE_FOUR_HOLES'})
            assert proposal.status_code==201,proposal.text
            payload={'expected_revision':3,'proposal_id':proposal.json()['proposal_id'],'asset_id':aid,
                     'user_confirmed':True,**proposal.json()['parameters']}
            cad=c.post(base+'/cad/build',json=payload)
            assert cad.status_code==201,cad.text
            assert cad.json()['validation']['status']=='INSUFFICIENT_DATA'
            for info in cad.json()['artifacts'].values():
                r=c.get(info['url']);assert r.status_code==200 and r.content
    finally:
        proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
