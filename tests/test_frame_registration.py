"""[D] Known synthetic rigid pose, never automatic or independently verified."""
from __future__ import annotations
import hashlib
import io
import json
import math
import zipfile
from pathlib import Path
import numpy as np
import pytest
import cadquery as cq
from fastapi.testclient import TestClient
from conftest import PLY
from scan2cad_recovery.api import create_app
from scan2cad_recovery.audit import audit_workspace
from scan2cad_recovery.frame_registration import rigid_matrix,transform_points,RegistrationError,propose_automatic_frame
from scan2cad_recovery.workspace_backup import create,restore,verify
from fixtures.make_plate import points
pytestmark = pytest.mark.integration


def rotated_ply():
    p=points()
    R=np.asarray(rigid_matrix((0.,0.,30.),(0.,0.,0.)))[:3,:3]
    p=p@R.T+[11.,-7.,3.]
    header=['ply','format ascii 1.0',f'element vertex {len(p)}','property float x','property float y','property float z','end_header']
    return ('\n'.join(header+[' '.join(f'{v:.10f}' for v in row) for row in p])+'\n').encode()


def setup(fixture_client, scale=1.0):
    client,root=fixture_client
    p=client.post('/api/v1/projects',json={'name':'Known rigid registration'}).json()['id']
    base=f'/api/v1/projects/{p}'
    raw=rotated_ply()
    uploaded=client.post(base+'/upload?expected_revision=0&filename=rotated.ply',content=raw,
        headers={'Content-Type':'application/octet-stream'})
    assert uploaded.status_code==201,uploaded.text
    aid=uploaded.json()['asset_id']
    cal=client.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':scale,'reference_id':'synthetic-known-physical-mm',
        'user_confirmed':True})
    assert cal.status_code==200,cal.text
    rotation=np.asarray(rigid_matrix((0.,0.,-30.),(0.,0.,0.)))[:3,:3]
    translation=-(rotation@np.array([11.,-7.,3.]))
    payload={'asset_id':aid,'expected_revision':2,'rotation_deg':[0.,0.,-30.],
        'translation_mm':translation.tolist(),'reference_id':'measured-part-frame',
        'user_confirmed':True}
    return client,root,p,base,aid,raw,payload


def test_handedness_and_nonfinite_inputs():
    m=np.asarray(rigid_matrix([19,24,-31],[2,-3,5]))
    assert np.linalg.det(m[:3,:3])==pytest.approx(1.,abs=1e-12)
    np.testing.assert_allclose(m[:3,:3]@m[:3,:3].T,np.eye(3),atol=1e-12)
    cloud=np.array([[0,0,0],[1,2,3]])
    restored=transform_points(cloud,{'status':'USER_CONFIRMED','source_frame_id':'SCAN_CALIBRATED',
        'target_frame_id':'PART_LOCAL','method':'USER_SPECIFIED_XYZ_EULER_V1',
        'reference_id':'calibrated-ref','registration_id':'reg-123','source_asset_id':'asset-12',
        'rotation_deg':[19,24,-31],'translation_mm':[2,-3,5],'matrix':m.tolist(),
        'revision':2,'source':'USER_DEFINED','uncertainty':{'status':'UNKNOWN'}})
    np.testing.assert_allclose(restored,cloud@m[:3,:3].T+m[:3,3])
    for t in ([0,float('nan'),0],[0,0,float('inf')],[0,0,361]):
        with pytest.raises(RegistrationError):rigid_matrix(t,[0,0,0])


