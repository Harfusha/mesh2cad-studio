from __future__ import annotations
from pathlib import Path
import hashlib,json
import cadquery as cq
import pytest
from scan2cad_recovery.api import create_app
from fastapi.testclient import TestClient
from conftest import PLY,project_and_import


def test_upload_uses_only_explicit_file_unit_metadata(fixture_client):
    client, _ = fixture_client
    project = client.post('/api/v1/projects', json={'name': 'Metadata units'}).json()
    source = PLY.read_bytes()
    header_end = source.lower().find(b'end_header')
    assert header_end >= 0
    payload = source[:header_end] + b'comment units: mm\n' + source[header_end:]

    response = client.post(
        f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=units.ply",
        content=payload,
        headers={'Content-Type': 'application/octet-stream'},
    )

    assert response.status_code == 201, response.text
    uploaded = response.json()
    assert uploaded['unit_metadata'] == {
        'unit': 'mm',
        'scale_mm_per_source_unit': 1.0,
        'declaration': 'comment units: mm',
        'source': 'PLY header',
    }
    assert uploaded['calibrated'] is True
    preview = client.get(
        f"/api/v1/projects/{project['id']}/assets/{uploaded['asset_id']}/preview"
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()['units'] == 'mm'


def test_full_http_cad_roundtrip(fixture_client):
    c,root=fixture_client
    pid,aid=project_and_import(c); base=f'/api/v1/projects/{pid}'
    assert c.post(base+'/analyze',json={'expected_revision':1,'asset_id':aid}).status_code==409
    cal=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'independent-measurement','user_confirmed':True})
    assert cal.status_code==200,cal.text
    assert c.post(base+'/analyze',json={'expected_revision':1,'asset_id':aid}).status_code==409
    draft=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid})
    assert draft.status_code==201,draft.text
    j=draft.json(); assert j['status']=='REVIEW_REQUIRED' and j['revision']==3
    assert j['parameters']['hole_diameter']==pytest.approx(5,abs=1e-8)
    approval={'expected_revision':3,'asset_id':aid,'proposal_id':j['proposal_id'],
              'user_confirmed':False,**j['parameters']}
    assert c.post(base+'/cad/build',json=approval).status_code==409
    resp=c.post(base+'/cad/build',json={**approval,'user_confirmed':True})
    assert resp.status_code==201,resp.text
    model=resp.json();assert model['validation']['status']=='INSUFFICIENT_DATA'
    assert model['validation']['step_roundtrip']
    for name,item in model['artifacts'].items():
        r=c.get(item['url']);assert r.status_code==200
        assert hashlib.sha256(r.content).hexdigest()==item['sha256']
    step=root/'project_files'/pid/'cad'/model['candidate_id']/'model.step'
    assert step.exists();shape=cq.importers.importStep(str(step)).val()
    assert shape.isValid() and len(shape.Solids())==1
    assert shape.Volume()==pytest.approx(80*40*5-4*3.141592653589793*(2.5**2)*5,abs=.001)
    assert c.get(base).json()['revision']==4
    events=c.get(base+'/events').json()
    assert [x['type'] for x in events]==['PROJECT_CREATED','SCAN_IMPORTED','SCALE_CONFIRMED','CAD_PROPOSAL_CREATED','CAD_APPROVED_AND_BUILT']
    sse_resp = c.get(base+'/events/stream')
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    assert "event: PROJECT_CREATED" in sse_resp.text
    assert "event: CAD_APPROVED_AND_BUILT" in sse_resp.text
    # Raw hash remains unchanged across analysis and native STEP generation.
    raw=list((root/'project_files'/pid/'raw').glob('*.ply'))[0]
    assert hashlib.sha256(raw.read_bytes()).hexdigest()==hashlib.sha256(PLY.read_bytes()).hexdigest()


