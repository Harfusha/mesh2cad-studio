"""Authoritative, explicit and immutable parametric CAD rebuild contract [D]."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import cadquery as cq
import pytest
from conftest import project_and_import
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace
from fastapi.testclient import TestClient
pytestmark = pytest.mark.integration


def prepared(fixture_client):
    c,root=fixture_client
    pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}'
    scale=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'independent-fixture-measurement',
        'user_confirmed':True})
    assert scale.status_code==200,scale.text
    proposal=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid,'family':'PLATE_FOUR_HOLES'})
    assert proposal.status_code==201,proposal.text
    doc=proposal.json()
    built=c.post(base+'/cad/build',json={'expected_revision':3,'asset_id':aid,
        'proposal_id':doc['proposal_id'],'user_confirmed':True,**doc['parameters']})
    assert built.status_code==201,built.text
    return c,root,pid,base,aid,doc,built.json()


def update(base,candidate,revision,changes,unlock=None,confirmed=True):
    return {'expected_revision':revision,'changes':changes,
            'unlock_parameters':list(changes) if unlock is None else unlock,
            'user_confirmed':confirmed}


def test_edit_locked_parameter_requires_explicit_unlock_and_produces_independent_cad(fixture_client):
    c,root,pid,base,aid,source,parent=prepared(fixture_client)
    parent_id=parent['candidate_id']
    detail=c.get(base+'/cad/candidates/'+parent_id)
    assert detail.status_code==200
    prior=detail.json()
    assert prior['lineage']['proposal_id']==source['proposal_id']
    assert prior['lineage']['parent_candidate_id'] is None
    assert prior['lineage']['status']=='USER_CONFIRMED'
    assert set(prior['artifacts'])=={'model.step','model.stl','model.cad.json','model.py','validation.json','lineage.json'}
    assert all(x['locked'] is True for x in prior['cad_ir']['parameters'].values())
    old_step=(root/'project_files'/pid/'cad'/parent_id/'model.step').read_bytes()
    original_sha=hashlib.sha256(old_step).hexdigest()
    denied=c.post(base+f'/cad/candidates/{parent_id}/rebuild',json=update(base,parent_id,4,{'thickness':5.5},unlock=[]))
    assert denied.status_code==409 and denied.json()['error']['code']=='LOCKED_PARAMETERS_REQUIRE_EXPLICIT_UNLOCK'
    assert c.get(base).json()['revision']==4
    denied=c.post(base+f'/cad/candidates/{parent_id}/rebuild',json=update(base,parent_id,4,{'thickness':5.5},confirmed=False))
    assert denied.status_code==409
    valid=c.post(base+f'/cad/candidates/{parent_id}/rebuild',json=update(base,parent_id,4,{'thickness':5.5}))
    assert valid.status_code==201,valid.text
    child=valid.json(); assert child['revision']==5 and child['candidate_id']!=parent_id
    assert child['parent_candidate_id']==parent_id
    assert child['validation']['status']=='INSUFFICIENT_DATA'
    child_id=child['candidate_id']
    current=c.get(base+'/cad/candidates/'+child_id).json()
    assert current['lineage']['parent_candidate_id']==parent_id
    assert current['lineage']['changed_parameters']=={'thickness':5.5}
    assert current['lineage']['source_sha256']==prior['lineage']['source_sha256']
    assert current['lineage']['parent_lineage_sha256']==prior['artifacts']['lineage.json']['sha256']
    assert current['cad_ir']['parameters']['thickness']=={'value':5.5,'source':'USER_CONFIRMED','locked':True}
    assert all(p['locked'] for p in current['cad_ir']['parameters'].values())
    assert hashlib.sha256((root/'project_files'/pid/'cad'/parent_id/'model.step').read_bytes()).hexdigest()==original_sha
    from math import pi
    step=root/'project_files'/pid/'cad'/child_id/'model.step'
    body=cq.importers.importStep(str(step)).val()
    assert body.isValid() and len(body.Solids())==1
    assert sum(f.geomType()=='CYLINDER' for f in body.Faces())==4
    assert body.Volume()==pytest.approx(80*40*5.5-4*pi*(2.5**2)*5.5,abs=.002)
    for name,entry in current['artifacts'].items():
        download=c.get(entry['url'])
        assert download.status_code==200 and hashlib.sha256(download.content).hexdigest()==entry['sha256']
    events=c.get(base+'/events').json()
    assert events[-1]['type']=='CAD_REBUILT'
    assert events[-1]['detail']['parent_candidate_id']==parent_id
    assert events[-1]['detail']['changed_parameters']=={'thickness':5.5}
    assert audit_workspace(root)['status']=='PASS'


def test_parent_remains_accessible_and_multi_generation_lineage_is_persistent(tmp_path):
    root = tmp_path / 'workspace'
    token = 'P' * 40
    with TestClient(create_app(root, token=token), base_url='http://127.0.0.1',
                    headers={'Authorization': 'Bearer ' + token}) as c:
        c,root,pid,base,aid,proposal,initial=prepared((c,root))
        parent_id=initial['candidate_id']
        first=c.post(base+f'/cad/candidates/{parent_id}/rebuild',json=update(base,parent_id,4,{'thickness':4.5}))
        assert first.status_code==201,first.text
        current=first.json()['candidate_id']
        second=c.post(base+f'/cad/candidates/{current}/rebuild',json=update(base,current,5,{'hole_diameter':4.8}))
        assert second.status_code==201,second.text
        child=second.json()['candidate_id']
        assert len(c.get(base+'/cad/candidates').json())==3
    project2=create_app(root,token='R'*40)
    with TestClient(project2,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'R'*40}) as again:
        assert again.get(base).json()['revision']==6
        root_info=again.get(base+'/cad/candidates/'+parent_id).json()['cad_ir']
        assert root_info['parameters']['thickness']['value']==pytest.approx(5)
        a=again.get(base+'/cad/candidates/'+current).json()
        b=again.get(base+'/cad/candidates/'+child).json()
        assert a['lineage']['parent_candidate_id']==parent_id
        assert b['lineage']['parent_candidate_id']==current
        assert b['cad_ir']['parameters']['thickness']['value']==pytest.approx(4.5)
        assert b['cad_ir']['parameters']['hole_diameter']['value']==pytest.approx(4.8)
        assert again.get(b['artifacts']['model.step']['url']).status_code==200
    assert audit_workspace(root)['status']=='PASS'


def test_stale_revision_wrong_project_and_invalid_edits_never_publish(fixture_client):
    c,root,pid,base,aid,proposal,built=prepared(fixture_client)
    parent=built['candidate_id'];url=base+'/cad/candidates/'+parent+'/rebuild'
    bad=[({'thickness':5.0},['thickness'],409),
         ({'unknown_parameter':2.0},['unknown_parameter'],422),
         ({'thickness':-1.0},['thickness'],422),
         ({'thickness':4.0},[],409),
         ({'thickness':100.0},['thickness'],422),
         ({'thickness':5.4},['width'],409)]
    for changes,unlocks,expected in bad:
        response=c.post(url,json=update(base,parent,4,changes,unlock=unlocks))
        assert response.status_code==expected,(changes,response.text)
    assert c.get(base).json()['revision']==4
    assert c.post(url,json=update(base,parent,3,{'thickness':5.4})).status_code==409
    other=c.post('/api/v1/projects',json={'name':'other project'}).json()['id']
    assert c.get(f'/api/v1/projects/{other}/cad/candidates/'+parent).status_code==404
    assert c.post(f'/api/v1/projects/{other}/cad/candidates/'+parent+'/rebuild',json=update(base,parent,0,{'thickness':5.4})).status_code==404
    assert c.post(base+'/cad/candidates/cad-000000000000000000000000/rebuild',json=update(base,parent,4,{'thickness':5.4})).status_code==404
    assert len(c.get(base+'/cad/candidates').json())==1


def test_tampered_parent_or_lineage_is_fail_closed(fixture_client):
    c,root,pid,base,aid,proposal,built=prepared(fixture_client)
    parent=built['candidate_id'];url=base+'/cad/candidates/'+parent+'/rebuild'
    corrupt=root/'project_files'/pid/'cad'/parent/'lineage.json'
    corrupt.write_bytes(corrupt.read_bytes()+b'CORRUPTED')
    response=c.post(url,json=update(base,parent,4,{'thickness':5.4}))
    assert response.status_code==409 and response.json()['error']['code']=='REFERENCED_FILE_HASH_MISMATCH'
    assert c.get(base+'/cad/candidates/'+parent).status_code==409
    assert c.get(base).json()['revision']==4
    assert len(c.get(base+'/cad/candidates').json())==1
    assert audit_workspace(root)['status']=='FAIL'


def test_source_scan_stays_immutable_and_worker_rejection_does_not_mutate_db(fixture_client):
    c,root,pid,base,aid,proposal,built=prepared(fixture_client)
    scan=list((root/'project_files'/pid/'raw').glob('*.ply'))[0]
    before=hashlib.sha256(scan.read_bytes()).hexdigest()
    parent=built['candidate_id'];url=base+'/cad/candidates/'+parent+'/rebuild'
    # Fits value range but violates geometric solid constraints.
    resp=c.post(url,json=update(base,parent,4,{'pitch_x':79.9}))
    assert resp.status_code==422,resp.text
    assert c.get(base).json()['revision']==4
    assert len(c.get(base+'/cad/candidates').json())==1
    assert hashlib.sha256(scan.read_bytes()).hexdigest()==before
    assert audit_workspace(root)['status']=='PASS'
