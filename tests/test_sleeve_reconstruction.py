"""Real synthesized measured surface -> isolated worker -> immutable CadQuery STEP.

User confirmations in these tests are scripted test harness approvals, not physical
metrological proof. No ground truth CAD is read by the production detector.
"""
from __future__ import annotations
import hashlib, json, math, tempfile
from contextlib import contextmanager
from pathlib import Path
import cadquery as cq
import numpy as np
import pytest
from fastapi.testclient import TestClient
from scan2cad_recovery.api import create_app
from scan2cad_recovery.geometry import GeometryError
from scan2cad_recovery.sleeve_geometry import sleeve_proposal
from scan2cad_recovery.cad_worker import build_sleeve,BuildError
from fixtures.make_sleeve import sleeve_points,save_ply
pytestmark = pytest.mark.integration

SOURCE=Path(__file__).resolve().parents[1]/'fixtures/synthetic_annular_sleeve.ply'

@contextmanager
def _open_scene(tmp_path):
    app=create_app(tmp_path/'workspace',token='S'*48)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'S'*48}) as c:
        project=c.post('/api/v1/projects',json={'name':'Synthetic sleeve'}).json()
        pid=project['id'];base=f'/api/v1/projects/{pid}'
        upload=c.post(base+'/upload?expected_revision=0&filename=sleeve.ply',
                      content=SOURCE.read_bytes(),headers={'Content-Type':'application/octet-stream'})
        assert upload.status_code==201,upload.text
        aid=upload.json()['asset_id']
        yield c,base,pid,aid,tmp_path


@pytest.fixture
def scene(tmp_path):
    with _open_scene(tmp_path) as values:
        yield values


def calibrated(scene):
    c,b,p,a,*_=scene
    r=c.post(b+'/calibrate',json={'expected_revision':1,'asset_id':a,'scale_mm_per_source_unit':1.,
                                   'reference_id':'measured-cylinder-reference','user_confirmed':True})
    assert r.status_code==200,r.text


def registered(scene):
    c,b,p,a,*_=scene
    result=c.post(b+'/frame/register',json={'expected_revision':2,'asset_id':a,
        'rotation_deg':[0.,0.,0.],'translation_mm':[0.,0.,0.],
        'reference_id':'physical-fixture-frame','user_confirmed':True})
    assert result.status_code==201,result.text


def proposed(scene,revision=3):
    c,b,p,a,*_=scene
    return c.post(b+'/analyze',json={'expected_revision':revision,'asset_id':a,
                'family':'COAXIAL_THROUGH_BORE_SLEEVE'})


def test_measured_cylindrical_walls_and_caps():
    cloud=sleeve_points()
    doc=sleeve_proposal(cloud)
    assert doc['status']=='REVIEW_REQUIRED'
    assert doc['family']=='COAXIAL_THROUGH_BORE_SLEEVE'
    assert doc['parameters']==pytest.approx({'outer_radius':15,'bore_radius':6,'height':16},abs=1e-6)
    assert len(doc['quality']['observed_ends'])==2
    for wall in doc['quality']['cylinders'].values():
        assert wall['angular_coverage_deg']>350
        assert wall['axial_coverage_mm']>9
        assert wall['rms']<1e-6
    assert doc['uncertainty']['status']=='UNKNOWN'


def test_incomplete_or_invalid_sleeves_fail_closed():
    for p in (sleeve_points(partial_bore=True), sleeve_points(missing_cap=True)):
        with pytest.raises(GeometryError):sleeve_proposal(p)
    p=sleeve_points();p[0,0]=np.nan
    with pytest.raises(GeometryError):sleeve_proposal(p)
    with pytest.raises(GeometryError):sleeve_proposal(np.zeros((100,3)))
    p=sleeve_points();p[:,0]+=9
    with pytest.raises(GeometryError):sleeve_proposal(p)