def test_unconfirmed_calibration_and_stale_revision(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    body={'expected_revision':1,'asset_id':aid,'scale_mm_per_source_unit':1.,
          'reference_id':'physical-reference','user_confirmed':False}
    assert c.post(base+'/calibrate',json=body).status_code==409
    assert c.post(base+'/calibrate',json={**body,'user_confirmed':True}).status_code==200
    assert c.post(base+'/calibrate',json={**body,'user_confirmed':True}).status_code==409
    assert c.post(base+'/calibrate',json={**body,'user_confirmed':True,'expected_revision':2}).status_code==409
    assert c.get(base).json()['revision']==2


def test_approximate_reference_cannot_be_saved_as_calibration(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    response=c.post(base+'/calibrate',json={
        'expected_revision':1,'asset_id':aid,'scale_mm_per_source_unit':1.,
        'reference_id':'user-stated-approximate-overall-dimensions-138x58x11-mm',
        'user_confirmed':True})
    assert response.status_code==409
    assert response.json()['error']['code']=='APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION'
    assert c.get(base).json()['revision']==1
    accepted=c.post(base+'/calibrate',json={
        'expected_revision':1,'asset_id':aid,'scale_mm_per_source_unit':1.,
        'reference_id':'průměr změřený posuvným měřítkem 8 mm','user_confirmed':True})
    assert accepted.status_code==200


def test_reopen_persistent_project(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c)
    app=create_app(root,token='N'*48)
    with TestClient(app,headers={'Authorization':'Bearer '+'N'*48}) as reopened:
        assert reopened.get('/api/v1/projects/'+pid).json()['revision']==1
        assert reopened.get('/api/v1/projects').json()[0]['id']==pid


def test_token_origin_and_filename_guards(fixture_client):
    c,root=fixture_client
    assert c.get('/api/v1/projects',headers={'Authorization':''}).status_code==401
    assert c.get('/api/v1/projects',headers={'Origin':'https://remote.attacker.test'}).status_code==403
    p=c.post('/api/v1/projects',json={'name':'secure'}).json(); pid=p['id']
    for filename in ('../hack.ply','..%2Fhack.ply','bad.exe'):
        r=c.post(f'/api/v1/projects/{pid}/upload',params={'expected_revision':0,'filename':filename},content=PLY.read_bytes())
        assert r.status_code==422
    assert c.get('/health').status_code==200
    assert c.get('/studio/').status_code==200
    assert c.get('/api/v1/projects/'+pid).json()['revision']==0


def test_rejects_tampered_scan_and_artifact(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    path=list((root/'project_files'/pid/'raw').glob('*.ply'))[0]
    path.write_bytes(path.read_bytes()+b'altered')
    cal=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
       'scale_mm_per_source_unit':1.,'reference_id':'measured-ref','user_confirmed':True})
    assert cal.status_code==200
    proposal=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid})
    assert proposal.status_code==409
    assert c.get(base).json()['revision']==2


def test_import_rejects_malformed_and_nonfinite_point_cloud(fixture_client):
    c,root=fixture_client
    p=c.post('/api/v1/projects',json={'name':'input guard'}).json();base=f'/api/v1/projects/{p["id"]}'
    for raw in (b'garbage',b'ply\nformat binary_little_endian 1.0\nend_header\n',
                b'ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\nnan 1 2\n1 2 3\n4 5 6\n'):
        r=c.post(base+'/upload?expected_revision=0&filename=bad.ply',content=raw)
        assert r.status_code==422,r.text
    assert c.get(base).json()['revision']==0


def test_uploaded_ply_must_not_hide_trailing_payload(fixture_client):
    c,root=fixture_client
    pid=c.post('/api/v1/projects',json={'name':'No hidden payload'}).json()['id']
    disguised=PLY.read_bytes()+b'\n\nextra non-vertex source data\n'
    result=c.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=bad.ply',content=disguised)
    assert result.status_code==422
    assert result.json()['error']['code']=='UNEXPECTED_TRAILING_DATA'
    assert c.get('/api/v1/projects/'+pid).json()['revision']==0


