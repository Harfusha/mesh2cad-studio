"""Scale regression with three physical reference distances and fail-closed conflicts."""
from __future__ import annotations
import hashlib,math,sqlite3,json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from conftest import PLY,project_and_import
from scan2cad_recovery.calibration import multi_reference_scale,ReferenceConflict
from scan2cad_recovery.contracts import DistanceReference
from scan2cad_recovery.api import create_app
from scan2cad_recovery.store import Store
pytestmark = pytest.mark.integration


def refs(scale=2.0):
    return [{'reference_id':f'measurement-{i}',
             'scan_distance':float(x),'physical_distance_mm':float(x*scale),
             'sigma_mm':0.05} for i,x in enumerate((10,20,30),1)]


def body(asset,scale=2.0,rev=1,confirmed=True):
    return {'asset_id':asset,'expected_revision':rev,
            'reference_id':'independent-physical-caliper',
            'user_confirmed':confirmed,'references':refs(scale)}


def test_math_weighted_least_squares_and_scale_sigma():
    obs=[DistanceReference.model_validate(x) for x in refs()]
    doc=multi_reference_scale(obs)
    assert doc['scale_mm_per_source_unit']==pytest.approx(2.0,abs=1e-10)
    assert doc['reference_count']==3
    assert doc['status']=='USER_CONFIRMED'
    assert doc['method']=='WEIGHTED_MULTI_DISTANCE_V1'
    assert doc['quality']['rms_mm']==pytest.approx(0,abs=1e-9)
    assert doc['uncertainty']['status']=='CONDITIONAL_ON_USER_SUPPLIED_SIGMA'
    assert doc['uncertainty']['scale_sigma_mm_per_source_unit']==pytest.approx(0.05/math.sqrt(100+400+900))


def test_conflicting_reference_is_reported_independently_of_average(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    request=body(aid);request['references'][2]['physical_distance_mm']=90.0
    result=c.post(base+'/calibrate/references',json=request)
    assert result.status_code==409,result.text
    assert result.json()['error']['code']=='CALIBRATION_REFERENCE_CONFLICT'
    assert 'measurement-3' in result.json()['error']['details']['conflicting_reference_ids']
    assert c.get(base).json()['revision']==1
    assert c.get(base+'/calibration/'+aid).status_code==404
    good=c.post(base+'/calibrate/references',json=body(aid))
    assert good.status_code==200,good.text


def test_consistent_multi_scale_is_persistent_and_used_by_real_native_cad(tmp_path):
    root = tmp_path / 'workspace'
    token = 'Q' * 48
    with TestClient(create_app(root, token=token), base_url='http://127.0.0.1',
                    headers={'Authorization': 'Bearer ' + token}) as c:
        pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
        raw=list((root/'project_files'/pid/'raw').glob('*.ply'))[0]
        original=hashlib.sha256(raw.read_bytes()).hexdigest()
        answer=c.post(base+'/calibrate/references',json=body(aid))
        assert answer.status_code==200,answer.text
        assert answer.json()['revision']==2
        assert answer.json()['scale_mm_per_source_unit']==pytest.approx(2)
        persisted=c.get(base+'/calibration/'+aid)
        assert persisted.status_code==200
        assert persisted.json()['references'][0]['reference_id']=='measurement-1'
        assert persisted.json()['uncertainty']['not_metrological_certification']
        draft=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid,'family':'PLATE_FOUR_HOLES'})
        assert draft.status_code==201,draft.text
        j=draft.json();assert j['parameters']['length']==pytest.approx(160,abs=.001)
        assert j['parameters']['hole_diameter']==pytest.approx(10,abs=.001)
        built=c.post(base+'/cad/build',json={'expected_revision':3,'asset_id':aid,
                'proposal_id':j['proposal_id'],'user_confirmed':True,**j['parameters']})
        assert built.status_code==201,built.text
        assert built.json()['validation']['status']=='INSUFFICIENT_DATA'
    import cadquery as cq
    step=root/'project_files'/pid/'cad'/built.json()['candidate_id']/'model.step'
    shape=cq.importers.importStep(str(step)).val()
    assert shape.isValid() and len(shape.Solids())==1
    assert shape.Volume()==pytest.approx((80*40*5-4*math.pi*(2.5**2)*5)*8,abs=.01)
    assert hashlib.sha256(raw.read_bytes()).hexdigest()==original
    reopened=create_app(root,token=token)
    with TestClient(reopened,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+token}) as r:
        cal_res = r.get(base+'/calibration/'+aid)
        assert cal_res.status_code==200, f"status={cal_res.status_code} text={cal_res.text}"
        assert cal_res.json()['reference_count']==3
        assert r.get(base+'/cad/candidates/'+built.json()['candidate_id']).status_code==200


def test_confirmation_revision_immutability_and_invalid_input(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    assert c.post(base+'/calibrate/references',json=body(aid,confirmed=False)).status_code==409
    assert c.post(base+'/calibrate/references',json=body(aid,rev=0)).status_code==409
    d=body(aid);d['references'][1]['reference_id']=d['references'][0]['reference_id']
    assert c.post(base+'/calibrate/references',json=d).status_code==422
    d=body(aid);d['references'][0]['sigma_mm']=0.0
    assert c.post(base+'/calibrate/references',json=d).status_code==422
    d=body(aid);d['references'].pop()
    assert c.post(base+'/calibrate/references',json=d).status_code==422
    d=body(aid);d['references'][0]['physical_distance_mm']=float('nan')
    assert c.post(base+'/calibrate/references',content=json.dumps(d,allow_nan=True),
                  headers={'Content-Type':'application/json'}).status_code==422
    assert c.get(base).json()['revision']==1
    success=c.post(base+'/calibrate/references',json=body(aid))
    assert success.status_code==200
    assert c.post(base+'/calibrate/references',json=body(aid,rev=2)).status_code==409
    assert c.post(base+'/calibrate',json={'expected_revision':2,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'different','user_confirmed':True}).status_code==409


def test_legacy_sqlite_migration_adds_evidence_column(tmp_path):
    root=tmp_path/'legacy';root.mkdir()
    db=root/'project.sqlite'
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE calibrations(asset_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,scale REAL NOT NULL,reference_id TEXT NOT NULL,created_at TEXT NOT NULL)')
    from scan2cad_recovery.store_schema import migrate_project_store
    migrate_project_store(root)
    with sqlite3.connect(db) as c:
        fields=[x[1] for x in c.execute('PRAGMA table_info(calibrations)')]
        assert 'evidence_json' in fields
        c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES('a','p',2,'r','today')")
        assert 'USER_DIRECT_SCALE' in c.execute("SELECT evidence_json FROM calibrations").fetchone()[0]


def test_source_scale_evidence_corruption_is_detected(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c);base=f'/api/v1/projects/{pid}'
    assert c.post(base+'/calibrate/references',json=body(aid)).status_code==200
    with sqlite3.connect(root/'project.sqlite') as db:
        db.execute('UPDATE calibrations SET evidence_json=? WHERE asset_id=?',
                   ('{"method":"WEIGHTED_MULTI_DISTANCE_V1","scale_mm_per_source_unit":999}',aid))
    result=c.get(base+'/calibration/'+aid)
    assert result.status_code==409 and result.json()['error']['code']=='CALIBRATION_SCALE_MISMATCH'