def test_native_sleeve_step_and_editable_python(tmp_path):
    res=build_sleeve({'outer_radius':15.0,'bore_radius':6.0,'height':16.0},tmp_path/'native')
    assert res['status']=='INSUFFICIENT_DATA'
    assert res['step_roundtrip_valid']
    assert res['volume_mm3']==pytest.approx(math.pi*(15**2-6**2)*16,rel=1e-8)
    imported=cq.importers.importStep(str(tmp_path/'native/model.step')).val()
    assert imported.isValid() and len(imported.Solids())==1
    assert imported.Volume()==pytest.approx(res['volume_mm3'],rel=1e-7)
    text=(tmp_path/'native/model.py').read_text()
    compile(text,'model.py','exec')
    ir=json.loads((tmp_path/'native/model.cad.json').read_text())
    assert ir['family']=='COAXIAL_THROUGH_BORE_SLEEVE' and ir['features'][0]['operation']=='REVOLVE'
    assert '.revolve(' in text


def test_native_invalid_dimensions_refused(tmp_path):
    for p in ({'outer_radius':6.,'bore_radius':6.,'height':16.},
              {'outer_radius':15.,'bore_radius':0.,'height':16.},
              {'outer_radius':15.,'bore_radius':6.,'height':float('nan')},
              {'outer_radius':15.,'bore_radius':6.,'height':16.,'extra':3.}):
        with pytest.raises(BuildError):build_sleeve(p,tmp_path/'reject')
    assert not (tmp_path/'reject').exists()


def test_http_requires_calibration_and_part_frame(scene):
    c,b,p,a,*_=scene
    assert proposed(scene,1).status_code==409
    calibrated(scene)
    noframe=proposed(scene,2)
    assert noframe.status_code==409
    assert 'SLEEVE_PART_FRAME_CONFIRMATION_REQUIRED' in noframe.text
    registered(scene)
    doc=proposed(scene)
    assert doc.status_code==201,doc.text
    j=doc.json()
    assert j['family']=='COAXIAL_THROUGH_BORE_SLEEVE' and j['revision']==4
    assert j['source_frame_id']=='PART_LOCAL'
    assert j['registration_sha256'] is not None
    assert j['parameters']['bore_radius']==pytest.approx(6,abs=1e-5)
    assert c.get(b).json()['revision']==4
    assert proposed(scene,3).status_code==409


def test_http_sleeve_build_rebuild_and_persistent_lineage(tmp_path):
    with _open_scene(tmp_path) as scene_data:
        c, b, _, a, root = scene_data
        calibrated(scene_data);registered(scene_data)
        suggestion=proposed(scene_data).json()
        params=suggestion['parameters']
        payload={'expected_revision':4,'asset_id':a,'proposal_id':suggestion['proposal_id'],
                 'user_confirmed':False,**params}
        assert c.post(b+'/cad/build/sleeve',json=payload).status_code==409
        # A sleeve proposal must not be consumable using the legacy plate route.
        plate=c.post(b+'/cad/build',json={'expected_revision':4,'asset_id':a,'proposal_id':suggestion['proposal_id'],
                'user_confirmed':True,'length':80.,'width':40.,
                'thickness':5.,'hole_diameter':5.,'pitch_x':60.,'pitch_y':20.})
        assert plate.status_code==409
        result=c.post(b+'/cad/build/sleeve',json={**payload,'user_confirmed':True})
        assert result.status_code==201,result.text
        built=result.json();assert built['revision']==5
        assert built['validation']['status']=='INSUFFICIENT_DATA'
        original_step=None
        for kind,artifact in built['artifacts'].items():
            response=c.get(artifact['url'])
            assert response.status_code==200
            assert hashlib.sha256(response.content).hexdigest()==artifact['sha256']
            if kind=='model.step':original_step=response.content
        info=c.get(b+'/cad/candidates/'+built['candidate_id']).json()
        assert info['cad_ir']['family']=='COAXIAL_THROUGH_BORE_SLEEVE'
        assert info['lineage']['family']=='COAXIAL_THROUGH_BORE_SLEEVE'
        assert set(info['cad_ir']['parameters'])=={'outer_radius','bore_radius','height'}
        changed={'outer_radius':15.75}
        path=b+'/cad/candidates/'+built['candidate_id']+'/rebuild'
        assert c.post(path,json={'expected_revision':5,'user_confirmed':False,'changes':changed,
                'unlock_parameters':['outer_radius']}).status_code==409
        assert c.post(path,json={'expected_revision':5,'user_confirmed':True,'changes':changed,
                'unlock_parameters':[]}).status_code==409
        assert c.post(path,json={'expected_revision':5,'user_confirmed':True,'changes':{'length':100.},
                'unlock_parameters':['length']}).status_code==409
        new=c.post(path,json={'expected_revision':5,'user_confirmed':True,'changes':changed,
                'unlock_parameters':['outer_radius']})
        assert new.status_code==201,new.text
        after=new.json();assert after['parent_candidate_id']==built['candidate_id']
        assert after['revision']==6 and after['validation']['step_roundtrip_valid']
        assert after['validation']['volume_mm3']>built['validation']['volume_mm3']
        old_download=c.get(built['artifacts']['model.step']['url'])
        assert old_download.content==original_step
        assert c.post(path,json={'expected_revision':5,'user_confirmed':True,'changes':changed,
                'unlock_parameters':['outer_radius']}).status_code==409
    # Re-open only after the first server has shut down cleanly.
    reopen=create_app(root/'workspace',token='S'*48)
    with TestClient(reopen,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'S'*48}) as again:
        assert again.get(b).json()['revision']==6
        persisted=again.get(b+'/cad/candidates/'+after['candidate_id'])
        assert persisted.status_code==200
        assert persisted.json()['lineage']['parent_candidate_id']==built['candidate_id']
        assert persisted.json()['cad_ir']['parameters']['outer_radius']['value']==15.75


