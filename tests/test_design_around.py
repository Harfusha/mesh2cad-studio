"""DA-001 restricted frame: evidence-backed envelopes, continuous sweep, real STEP."""
from __future__ import annotations
import hashlib,json,math
from pathlib import Path
import numpy as np
import pytest
import cadquery as cq
from conftest import project_and_import
from scan2cad_recovery.design_around import design_plan,DesignError,validate_mounting_points
from scan2cad_recovery.audit import audit_workspace
pytestmark = pytest.mark.integration

BASE={'reference_frame_confirmed':True,'clearance_mm':.3,'wall_mm':4.,
      'guard_height_mm':8.,'hole_diameter_mm':2.,'assembly_travel_mm':25.,
      'assembly_direction':'APPROACH_NEG_Z','forbidden_volumes':[]}

def prepared(client):
    pid,asset=project_and_import(client)
    base=f'/api/v1/projects/{pid}'
    r=client.post(base+'/calibrate',json={'expected_revision':1,'asset_id':asset,
        'scale_mm_per_source_unit':1.,'reference_id':'physical-ref','user_confirmed':True})
    assert r.status_code==200,r.text
    return pid,asset,base

def propose(c,base,asset,**changes):
    return c.post(base+'/design-around/propose',json={**BASE,'expected_revision':2,'asset_id':asset,**changes})

def build(c,base,asset,doc,**changes):
    return c.post(base+'/design-around/build',json={'expected_revision':3,'asset_id':asset,
         'design_proposal_id':doc['design_proposal_id'],
         'mounting_points':doc['suggested_mounting_points'],
         'user_confirmed':True,'acknowledge_incomplete_scan':True,**changes})


