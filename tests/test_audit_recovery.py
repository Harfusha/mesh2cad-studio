from pathlib import Path
import os
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,sqlite3,time
import pytest
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace, collect_orphan_artifacts, main as audit_main
from conftest import project_and_import
pytestmark = pytest.mark.integration


def test_audit_detects_valid_project_tampering_and_orphans(fixture_client):
    c,root=fixture_client
    pid,aid=project_and_import(c)
    assert audit_workspace(root)['status']=='PASS'
    orphan=root/'project_files'/pid/'raw'/'asset-000000000000000000000000.ply'
    orphan.write_bytes(b'orphan')
    report=audit_workspace(root)
    assert report['status']=='PASS' and any('ORPHAN' in x for x in report['warnings'])
    original=list((root/'project_files'/pid/'raw').glob('*.ply'))
    original=[x for x in original if x!=orphan][0]
    original.write_bytes(original.read_bytes()+b'edited')
    report=audit_workspace(root)
    assert report['status']=='FAIL' and any('HASH_MISMATCH' in x for x in report['errors'])


def test_audit_counts_and_verifies_reference_photo_artifacts(fixture_client):
    client,root=fixture_client
    pid,_=project_and_import(client)
    photo_id='photo-'+'a'*24
    relative=f'reference_photos/{photo_id}.jpg'
    photo=b'photo-bytes-for-audit'
    photo_path=root/'project_files'/pid/relative
    photo_path.parent.mkdir(parents=True)
    photo_path.write_bytes(photo)
    with sqlite3.connect(root/'project.sqlite') as db:
        db.execute(
            'INSERT INTO reference_photos '
            '(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) '
            'VALUES (?,?,?,?,?,?,?,?,?)',
            (photo_id,pid,relative,hashlib.sha256(photo).hexdigest(),'reference.jpg',
             'image/jpeg',1,1,'2026-11-14T00:00:00+00:00'),
        )
    report=audit_workspace(root)
    assert report['status']=='PASS'
    assert report['verified_files']==2
    assert not any(relative in warning for warning in report['warnings'])


def test_orphan_collection_dry_run_then_explicit_removal(fixture_client):
    client,root=fixture_client
    pid,_=project_and_import(client)
    orphan=root/'project_files'/pid/'raw'/('asset-'+'0'*24+'.ply')
    orphan.write_bytes(b'old orphan')
    old=time.time()-60*60*24*10
    os.utime(orphan,(old,old))
    preview=collect_orphan_artifacts(root,minimum_age_seconds=60*60*24*7)
    assert preview['status']=='DRY_RUN'
    assert preview['candidate_count']==1,preview
    assert orphan.is_file()
    assert audit_main(['--data-dir',str(root),'--collect-orphans'])==0
    removed=collect_orphan_artifacts(root,apply=True,minimum_age_seconds=60*60*24*7)
    assert removed['status']=='REMOVED'
    assert removed['removed_count']==1
    assert not orphan.exists()


def test_orphan_collection_protects_workflow_and_event_history(fixture_client):
    client,root=fixture_client
    pid,_=project_and_import(client)
    asset_id='asset-'+'0'*24
    orphan=root/'project_files'/pid/'raw'/(asset_id+'.ply')
    orphan.write_bytes(b'historical artifact')
    old=time.time()-60*60*24*10
    os.utime(orphan,(old,old))
    with sqlite3.connect(root/'project.sqlite') as db:
        db.execute('INSERT INTO events(project_id,type,payload,created_at) VALUES (?,?,?,?)',
                   (pid,'HISTORICAL_REFERENCE',json.dumps({'asset_id':asset_id}),'2026-11-01'))
        db.execute('INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) '
                   'VALUES (?,?,?,?,?,?,?,?)',
                   ('workflow-test',pid,'TEST','COMPLETED',None,json.dumps({'asset_id':asset_id}),
                    '2026-11-01','2026-11-01'))
    result=collect_orphan_artifacts(root,apply=True,minimum_age_seconds=60*60*24*7)
    assert result['status']=='PASS'
    assert result['removed_count']==0
    assert result['retained'] and result['retained'][0]['reason']=='REFERENCED_BY_DATABASE_HISTORY',result
    assert orphan.is_file()


def test_actual_concurrent_revision_cas(fixture_client):
    c,root=fixture_client
    pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}/calibrate'
    payload={'expected_revision':1,'asset_id':aid,'scale_mm_per_source_unit':1.,
             'reference_id':'independent-mm-reference','user_confirmed':True}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:c.post(base,json=payload).status_code,range(2)))
    assert sorted(results)==[200,409],results
    assert c.get(f'/api/v1/projects/{pid}').json()['revision']==2
    with sqlite3.connect(root/'project.sqlite') as db:
        assert db.execute('PRAGMA journal_mode').fetchone()[0]=='wal'
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert audit_workspace(root)['status']=='PASS'