def test_http_wrong_family_and_malformed_parameters(scene):
    c,b,p,a,*_=scene
    calibrated(scene);registered(scene)
    suggestion=proposed(scene).json();params=suggestion['parameters']
    for update in ({'bore_radius':15.}, {'outer_radius':-1.}):
        data={**params,**update}
        response=c.post(b+'/cad/build/sleeve',json={'expected_revision':4,'asset_id':a,
           'proposal_id':suggestion['proposal_id'],'user_confirmed':True,**data})
        assert response.status_code==422,response.text
        assert c.get(b).json()['revision']==4
    nan_payload={'expected_revision':4,'asset_id':a,'proposal_id':suggestion['proposal_id'],
        'user_confirmed':True,**params,'height':float('nan')}
    assert c.post(b+'/cad/build/sleeve',content=json.dumps(nan_payload),
        headers={'Content-Type':'application/json'}).status_code==422
    bad=c.post(b+'/cad/build/sleeve',json={'expected_revision':4,'asset_id':a,
        'proposal_id':suggestion['proposal_id'],'user_confirmed':True,
        'outer_radius':15.,'bore_radius':6.,'height':16.,'length':80.})
    assert bad.status_code==422


def test_http_tampered_proposal_never_builds(scene):
    c,b,p,a,root=scene
    calibrated(scene);registered(scene)
    doc=proposed(scene).json()
    path=root/'workspace'/'project_files'/p/'proposals'/(doc['proposal_id']+'.json')
    path.write_bytes(path.read_bytes()+b'altered')
    result=c.post(b+'/cad/build/sleeve',json={'expected_revision':4,'asset_id':a,'proposal_id':doc['proposal_id'],
        'user_confirmed':True,**doc['parameters']})
    assert result.status_code==409
    assert c.get(b).json()['revision']==4


def test_http_download_integrity_and_not_verified(scene):
    c,b,p,a,root=scene
    calibrated(scene);registered(scene)
    doc=proposed(scene).json()
    built=c.post(b+'/cad/build/sleeve',json={'expected_revision':4,'asset_id':a,
        'proposal_id':doc['proposal_id'],'user_confirmed':True,**doc['parameters']}).json()
    assert built['validation']['status']=='INSUFFICIENT_DATA'
    target=root/'workspace'/'project_files'/p/'cad'/built['candidate_id']/'model.step'
    target.write_bytes(target.read_bytes()+b'BAD')
    assert c.get(built['artifacts']['model.step']['url']).status_code==409