def test_geometric_clearance_and_continuous_sweep_not_just_endpoints():
    p=np.asarray([[x,y,z] for x in (-40,40) for y in (-20,20) for z in (0,5)]*20,dtype=float)
    free=design_plan(p,clearance_mm=.3,wall_mm=4,height_mm=8,
        hole_diameter_mm=2,assembly_travel_mm=25,forbidden_volumes=[])
    assert free['collision_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
    assert free['geometry']['reference_envelope_lateral_clearance_mm']==pytest.approx(.3)
    assert free['assembly_sweep']['segments_checked']=='EXACT_CONTINUOUS_AXIS_Z_AABB_SWEEP'
    assert free['reference_surface_coverage']=='UNKNOWN' and free['contact_regions']==[]
    collision=design_plan(p,clearance_mm=.3,wall_mm=4,height_mm=8,
        hole_diameter_mm=2,assembly_travel_mm=25,
        forbidden_volumes=[{'name':'tool-cable','min_xyz_mm':[42,-1,14],
                            'max_xyz_mm':[43,1,16]}])
    assert collision['collision_result']=='POSSIBLE_COLLISION'
    assert collision['assembly_sweep']['collisions'][0]['name']=='tool-cable'
    assert validate_mounting_points(free,free['suggested_mounting_points'])


def test_rejects_bad_measured_shape_and_montage():
    p=np.zeros((60,3));p[:,0]=np.arange(60)
    with pytest.raises(DesignError):design_plan(p,clearance_mm=.3,wall_mm=4,height_mm=8,
        hole_diameter_mm=2,assembly_travel_mm=25,forbidden_volumes=[])
    p=np.asarray([[x,y,z] for x in (-40,40) for y in (-20,20) for z in (0,5)]*20,dtype=float)
    kwargs=dict(clearance_mm=.3,wall_mm=4,height_mm=8,hole_diameter_mm=2,assembly_travel_mm=25,forbidden_volumes=[])
    for change in [{'clearance_mm':float('nan')},{'wall_mm':1},{'height_mm':2},
                   {'hole_diameter_mm':4},{'assembly_travel_mm':0}]:
        with pytest.raises(DesignError):design_plan(p,**(kwargs|change))
    plan=design_plan(p,**kwargs)
    pts=plan['suggested_mounting_points']
    with pytest.raises(DesignError,match='FOUR_MOUNTING_POINTS_REQUIRED'):validate_mounting_points(plan,pts[:3])
    with pytest.raises(DesignError,match='MOUNT_POINTS_NOT_IN_FOUR_CORNERS'):validate_mounting_points(plan,[pts[0]]*4)
    with pytest.raises(DesignError,match='MOUNTING_HOLE_LIGAMENT_UNSAFE'):
        validate_mounting_points(plan,[{'x_mm':-40.4,'y_mm':-20.4},*pts[1:]])


def test_http_full_design_proposal_and_native_step(fixture_client):
    c,root=fixture_client;pid,asset,base=prepared(c)
    no_confirm=propose(c,base,asset,reference_frame_confirmed=False)
    assert no_confirm.status_code==409
    assert c.get(base).json()['revision']==2
    preview=propose(c,base,asset)
    assert preview.status_code==201,preview.text
    doc=preview.json()
    assert doc['status']=='REVIEW_REQUIRED' and doc['revision']==3
    assert doc['collision_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
    assert doc['reference_bbox_mm']=={'min':[-40,-20,0],'max':[40,20,5]}
    assert doc['reference_surface_coverage']=='UNKNOWN'
    assert len(doc['suggested_mounting_points'])==4
    assert c.get(base+'/design-around/proposals?asset_id='+asset).json()[0]['sha256']==doc['sha256']
    assert c.post(base+'/design-around/build',json={
        'expected_revision':3,'asset_id':asset,'design_proposal_id':doc['design_proposal_id'],
        'mounting_points':doc['suggested_mounting_points'],'user_confirmed':False,
        'acknowledge_incomplete_scan':True}).status_code==409
    assert build(c,base,asset,doc,acknowledge_incomplete_scan=False).status_code==409
    result=build(c,base,asset,doc)
    assert result.status_code==201,result.text
    j=result.json();assert j['status']=='BUILT_UNVERIFIED'
    assert j['clearance_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
    assert j['revision']==4
    assert len(j['artifacts'])==6
    for name,entry in j['artifacts'].items():
        r=c.get(entry['url'])
        assert r.status_code==200 and hashlib.sha256(r.content).hexdigest()==entry['sha256']
    path=root/'project_files'/pid/'designs'/j['design_id']/'guard.step'
    shape=cq.importers.importStep(str(path)).val()
    assert shape.isValid() and len(shape.Solids())==1
    expected=(88.6*48.6-80.6*40.6-4*math.pi)*8
    assert shape.Volume()==pytest.approx(expected,abs=1e-5)
    assert audit_workspace(root)['status']=='PASS'
    assert build(c,base,asset,doc).status_code==409  # stale revision
    assert len(c.get(base+'/cad/candidates').json())==0  # distinct from RE CAD
    assert len(c.get(base+'/design-around/candidates').json())==1
    events=c.get(base+'/events').json()
    assert events[-2]['type']=='DESIGN_AROUND_PROPOSED'
    assert events[-1]['type']=='DESIGN_AROUND_BUILT'


def test_path_collision_blocks_approval_while_preserving_revision(fixture_client):
    c,root=fixture_client;pid,asset,base=prepared(c)
    r=propose(c,base,asset,forbidden_volumes=[
        {'name':'power-cable','min_xyz_mm':[42,-1,14], 'max_xyz_mm':[43,1,16]}])
    assert r.status_code==201,r.text
    doc=r.json()
    assert doc['collision_result']=='POSSIBLE_COLLISION'
    assert doc['assembly_sweep']['collisions'][0]['name']=='power-cable'
    fail=build(c,base,asset,doc)
    assert fail.status_code==409
    assert c.get(base).json()['revision']==3
    assert not list((root/'project_files'/pid).glob('designs/*/guard.step'))


def test_invalid_mounts_and_bad_forbidden_volume_refused(fixture_client):
    c,_,=fixture_client
    pid,asset,base=prepared(c)
    invalid=propose(c,base,asset,forbidden_volumes=[
        {'name':'bad','min_xyz_mm':[0,0,0], 'max_xyz_mm':[0,4,5]}])
    assert invalid.status_code==422
    assert c.get(base).json()['revision']==2
    doc=propose(c,base,asset).json()
    bad=build(c,base,asset,doc,mounting_points=[{'x_mm':0,'y_mm':0},*doc['suggested_mounting_points'][1:]])
    assert bad.status_code==422 and bad.json()['error']['code']=='MOUNTING_HOLE_LIGAMENT_UNSAFE'
    assert c.get(base).json()['revision']==3


def test_proposal_hash_tamper_and_wrong_asset_refused(fixture_client):
    c,root=fixture_client;pid,asset,base=prepared(c)
    doc=propose(c,base,asset).json()
    bad=build(c,base,asset,doc,design_proposal_id='dprop-'+'0'*24)
    assert bad.status_code==404
    path=root/'project_files'/pid/'design_proposals'/(doc['design_proposal_id']+'.json')
    path.write_bytes(path.read_bytes()+b'corrupt')
    assert c.get(base+'/design-around/proposals?asset_id='+asset).status_code==409
    assert build(c,base,asset,doc).status_code==409
    assert audit_workspace(root)['status']=='FAIL'


def test_no_scale_and_stale_revision_must_not_mutate(fixture_client):
    c,root=fixture_client;pid,asset=project_and_import(c);base=f'/api/v1/projects/{pid}'
    req={**BASE,'expected_revision':1,'asset_id':asset}
    assert c.post(base+'/design-around/propose',json=req).status_code==409
    assert c.get(base).json()['revision']==1
    c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':asset,
        'scale_mm_per_source_unit':1.,'reference_id':'real-ref','user_confirmed':True})
    assert c.post(base+'/design-around/propose',json=req).status_code==409
    assert c.get(base).json()['revision']==2


def test_symlink_proposal_and_origin_protection(fixture_client):
    c,root=fixture_client;pid,asset,base=prepared(c)
    doc=propose(c,base,asset).json()
    assert c.get(base+'/design-around/proposals?asset_id='+asset,
                 headers={'Origin':'https://untrusted.invalid'}).status_code==403
    folder=root/'project_files'/pid/'design_proposals'
    moved=root/'outside';folder.rename(moved)
    try:folder.symlink_to(moved,target_is_directory=True)
    except OSError:pytest.skip('Symlinks unavailable')
    assert c.get(base+'/design-around/proposals?asset_id='+asset).status_code==409
    assert build(c,base,asset,doc).status_code==409


def test_concurrent_design_build_single_revision_winner(fixture_client):
    """Two independent native workers may race; only one revision commits."""
    from concurrent.futures import ThreadPoolExecutor
    c,root=fixture_client;pid,asset,base=prepared(c)
    doc=propose(c,base,asset).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(build,c,base,asset,doc) for _ in range(2)]
        result=[job.result(timeout=100) for job in jobs]
    assert sorted(r.status_code for r in result)==[201,409],[r.text for r in result]
    assert c.get(base).json()['revision']==4
    assert len(c.get(base+'/design-around/candidates').json())==1
    assert audit_workspace(root)['status']=='PASS'