def test_download_requires_exact_stored_artifact_sha(fixture_client):
    c,root=fixture_client
    pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'known-ref','user_confirmed':True})
    j=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid}).json()
    built=c.post(base+'/cad/build',json={'expected_revision':3,'asset_id':aid,'proposal_id':j['proposal_id'],
        'user_confirmed':True,**j['parameters']}).json()
    target=root/'project_files'/pid/'cad'/built['candidate_id']/'model.step'
    target.write_bytes(target.read_bytes()+b'corrupt')
    response=c.get(built['artifacts']['model.step']['url'])
    assert response.status_code==409
    assert response.json()['error']['code']=='REFERENCED_FILE_HASH_MISMATCH'


def test_tessellated_open_surface_candidate_can_be_reopened(fixture_client):
    from scan2cad_recovery.store import Store, ident, utc

    client, root = fixture_client
    project = client.post('/api/v1/projects', json={'name': 'Open surface candidate'}).json()
    project_id = project['id']
    candidate_id = 'cad-' + 'a' * 24
    family = 'GENERAL_ARBITRARY_TESSELLATED_SURFACE'
    documents = {
        'model.cad.json': {'family': family, 'schema_version': 1},
        'validation.json': {
            'status': 'OPEN_SURFACE',
            'validation_kind': 'TESSELLATED_EXCHANGE_FORMAT',
            'surface_representation': 'TESSELLATED_AP242',
            'step_roundtrip_valid': True,
        },
        'lineage.json': {
            'candidate_id': candidate_id,
            'family': family,
            'status': 'CANDIDATE_REQUIRES_REVIEW',
            'schema_version': 1,
            'engine': 'VERIFIED_SOURCE_OPEN_SURFACE',
        },
    }
    artifacts = {
        'model.step': b'ISO-10303-21; open surface fixture',
        'model.stl': b'stored triangle mesh fixture',
        'model.py': b'# tessellated open surface candidate\n',
        **{name: (json.dumps(document, sort_keys=True) + '\n').encode()
           for name, document in documents.items()},
    }
    store = Store(root)
    with store.transaction() as connection:
        for name, raw in artifacts.items():
            relative_path = f'cad/{candidate_id}/{name}'
            digest = store.publish(project_id, relative_path, raw)
            connection.execute(
                'INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) '
                'VALUES(?,?,?,?,?,?,?)',
                (ident('artifact'), project_id, candidate_id, name, relative_path, digest, utc()),
            )

    response = client.get(
        f'/api/v1/projects/{project_id}/cad/candidates/{candidate_id}'
    )
    assert response.status_code == 200, response.text
    assert response.json()['lineage']['family'] == family
    assert response.json()['validation']['surface_representation'] == 'TESSELLATED_AP242'


def test_studio_uses_http_only_browser_session(fixture_client):
    _,root=fixture_client
    token='B'*48
    app=create_app(root,token=token)
    with TestClient(app,base_url='http://127.0.0.1:8765') as browser:
        page=browser.get('/studio/')
        assert page.status_code==200
        assert b'id="token"' not in page.content
        app_script=browser.get('/studio/app.js')
        assert app_script.status_code==200
        assert 'no-store' in app_script.headers.get('cache-control','')
        cookie=page.cookies.get('scan2cad_session')
        assert cookie==token
        set_cookie=page.headers['set-cookie'].lower()
        assert 'httponly' in set_cookie and 'samesite=strict' in set_cookie and 'path=/api/v1' in set_cookie
        assert browser.get('/api/v1/projects').status_code==200
        assert browser.get('/api/v1/projects',headers={'Origin':'http://evil.example'}).status_code==403
    with TestClient(app,base_url='http://127.0.0.1:8765') as anonymous:
        assert anonymous.get('/api/v1/projects').status_code==401
