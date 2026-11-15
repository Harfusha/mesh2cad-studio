"""Actual Uvicorn TCP DA-001 lifecycle (not TestClient and not Windows)."""
from __future__ import annotations
import hashlib,os,socket,subprocess,sys,time
from pathlib import Path
import httpx
import cadquery as cq
from conftest import ROOT,PLY
import pytest
pytestmark = [pytest.mark.integration, pytest.mark.e2e, pytest.mark.slow]


def test_design_tcp_loopback_and_step_roundtrip(tmp_path):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='design-tcp-'+'n'*42
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port',str(port)],cwd=ROOT,env=env,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=80) as client:
            for _ in range(100):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('SERVER_NOT_LISTENING')
            assert client.get('/api/v1/projects').status_code==401
            client.headers['Authorization']='Bearer '+token
            project=client.post('/api/v1/projects',json={'name':'DA-001 real HTTP'})
            assert project.status_code==201
            pid=project.json()['id'];base=f'/api/v1/projects/{pid}'
            upload=client.post(base+'/upload',params={'expected_revision':0,'filename':'scan.ply'},content=PLY.read_bytes())
            assert upload.status_code==201;asset=upload.json()['asset_id']
            assert client.post(base+'/design-around/propose',json={}).status_code==422
            cal=client.post(base+'/calibrate',json={'expected_revision':1,'asset_id':asset,
                'scale_mm_per_source_unit':1.,'reference_id':'synthetic-test-reference','user_confirmed':True})
            assert cal.status_code==200
            payload={'expected_revision':2,'asset_id':asset,'reference_frame_confirmed':True,
                'clearance_mm':.3,'wall_mm':4,'guard_height_mm':8,'hole_diameter_mm':2,
                'assembly_travel_mm':25,'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]}
            candidate=client.post(base+'/design-around/propose',json=payload)
            assert candidate.status_code==201,candidate.text
            proposal=candidate.json();assert proposal['status']=='REVIEW_REQUIRED'
            declined=client.post(base+'/design-around/build',json={'expected_revision':3,'asset_id':asset,
                'design_proposal_id':proposal['design_proposal_id'],
                'mounting_points':proposal['suggested_mounting_points'],
                'user_confirmed':False,'acknowledge_incomplete_scan':True})
            assert declined.status_code==409
            response=client.post(base+'/design-around/build',json={'expected_revision':3,'asset_id':asset,
                'design_proposal_id':proposal['design_proposal_id'],
                'mounting_points':proposal['suggested_mounting_points'],
                'user_confirmed':True,'acknowledge_incomplete_scan':True})
            assert response.status_code==201,response.text
            result=response.json();assert result['clearance_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
            for data in result['artifacts'].values():
                r=client.get(data['url'])
                assert r.status_code==200 and hashlib.sha256(r.content).hexdigest()==data['sha256']
            shape=cq.importers.importStep(str(tmp_path/'workspace'/'project_files'/pid/'designs'/result['design_id']/'guard.step')).val()
            assert shape.isValid() and len(shape.Solids())==1
            assert abs(shape.Volume()-result['validation']['expected_volume_mm3'])<1e-5
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)
