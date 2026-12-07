"""Bearer-protected HTTP workspace export; restore is intentionally CLI-only."""
from __future__ import annotations
import hashlib
from pathlib import Path
import secrets
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.workspace_backup import verify,restore
from scan2cad_recovery.audit import audit_workspace
from conftest import project_and_import
import pytest
pytestmark = pytest.mark.integration


def test_http_export_requires_bearer_and_explicit_unencrypted_ack(fixture_client,tmp_path):
    c,root=fixture_client
    project,asset=project_and_import(c)
    url='/api/v1/workspace/backup'
    assert c.post(url,json={'acknowledge_unencrypted':False}).status_code==409
    assert c.post(url,json={'acknowledge_unencrypted':True},headers={'Authorization':'Bearer wrong'}).status_code==401
    assert c.post(url,json={'acknowledge_unencrypted':True},headers={'Origin':'https://malicious.test'}).status_code==403
    response=c.post(url,json={'acknowledge_unencrypted':True})
    assert response.status_code==200,response.text[:300] if response.status_code!=200 else ''
    assert response.headers['content-type']=='application/octet-stream'
    assert response.headers['cache-control']=='no-store'
    assert response.headers['x-content-type-options']=='nosniff'
    assert response.content.startswith(b'PK')
    archive=tmp_path/'export.s2cbak';archive.write_bytes(response.content)
    assert verify(archive)['projects']==1
    restored=tmp_path/'new';assert restore(archive,restored)['status']=='RESTORED'
    assert audit_workspace(restored)['status']=='PASS'
    app=create_app(restored,token='L'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'L'*48}) as back:
        assert back.get('/api/v1/projects/'+project).json()['revision']==1
        assert back.get('/api/v1/projects/'+project+'/assets').json()[0]['asset_id']==asset


def test_html_offline_backup_cannot_restore_while_server_running(fixture_client):
    c,root=fixture_client
    html=c.get('/studio/').text
    js=c.get('/studio/dist/app.js').text
    backup_source=(Path(__file__).parents[1]/'web/app/workspace-backup-export.mts').read_text(encoding='utf-8')
    assert 'id="backup-export"' in html and 'id="backup-confirm"' in html
    assert 'createWorkspaceBackupExporter' in js
    assert "'/api/v1/workspace/backup'" in backup_source
    assert 'acknowledge_unencrypted: true' in backup_source
    for endpoint in ('/api/v1/workspace/restore','/api/v1/workspace/import'):
        r=c.post(endpoint,json={},headers={'Origin':'http://127.0.0.1'})
        assert r.status_code==404


def test_http_export_with_passphrase(fixture_client, tmp_path):
    c, root = fixture_client
    project, asset = project_and_import(c)
    url = '/api/v1/workspace/backup'
    valid_key = secrets.token_hex(16)

    # Passphrase too short (< 8) rejected
    r_short = c.post(url, json={'passphrase': 'short'})
    assert r_short.status_code == 422
    assert r_short.json()['detail']['code'] == 'PASSPHRASE_TOO_SHORT'

    # Valid passphrase succeeds without needing acknowledge_unencrypted=True
    resp = c.post(url, json={'passphrase': valid_key})
    assert resp.status_code == 200
    assert resp.headers['content-type'] == 'application/octet-stream'
    assert resp.content.startswith(b'S2C-WORKSPACE/2-ENC\n')

    enc_file = tmp_path / 'http_export.s2cenc'
    enc_file.write_bytes(resp.content)
    assert verify(enc_file, passphrase=valid_key)['status'] == 'VERIFIED'

    restored = tmp_path / 'http_restored'
    assert restore(enc_file, restored, passphrase=valid_key)['status'] == 'RESTORED'
    assert audit_workspace(restored)['status'] == 'PASS'