def test_dns_rebinding_host_rejected(fixture_client):
    c,root=fixture_client
    r=c.get('/health',headers={'Host':'attacker.test:8765','Origin':'http://attacker.test:8765'})
    assert r.status_code==403 and r.json()['error']['code']=='HOST_DENIED'


def test_foreign_origin_rejected_on_loopback_host(tmp_path):
    client=TestClient(create_app(tmp_path/'origin','origin-test-token-'+'x'*40),base_url='http://127.0.0.1:8765')
    response=client.get('/health',headers={
        'Host':'127.0.0.1:8765','Origin':'http://attacker.test:8765'
    })
    assert response.status_code==403
    assert response.json()['error']['code']=='ORIGIN_DENIED'


def test_api_requires_unique_session_cookie_and_sets_http_only_cookie(tmp_path):
    token='session-test-token-'+'y'*40
    client=TestClient(create_app(tmp_path/'session',token),base_url='http://127.0.0.1')
    denied=client.get('/api/v1/projects')
    assert denied.status_code==401
    studio=client.get('/studio/')
    cookie=studio.headers['set-cookie'].lower()
    assert studio.status_code==200
    assert 'httponly' in cookie and 'samesite=strict' in cookie
    assert 'path=/api/v1' in cookie and studio.headers['cache-control']=='no-store'
    assert client.get('/api/v1/projects').status_code==200


def test_untrusted_symlinked_scan_refused(fixture_client,tmp_path):
    c,root=fixture_client
    pid,aid=project_and_import(c)
    folder=root/'project_files'/pid/'raw'
    raw=list(folder.glob('*.ply'))[0]
    other=tmp_path/'outside.ply';other.write_bytes(raw.read_bytes())
    raw.unlink()
    try:raw.symlink_to(other)
    except OSError:pytest.skip('filesystem has no symlinks')
    cal=c.post(f'/api/v1/projects/{pid}/calibrate',json={'expected_revision':1,'asset_id':aid,
       'scale_mm_per_source_unit':1.,'reference_id':'known-ref','user_confirmed':True})
    assert cal.status_code==200
    suggestion=c.post(f'/api/v1/projects/{pid}/analyze',json={'expected_revision':2,'asset_id':aid})
    assert suggestion.status_code==409
    assert audit_workspace(root)['status']=='FAIL'


def test_worker_never_receives_api_bearer_or_provider_keys(fixture_client,monkeypatch):
    from scan2cad_recovery import api as api_module
    c,root=fixture_client;pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}'
    c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'known-ref','user_confirmed':True})
    draft=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid}).json()
    monkeypatch.setenv('SCAN2CAD_SESSION_TOKEN','DO_NOT_LEAK')
    monkeypatch.setenv('OPENAI_API_KEY','UNRELATED_PROVIDER_SECRET')
    captured={}
    def intercept(*args,**kwargs):
        captured.update(kwargs['env'])
        return subprocess.CompletedProcess(args[0],2,'{"status":"REFUSED","code":"test"}','')
    import subprocess
    monkeypatch.setattr(api_module.subprocess,'run',intercept)
    result=c.post(base+'/cad/build',json={'expected_revision':3,'asset_id':aid,
        'proposal_id':draft['proposal_id'],'user_confirmed':True,**draft['parameters']})
    assert result.status_code==422
    assert 'SCAN2CAD_SESSION_TOKEN' not in captured
    assert 'OPENAI_API_KEY' not in captured
    assert c.get(base).json()['revision']==3


def test_read_only_audit_does_not_create_missing_database(tmp_path):
    from scan2cad_recovery.audit import audit_workspace
    missing=tmp_path/'not-existing'
    result=audit_workspace(missing)
    assert result['status']=='FAIL'
    assert not missing.exists()


def test_broken_cad_source_reference_is_rejected(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}'
    c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'known-ref','user_confirmed':True})
    j=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid,'family':'PLATE_FOUR_HOLES'}).json()
    from pathlib import Path
    proposal=root/'project_files'/pid/'proposals'/(j['proposal_id']+'.json')
    proposal.write_bytes(proposal.read_bytes()+b'malicious-tamper')
    result=c.post(base+'/cad/build',json={'expected_revision':3,'asset_id':aid,
        'proposal_id':j['proposal_id'],'user_confirmed':True,**j['parameters']})
    assert result.status_code==409
    assert result.json()['error']['code']=='REFERENCED_FILE_HASH_MISMATCH'
    assert c.get(base).json()['revision']==3


def test_workspace_audit_fails_if_artifact_table_is_missing(tmp_path):
    from scan2cad_recovery.store import Store

    with Store(tmp_path).connect() as connection:
        connection.execute("DROP TABLE artifacts")

    report = audit_workspace(tmp_path)
    assert report["status"] == "FAIL"
    assert "artifacts" in str(report["errors"])