def test_collision_only_during_path_not_at_endpoints():
    from scan2cad_recovery.design_around import _distance
    # Test proves the forbidden object is in *neither* static placement, but
    # does intersect the exact vertical swept volume between them.
    forbidden=([42,-1,14],[43,1,16])
    final=([40.3,-24.3,0],[44.3,24.3,8])
    initial=([40.3,-24.3,25],[44.3,24.3,33])
    assert _distance(final,forbidden)>0.3
    assert _distance(initial,forbidden)>0.3
    swept=([40.3,-24.3,0],[44.3,24.3,33])
    assert _distance(swept,forbidden)==0.


def test_mesh_design_reference_envelope_uses_exact_vertices_not_random_samples(tmp_path):
    import trimesh
    from scan2cad_recovery.api import create_app
    from fastapi.testclient import TestClient
    cube=trimesh.creation.box(extents=(80,40,5))
    raw=cube.export(file_type='stl')
    root=tmp_path/'mesh-workspace'
    app=create_app(root,token='M'*48)
    with TestClient(app, base_url="http://127.0.0.1", headers={'Authorization': 'Bearer ' + 'M' * 48}) as c:
        created=c.post('/api/v1/projects',json={'name':'Mesh exact extents'}).json()
        base=f'/api/v1/projects/{created["id"]}'
        upload=c.post(base+'/upload?expected_revision=0&filename=cube.stl',content=raw)
        assert upload.status_code==201,upload.text
        aid=upload.json()['asset_id']
        cal=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
               'scale_mm_per_source_unit':1.,'reference_id':'known-unit-scale','user_confirmed':True})
        assert cal.status_code==200,cal.text
        result=c.post(base+'/design-around/propose',json={**BASE,'asset_id':aid,
                         'expected_revision':2})
        assert result.status_code==201,result.text
        proposal=result.json()
        assert proposal['reference_bbox_mm']['min']==pytest.approx([-40,-20,-2.5])
        assert proposal['reference_bbox_mm']['max']==pytest.approx([40,20,2.5])
        assert proposal['source_sampling']['reference_aabb_source']=='EXACT_ALL_MESH_VERTICES'
        assert proposal['collision_result']=='UNKNOWN_DUE_TO_INCOMPLETE_SCAN'


def test_adapter_plan_da002():
    from scan2cad_recovery.design_around import adapter_plan
    pts = np.asarray([[x, y, z] for x in (-40, 40) for y in (-20, 20) for z in (0, 5)] * 20, dtype=float)
    plan = adapter_plan(pts, standoff_height_mm=10.0, plate_thickness_mm=5.0, hole_diameter_mm=3.0, margin_mm=5.0)
    assert plan['template'] == 'MOUNTING_ADAPTER_PLATE_V1'
    assert plan['collision_result'] == 'UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
    assert plan['status'] == 'REVIEW_REQUIRED'
    assert len(plan['suggested_mounting_points']) == 4
    assert len(plan['contact_regions']) == 1
    assert plan['geometry']['standoff_height_mm'] == 10.0

    # Collision test
    colliding = adapter_plan(
        pts,
        standoff_height_mm=10.0,
        plate_thickness_mm=5.0,
        forbidden_volumes=[{'name': 'bracket_obstruction', 'min_xyz_mm': [0, 0, 14], 'max_xyz_mm': [10, 10, 16]}]
    )
    assert colliding['collision_result'] == 'POSSIBLE_COLLISION'