def test_http_preview_keeps_legacy_worker_contract(scene):
    """Adding geometry family may not leak --family into the preview worker."""
    c,b,p,a,*_=scene
    preview=c.get(b+'/assets/'+a+'/preview?max_points=1200')
    assert preview.status_code==200,preview.text
    assert preview.json()['status']=='PREVIEW_ONLY'
    assert preview.json()['frame_id']=='SCAN_RAW'
    calibrated(scene);registered(scene)
    p2=c.get(b+'/assets/'+a+'/preview?max_points=1200')
    assert p2.status_code==200,p2.text
    assert p2.json()['frame_id']=='PART_LOCAL'
    assert p2.json()['display_point_count']==1200


def test_rotated_sleeve_requires_and_uses_explicit_inverse_registration(tmp_path):
    """A scan with unknown pose cannot be silently interpreted as PART_LOCAL."""
    from scan2cad_recovery.frame_registration import rigid_matrix
    cloud=sleeve_points()
    rotation=np.asarray(rigid_matrix([0,0,30],[0,0,0]))[:3,:3]
    translation=np.array([11.,-7.,3.])
    filename=save_ply(cloud@rotation.T+translation,tmp_path/'rotated.ply')
    token='Y'*48
    with TestClient(create_app(tmp_path/'workspace',token=token),base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+token}) as c:
        pid=c.post('/api/v1/projects',json={'name':'Rotated sleeve'}).json()['id']
        base=f'/api/v1/projects/{pid}'
        upload=c.post(base+'/upload?expected_revision=0&filename=rotated.ply',
            content=filename.read_bytes()).json()
        asset=upload['asset_id']
        assert c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':asset,
            'scale_mm_per_source_unit':1.,'reference_id':'synthetic-scale-ref','user_confirmed':True}).status_code==200
        assert c.post(base+'/analyze',json={'expected_revision':2,'asset_id':asset,
            'family':'COAXIAL_THROUGH_BORE_SLEEVE'}).status_code==409
        inv=np.asarray(rigid_matrix([0,0,-30],[0,0,0]))[:3,:3]
        shift=-(inv@translation)
        frame=c.post(base+'/frame/register',json={'expected_revision':2,'asset_id':asset,
            'rotation_deg':[0.,0.,-30.],'translation_mm':shift.tolist(),
            'reference_id':'known-synthetic-inverse','user_confirmed':True})
        assert frame.status_code==201,frame.text
        proposed=c.post(base+'/analyze',json={'expected_revision':3,'asset_id':asset,
            'family':'COAXIAL_THROUGH_BORE_SLEEVE'})
        assert proposed.status_code==201,proposed.text
        assert proposed.json()['parameters']==pytest.approx({'outer_radius':15.,'bore_radius':6.,'height':16.},abs=1e-5)


def test_two_concurrent_sleeve_confirmations_have_single_cas_winner(scene):
    from concurrent.futures import ThreadPoolExecutor
    c,b,p,a,*_=scene
    calibrated(scene);registered(scene)
    draft=proposed(scene).json()
    payload={'expected_revision':4,'asset_id':a,'proposal_id':draft['proposal_id'],
             'user_confirmed':True,**draft['parameters']}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:c.post(b+'/cad/build/sleeve',json=payload),range(2)))
    assert sorted(response.status_code for response in responses)==[201,409]
    assert c.get(b).json()['revision']==5
    assert len(c.get(b+'/cad/candidates').json())==1


def test_openapi_contract_and_legacy_default_is_stable(tmp_path):
    app=create_app(tmp_path/'empty',token='Q'*48)
    openapi=app.openapi()
    assert openapi['info']['version']=='0.6.0'
    prefix='/api/v1/projects/{pid}'
    assert 'post' in openapi['paths'][prefix+'/cad/build/sleeve']
    contract=openapi['components']['schemas']['ApprovedSleeve']
    assert {'outer_radius','bore_radius','height','user_confirmed'}<=set(contract['required'])
    analyze=openapi['components']['schemas']['Analyze']['properties']['family']
    assert analyze.get('default') in ('PLATE_FOUR_HOLES', 'GENERAL_ARBITRARY')
    assert 'COAXIAL_THROUGH_BORE_SLEEVE' in analyze['enum']
    generated=Path(__file__).resolve().parents[1]/'contracts/openapi_generated.json'
    assert json.loads(generated.read_text(encoding='utf-8')) == openapi
