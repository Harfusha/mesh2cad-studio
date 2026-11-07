from __future__ import annotations
from pathlib import Path
import pytest, shutil
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app

ROOT=Path(__file__).resolve().parents[1]
PLY=ROOT/'fixtures/synthetic_four_hole_plate.ply'

def find_chrome():
    for name in ('chromium', 'google-chrome', 'chrome', 'msedge'):
        p = shutil.which(name)
        if p: return p
    for path in (
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
    ):
        if Path(path).is_file(): return path
    return None

@pytest.fixture
def fixture_client(tmp_path):
    app=create_app(tmp_path/'workspace',token='T'*48)
    with TestClient(app,headers={'Authorization':'Bearer '+'T'*48}) as c:
        yield c,tmp_path/'workspace'


def project_and_import(client):
    p=client.post('/api/v1/projects',json={'name':'Synthetic benchmark'});assert p.status_code==201,p.text
    project_id=p.json()['id']
    upload=client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=fixture.ply',
                       content=PLY.read_bytes(),headers={'Content-Type':'application/octet-stream'})
    assert upload.status_code==201,upload.text
    return project_id,upload.json()['asset_id']