def test_unconfirmed_stale_and_immutability(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    assert c.post(b+'/frame/register',json={**valid,'user_confirmed':False}).status_code==409
    assert c.post(b+'/frame/register',json={**valid,'expected_revision':1}).status_code==409
    assert c.post(b+'/frame/register',json={**valid,'rotation_deg':[0,0,400]}).status_code==422
    assert c.get(b+'/frame/'+a).json()['status']=='NOT_REGISTERED'
    assert c.get(b).json()['revision']==2
    ok=c.post(b+'/frame/register',json=valid)
    assert ok.status_code==201,ok.text
    assert c.post(b+'/frame/register',json={**valid,'expected_revision':3}).status_code==409
    assert c.get(b).json()['revision']==3
    assert hashlib.sha256((root/'project_files'/p/'raw'/(a+'.ply')).read_bytes()).hexdigest()==hashlib.sha256(raw).hexdigest()


def test_cleaning_preview_uses_scan_frame_even_after_registration(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client, scale=2.0)
    before=c.get(b+f'/assets/{a}/preview?max_points=200').json()
    assert c.post(b+'/frame/register',json=valid).status_code == 201
    normal=c.get(b+f'/assets/{a}/preview?max_points=200').json()
    cleaning=c.get(b+f'/assets/{a}/preview?max_points=200&scan_frame=true').json()
    assert normal['frame_id'] == 'PART_LOCAL'
    assert cleaning['frame_id'] == 'SCAN_CALIBRATED'
    assert cleaning['scale_mm_per_source_unit'] == 2.0
    assert cleaning['registration_sha256'] is None
    assert cleaning['display_points'] == before['display_points']
    assert cleaning['bounds'] == before['bounds']


def test_rotated_scan_analyze_build_preview_and_full_backup(fixture_client,tmp_path):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    # Raw scan is not axis-aligned; detector must not invent its rotation.
    before=c.post(b+'/analyze',json={'expected_revision':2,'asset_id':a,'family':'PLATE_FOUR_HOLES'})
    assert before.status_code==422,before.text
    resp=c.post(b+'/frame/register',json=valid)
    assert resp.status_code==201,resp.text
    info=resp.json();assert info['source_frame_id']=='SCAN_CALIBRATED'
    assert info['target_frame_id']=='PART_LOCAL'
    regpath=root/'project_files'/p/'registrations'/(info['registration_id']+'.json')
    assert hashlib.sha256(regpath.read_bytes()).hexdigest()==info['sha256']
    preview=c.get(b+f'/assets/{a}/preview?max_points=2000')
    assert preview.status_code==200,preview.text
    view=preview.json()
    assert view['frame_id']=='PART_LOCAL' and view['registration_sha256']==info['sha256']
    assert view['bounds']['min']==pytest.approx([-40,-20,0],abs=1e-5)
    assert view['bounds']['extents']==pytest.approx([80,40,5],abs=1e-5)
    proposed=c.post(b+'/analyze',json={'expected_revision':3,'asset_id':a,'family':'PLATE_FOUR_HOLES'})
    assert proposed.status_code==201,proposed.text
    doc=proposed.json(); assert doc['registration_sha256']==info['sha256']
    assert doc['status']=='REVIEW_REQUIRED' and doc['source_frame_id']=='PART_LOCAL'
    assert doc['parameters']==pytest.approx({'length':80,'width':40,'thickness':5,
            'hole_diameter':5,'pitch_x':60,'pitch_y':20},abs=1e-5)
    result=c.post(b+'/cad/build',json={'expected_revision':4,'asset_id':a,'proposal_id':doc['proposal_id'],
        'user_confirmed':True,**doc['parameters']})
    assert result.status_code==201,result.text
    built=result.json();assert built['validation']['status']=='INSUFFICIENT_DATA'
    step=root/'project_files'/p/'cad'/built['candidate_id']/'model.step'
    solid=cq.importers.importStep(str(step)).val()
    assert solid.isValid() and solid.Volume()==pytest.approx(15607.300918,abs=.005)
    assert c.get(b+'/cad/candidates/'+built['candidate_id']).json()['lineage']['registration_sha256']==info['sha256']
    audit=audit_workspace(root)
    assert audit['status']=='PASS',audit
    backup=tmp_path/'workspace.s2cbak'
    assert create(root,backup)['status']=='CREATED'
    assert verify(backup)['status']=='VERIFIED'
    dest=tmp_path/'restored'
    assert restore(backup,dest)['status']=='RESTORED'
    assert audit_workspace(dest)['status']=='PASS'
    newapp=create_app(dest,token='N'*48)
    with TestClient(newapp,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'N'*48}) as c2:
        detail=c2.get(b+'/frame/'+a)
        assert detail.status_code==200 and detail.json()['sha256']==info['sha256']
        assert c2.get(b+f'/assets/{a}/preview?max_points=200').json()['frame_id']=='PART_LOCAL'


