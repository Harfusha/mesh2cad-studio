from __future__ import annotations
from pathlib import Path
import os
import pytest, shutil
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app

ROOT=Path(__file__).resolve().parents[1]
PLY=ROOT/'fixtures/synthetic_four_hole_plate.ply'

@pytest.fixture(autouse=True)
def allow_test_input_roots(monkeypatch,tmp_path):
    roots=(ROOT/'fixtures',tmp_path)
    monkeypatch.setenv('SCAN2CAD_ALLOWED_FILE_ROOTS',os.pathsep.join(map(str,roots)))

def _find_system_chrome():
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


def _find_playwright_chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as playwright:
            executable = playwright.chromium.executable_path
    except Exception:
        return None
    return executable if Path(executable).is_file() else None


def find_chrome():
    browser = _find_playwright_chromium() or _find_system_chrome()
    if browser is None and os.environ.get('SCAN2CAD_REQUIRE_BROWSER_E2E') == '1':
        raise RuntimeError('CHROMIUM_NOT_INSTALLED')
    return browser

@pytest.fixture
def fixture_client(tmp_path):
    app=create_app(tmp_path/'workspace',token='T'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'T'*48}) as c:
        yield c,tmp_path/'workspace'


def project_and_import(client):
    p=client.post('/api/v1/projects',json={'name':'Synthetic benchmark'});assert p.status_code==201,p.text
    project_id=p.json()['id']
    upload=client.post(f'/api/v1/projects/{project_id}/upload?expected_revision=0&filename=fixture.ply',
                       content=PLY.read_bytes(),headers={'Content-Type':'application/octet-stream'})
    assert upload.status_code==201,upload.text
    return project_id,upload.json()['asset_id']