def test_da002_api_propose_and_build(fixture_client):
    c, root = fixture_client
    pid, asset, base = prepared(c)
    res = c.post(base + '/design-around/propose', json={
        'expected_revision': 2,
        'asset_id': asset,
        'reference_frame_confirmed': True,
        'template': 'MOUNTING_ADAPTER_PLATE_V1',
        'standoff_height_mm': 12.0,
        'plate_thickness_mm': 6.0,
        'hole_diameter_mm': 3.0,
        'margin_mm': 6.0,
        'forbidden_volumes': [],
    })
    assert res.status_code == 201, res.text
    prop = res.json()
    assert prop['template'] == 'MOUNTING_ADAPTER_PLATE_V1'
    assert prop['collision_result'] == 'UNKNOWN_DUE_TO_INCOMPLETE_SCAN'
    assert len(prop['suggested_mounting_points']) == 4

    b_res = c.post(base + '/design-around/build', json={
        'expected_revision': 3,
        'asset_id': asset,
        'design_proposal_id': prop['design_proposal_id'],
        'mounting_points': prop['suggested_mounting_points'],
        'user_confirmed': True,
        'acknowledge_incomplete_scan': True,
    })
    assert b_res.status_code == 201, b_res.text
    built = b_res.json()
    assert built['status'] == 'BUILT_UNVERIFIED'
    assert built['validation']['brep_valid'] is True
    assert built['validation']['solid_count'] == 1
    assert 'guard.step' in built['artifacts']
    assert 'guard.stl' in built['artifacts']


def test_design_around_3d_assembly_vector_45_degree():
    p = np.asarray([[x, y, z] for x in (-40, 40) for y in (-20, 20) for z in (0, 5)] * 20, dtype=float)
    # Oblique 45 degree assembly vector [1, 0, -1]
    res = design_plan(
        p,
        clearance_mm=0.3,
        wall_mm=4.0,
        height_mm=8.0,
        hole_diameter_mm=2.0,
        assembly_travel_mm=25.0,
        forbidden_volumes=[],
        assembly_vector=(1.0, 0.0, -1.0),
    )
    assert "APPROACH_3D_VECTOR" in res["assembly_direction"]
    assert res["collision_result"] == "UNKNOWN_DUE_TO_INCOMPLETE_SCAN"
    assert res["assembly_sweep"]["segments_checked"] == "3D_CONTINUOUS_OBB_ASSEMBLY_SWEEP"

    # Obstacle placed laterally at x in [32, 38], z in [15, 20] along the 45 degree approach path
    obstacle = [{"name": "oblique_bracket", "min_xyz_mm": [32, -5, 15], "max_xyz_mm": [38, 5, 20]}]
    colliding = design_plan(
        p,
        clearance_mm=0.3,
        wall_mm=4.0,
        height_mm=8.0,
        hole_diameter_mm=2.0,
        assembly_travel_mm=25.0,
        forbidden_volumes=obstacle,
        assembly_vector=(1.0, 0.0, -1.0),
    )
    assert colliding["collision_result"] == "POSSIBLE_COLLISION"
    assert colliding["assembly_sweep"]["collisions"][0]["name"] == "oblique_bracket"


def test_design_around_contact_regions():
    p = np.asarray([[x, y, z] for x in (-40, 40) for y in (-20, 20) for z in (0, 5)] * 20, dtype=float)
    contact = [
        {
            "name": "mounting_flange",
            "surface_type": "FLAT_MOUNT",
            "min_xyz_mm": [-45.0, -25.0, 0.0],
            "max_xyz_mm": [45.0, 25.0, 8.0],
        }
    ]
    plan = design_plan(
        p,
        clearance_mm=0.3,
        wall_mm=4.0,
        height_mm=8.0,
        hole_diameter_mm=2.0,
        assembly_travel_mm=25.0,
        forbidden_volumes=[],
        contact_regions=contact,
    )
    assert len(plan["contact_regions"]) == 1
    assert plan["contact_regions"][0]["name"] == "mounting_flange"
    assert plan["contact_regions"][0]["status"] == "CONTACT_REGION_VERIFIED"
    assert "NO_CONTACT_REGIONS_SPECIFIED" not in plan["warnings"]