def test_registered_design_around_uses_part_local_bounds(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    assert c.post(b+'/frame/register',json=valid).status_code==201
    request={'expected_revision':3,'asset_id':a,'reference_frame_confirmed':True,
        'clearance_mm':.3,'wall_mm':4.,'guard_height_mm':8.,'hole_diameter_mm':2.,
        'assembly_travel_mm':25.,'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]}
    response=c.post(b+'/design-around/propose',json=request)
    assert response.status_code==201,response.text
    d=response.json();assert d['registration_sha256'] is not None
    assert d['source_frame_id']=='PART_LOCAL'
    assert d['reference_bbox_mm']['min']==pytest.approx([-40,-20,0],abs=1e-5)
    assert d['reference_bbox_mm']['max']==pytest.approx([40,20,5],abs=1e-5)
    assert d['collision_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
    ok=c.post(b+'/design-around/build',json={'expected_revision':4,'asset_id':a,
        'design_proposal_id':d['design_proposal_id'],'mounting_points':d['suggested_mounting_points'],
        'user_confirmed':True,'acknowledge_incomplete_scan':True})
    assert ok.status_code==201,ok.text
    lineage=next(iter((root/'project_files'/p/'designs'/ok.json()['design_id']).glob('*.lineage.json')))
    assert json.loads(lineage.read_text())['registration_sha256']==d['registration_sha256']


def test_tampered_registration_refused_everywhere(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    info=c.post(b+'/frame/register',json=valid).json()
    path=root/'project_files'/p/'registrations'/(info['registration_id']+'.json')
    path.write_bytes(path.read_bytes()+b'altered')
    for method,url in [('get',b+'/frame/'+a),('get',b+f'/assets/{a}/preview'),('post',b+'/analyze')]:
        resp=(c.get(url) if method=='get' else c.post(url,json={'expected_revision':3,'asset_id':a}))
        assert resp.status_code==409,(url,resp.text)
    assert audit_workspace(root)['status']=='FAIL'


def test_cross_project_registration_not_reusable(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    other=c.post('/api/v1/projects',json={'name':'Other project'}).json()['id']
    assert c.post(f'/api/v1/projects/{other}/frame/register',json={**valid,'expected_revision':0}).status_code==404
    assert c.get(f'/api/v1/projects/{other}/frame/{a}').status_code==404


def test_prior_unregistered_cad_proposal_cannot_be_built_after_frame_change(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    # Explicitly aligned RAW fixture for this integrity check (the rotated
    # source fails before registration); use a separate imported plate asset.
    original=c.post(b+'/upload?expected_revision=2&filename=original.ply',
      content=PLY.read_bytes(),headers={'Content-Type':'application/octet-stream'})
    assert original.status_code==201
    other=original.json()['asset_id']
    assert c.post(b+'/calibrate',json={'expected_revision':3,'asset_id':other,
       'scale_mm_per_source_unit':1.0,'reference_id':'known-reference','user_confirmed':True}).status_code==200
    proposal=c.post(b+'/analyze',json={'expected_revision':4,'asset_id':other,'family':'PLATE_FOUR_HOLES'})
    assert proposal.status_code==201,proposal.text
    doc=proposal.json();assert doc['registration_sha256'] is None
    reg=c.post(b+'/frame/register',json={**valid,'asset_id':other,'expected_revision':5,
       'rotation_deg':[0.,0.,0.],'translation_mm':[0.,0.,0.]})
    assert reg.status_code==201,reg.text
    built=c.post(b+'/cad/build',json={'expected_revision':6,'asset_id':other,
       'proposal_id':doc['proposal_id'],'user_confirmed':True,**doc['parameters']})
    assert built.status_code==409,built.text
    assert built.json()['error']['code']=='PROPOSAL_FRAME_CHANGED'
    assert not (root/'project_files'/p/'cad').exists()


def test_prior_unregistered_design_proposal_cannot_be_built_after_frame_change(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    design=c.post(b+'/design-around/propose',json={'expected_revision':2,'asset_id':a,
      'reference_frame_confirmed':True,'clearance_mm':.3,'wall_mm':4.,
      'guard_height_mm':8.,'hole_diameter_mm':2.,'assembly_travel_mm':25.,
      'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]})
    assert design.status_code==201
    proposal=design.json();assert proposal['registration_sha256'] is None
    reg=c.post(b+'/frame/register',json={**valid,'expected_revision':3})
    assert reg.status_code==201
    built=c.post(b+'/design-around/build',json={'expected_revision':4,'asset_id':a,
      'design_proposal_id':proposal['design_proposal_id'],
      'mounting_points':proposal['suggested_mounting_points'],'user_confirmed':True,
      'acknowledge_incomplete_scan':True})
    assert built.status_code==409,built.text
    assert built.json()['error']['code']=='DESIGN_PROPOSAL_FRAME_STALE'


def test_frame_registration_symlink_parent_is_refused(fixture_client,tmp_path):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    reg=c.post(b+'/frame/register',json=valid).json()
    directory=root/'project_files'/p/'registrations'
    moved=tmp_path/'registered-real';directory.rename(moved)
    try:directory.symlink_to(moved,target_is_directory=True)
    except OSError:pytest.skip('Symlink not supported')
    response=c.get(b+'/frame/'+a)
    assert response.status_code==409
    assert audit_workspace(root)['status']=='FAIL'
    with pytest.raises(Exception):create(root,tmp_path/'unsafe.s2cbak')


def test_concurrent_frame_confirmation_one_revision_wins(fixture_client):
    from concurrent.futures import ThreadPoolExecutor
    c,root,p,b,a,raw,valid=setup(fixture_client)
    # Each request uses an independent client; SQLite BEGIN IMMEDIATE enforces
    # only one user decision at the expected project revision.
    def post(_):
        with TestClient(create_app(root,token='S'*48),base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'S'*48}) as conn:
            return conn.post(b+'/frame/register',json=valid).status_code
    with ThreadPoolExecutor(max_workers=2) as exe:
        statuses=sorted(exe.map(post,range(2)))
    assert statuses==[201,409],statuses
    assert c.get(b).json()['revision']==3
    assert len(list((root/'project_files'/p/'registrations').glob('*.json')))==1


def test_matrix_corruption_detected_even_if_sqlite_hash_is_rewritten(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    registration=c.post(b+'/frame/register',json=valid).json()
    target=root/'project_files'/p/'registrations'/(registration['registration_id']+'.json')
    doc=json.loads(target.read_text())
    doc['matrix'][0][0]+=.1  # shear: no longer a valid Rz@Ry@Rx rigid frame
    contents=(json.dumps(doc,sort_keys=True,allow_nan=False)+'\n').encode()
    target.write_bytes(contents)
    import sqlite3
    with sqlite3.connect(root/'project.sqlite') as db:
        db.execute('UPDATE registrations SET sha256=? WHERE asset_id=?',(hashlib.sha256(contents).hexdigest(),a))
    detail=c.get(b+'/frame/'+a)
    assert detail.status_code==409,detail.text
    assert detail.json()['error']['code']=='FRAME_REGISTRATION_PROVENANCE_INVALID'


def test_registration_lineage_is_preserved_across_parametric_rebuild(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    confirmed=c.post(b+'/frame/register',json=valid).json()
    doc=c.post(b+'/analyze',json={'expected_revision':3,'asset_id':a,'family':'PLATE_FOUR_HOLES'}).json()
    built=c.post(b+'/cad/build',json={'expected_revision':4,'asset_id':a,
        'proposal_id':doc['proposal_id'],'user_confirmed':True,**doc['parameters']}).json()
    rebuilt=c.post(b+f'/cad/candidates/{built["candidate_id"]}/rebuild',json={
        'expected_revision':5,'user_confirmed':True,'changes':{'thickness':5.5},
        'unlock_parameters':['thickness']})
    assert rebuilt.status_code==201,rebuilt.text
    new=rebuilt.json()['candidate_id']
    old=c.get(b+'/cad/candidates/'+built['candidate_id']).json()['lineage']
    again=c.get(b+'/cad/candidates/'+new).json()['lineage']
    assert old['registration_sha256']==again['registration_sha256']==confirmed['sha256']
    assert again['parent_candidate_id']==built['candidate_id']


def test_confirm_frame_refuses_tampered_raw_without_changing_revision(fixture_client):
    c,root,p,b,a,raw,valid=setup(fixture_client)
    target=root/'project_files'/p/'raw'/(a+'.ply')
    target.write_bytes(target.read_bytes()+b'FRAUD')
    response=c.post(b+'/frame/register',json=valid)
    assert response.status_code==409,response.text
    assert c.get(b).json()['revision']==2
    assert not (root/'project_files'/p/'registrations').exists()


def test_propose_automatic_frame_pca_alignment():
    pts = points()
    # Apply synthetic rotation and translation
    R = np.asarray(rigid_matrix((15., -20., 35.), (0., 0., 0.)))[:3, :3]
    shifted = pts @ R.T + [100., -50., 25.]
    proposal = propose_automatic_frame(shifted)

    assert proposal['status'] == 'PROPOSED_PENDING_CONFIRMATION'
    assert proposal['method'] == 'AUTOMATIC_PCA_PRINCIPAL_AXES_V1'
    assert proposal['requires_user_confirmation'] is True
    assert len(proposal['rotation_deg']) == 3
    assert len(proposal['translation_mm']) == 3
    assert np.asarray(proposal['matrix']).shape == (4, 4)

    # Applying the proposed transform should center points near origin
    transformed = transform_points(shifted, {'matrix': proposal['matrix'], 'status': 'USER_CONFIRMED',
                                            'source_frame_id': 'SCAN_CALIBRATED', 'target_frame_id': 'PART_LOCAL',
                                            'method': 'USER_SPECIFIED_XYZ_EULER_V1', 'reference_id': 'ref-test',
                                            'registration_id': 'reg-test', 'source_asset_id': 'ast-test',
                                            'revision': 1, 'source': 'USER_DEFINED', 'uncertainty': {'status': 'UNKNOWN'},
                                            'rotation_deg': proposal['rotation_deg'],
                                            'translation_mm': proposal['translation_mm']})
    new_centroid = np.mean(transformed, axis=0)
    assert np.allclose(new_centroid, [0, 0, 0], atol=1e-2)


def test_api_propose_frame_endpoint(fixture_client):
    c, root, p, b, a, raw, valid = setup(fixture_client)
    res = c.post(f"{b}/frame/{a}/propose")
    assert res.status_code == 200, res.text
    data = res.json()
    assert data['asset_id'] == a
    assert data['status'] == 'PROPOSED_PENDING_CONFIRMATION'
    assert data['method'] == 'AUTOMATIC_PCA_PRINCIPAL_AXES_V1'
    assert data['requires_user_confirmation'] is True

