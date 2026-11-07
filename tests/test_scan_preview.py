"""Read-only, isolated viewer points; no metrology claims."""
from __future__ import annotations
import hashlib
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery.preview_worker import preview
from conftest import PLY,project_and_import


def test_preview_worker_preserves_raw_xyz_and_truthful_bounds():
    doc=preview(PLY,'ply',1.,1000)
    assert doc['status']=='PREVIEW_ONLY'
    assert doc['display_point_count']==1000
    assert doc['bounds']['min']==[-40.,-20.,0.]
    assert doc['bounds']['max']==[40.,20.,5.]
    assert doc['bounds']['extents']==[80.,40.,5.]
    assert 'NOT_METROLOGY' in doc['warnings']
    twice=preview(PLY,'ply',2.,1000)
    assert twice['bounds']['extents']==[160.,80.,10.]
    assert twice['display_points'][0]==pytest.approx(np.asarray(doc['display_points'][0])*2)


def test_preview_api_preserves_calibration_status_and_source_hash(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}'
    raw_sha=hashlib.sha256(PLY.read_bytes()).hexdigest()
    pre=c.get(base+f'/assets/{aid}/preview?max_points=200')
    assert pre.status_code==200,pre.text
    assert pre.json()['units']=='source_units' and pre.json()['frame_id']=='SCAN_RAW'
    assert pre.json()['scale_mm_per_source_unit'] is None
    assert pre.json()['display_point_count']==200
    assert pre.json()['source_sha256']==raw_sha
    cal=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':2.,'reference_id':'physical','user_confirmed':True})
    assert cal.status_code==200,cal.text
    post=c.get(base+f'/assets/{aid}/preview?max_points=300')
    assert post.status_code==200
    assert post.json()['units']=='mm' and post.json()['frame_id']=='SCAN_CALIBRATED'
    assert post.json()['bounds']['extents']==[160,80,10]
    assert post.json()['source_sha256']==raw_sha
    assert c.get(base).json()['revision']==2
    assert hashlib.sha256(next((root/'project_files'/pid/'raw').glob('*.ply')).read_bytes()).hexdigest()==raw_sha


def test_preview_rejects_missing_auth_host_tamper_and_out_of_budget(fixture_client):
    c,root=fixture_client;pid,aid=project_and_import(c)
    address=f'/api/v1/projects/{pid}/assets/{aid}/preview'
    assert c.get(address,headers={'Authorization':'Bearer wrong'}).status_code==401
    assert c.get(address,headers={'Origin':'https://evil.example'}).status_code==403
    assert c.get(address+'?max_points=5001').status_code==422
    assert c.get(address+'?max_points=99').status_code==422
    assert c.get(f'/api/v1/projects/{pid}/assets/asset-'+'0'*24+'/preview').status_code==404
    raw=next((root/'project_files'/pid/'raw').glob('*.ply'));raw.write_bytes(raw.read_bytes()+b'bad')
    assert c.get(address).status_code==409


def test_stl_preview_reports_exact_mesh_vertex_extrema(tmp_path):
    import trimesh
    mesh=trimesh.creation.box(extents=(80,40,5))
    path=tmp_path/'part.stl';mesh.export(path)
    doc=preview(path,'stl',1.,300)
    assert doc['bounds']['min']==pytest.approx([-40,-20,-2.5])
    assert doc['bounds']['max']==pytest.approx([40,20,2.5])
    assert doc['bounds']['source']=='EXACT_MESH_VERTEX_ENVELOPE'
    assert doc['display_point_count']==300


def test_viewer_dom_and_script_are_local_not_cdn(fixture_client):
    c,root=fixture_client
    html=c.get('/studio/').text
    js=c.get('/studio/viewer.js')
    assert js.status_code==200
    assert 'webgl2' in js.text and 'scan2cadViewer' in js.text
    assert 'id="scan-viewport"' in html
    assert '<script src="/studio/viewer.js"></script>' in html
    assert 'cdn.' not in html
