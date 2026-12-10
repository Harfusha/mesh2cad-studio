"""Read-only, isolated viewer points; no metrology claims."""
from __future__ import annotations
import hashlib
from pathlib import Path
import subprocess
from unittest.mock import patch
import numpy as np
import pytest
from scan2cad_recovery.preview_worker import preview
from conftest import PLY,project_and_import
pytestmark = pytest.mark.integration


def test_small_point_preview_matches_sampler_without_import(monkeypatch, tmp_path):
    import builtins
    import scan2cad_recovery.preview_worker as worker

    points = np.array([[-0.0, 0.000005, -0.000015], [1.234565, 2.0, -3.0]])
    monkeypatch.setattr(worker, "load_scan", lambda *_args: points)
    expected = worker.preview(tmp_path / "input.ply", "ply", 1.0, 100)
    real_import = builtins.__import__

    def checked_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "viewer_preview" and level == 1:
            pytest.fail("identity preview imported the sampling module")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", checked_import)
    actual = worker.preview(tmp_path / "input.ply", "ply", 1.0, 100)
    assert actual == expected
    assert actual["sampling_method"] == "IDENTITY_WITHIN_BUDGET"
    assert np.signbit(actual["display_points"][0][0])


def test_small_point_preview_rejects_nonfinite(monkeypatch, tmp_path):
    import scan2cad_recovery.preview_worker as worker

    monkeypatch.setattr(worker, "load_scan", lambda *_args: np.array([[1.0, float("nan"), 2.0]]))
    with pytest.raises(ValueError, match="POINTS_CONTAIN_NONFINITE_VALUES"):
        worker.preview(tmp_path / "input.ply", "ply", 1.0, 100)


def test_identity_preview_rounding_matches_sampler_for_boundary_values(monkeypatch, tmp_path):
    import scan2cad_recovery.preview_worker as worker
    from scan2cad_recovery.viewer_preview import sample_point_cloud_feature_aware

    values = np.array([-1e9, -1.234565, -0.000015, -0.000005, -0.0, 0.0,
                       0.000005, 0.000015, 1.234565, 1e9])
    values = np.concatenate((values, np.nextafter(values, -np.inf), np.nextafter(values, np.inf)))
    points = np.column_stack((values, values[::-1], np.zeros(len(values))))
    monkeypatch.setattr(worker, "load_scan", lambda *_args: points)
    original = sample_point_cloud_feature_aware(points, max_points=100)
    expected = np.asarray(original["display_points"], dtype=np.float64).round(5)
    result = worker.preview(tmp_path / "input.ply", "ply", 1.0, 100)
    actual = np.asarray(result["display_points"])
    np.testing.assert_array_equal(actual, expected)
    np.testing.assert_array_equal(np.signbit(actual), np.signbit(expected))


@pytest.mark.parametrize("count,roi", [(100, None), (101, None), (100, {})])
def test_point_preview_sampling_dispatch(monkeypatch, tmp_path, count, roi):
    import scan2cad_recovery.preview_worker as worker
    import scan2cad_recovery.viewer_preview as sampler

    points = np.column_stack((np.arange(count, dtype=float), np.zeros(count), np.zeros(count)))
    monkeypatch.setattr(worker, "load_scan", lambda *_args: points)
    original = sampler.sample_point_cloud_feature_aware
    calls = []

    def observed(*args, **kwargs):
        calls.append(len(args[0]))
        return original(*args, **kwargs)

    monkeypatch.setattr(sampler, "sample_point_cloud_feature_aware", observed)
    result = worker.preview(tmp_path / "input.ply", "ply", 1.0, 100, roi=roi)
    assert calls == ([] if count == 100 and roi is None else [count])
    assert result["display_point_count"] == 100


def test_point_preview_above_maximum_budget_uses_sampler(monkeypatch, tmp_path):
    import scan2cad_recovery.preview_worker as worker
    import scan2cad_recovery.viewer_preview as sampler

    points = np.zeros((500_001, 3), dtype=np.float64)
    monkeypatch.setattr(worker, "load_scan", lambda *_args: points)
    calls = []

    def observed(input_points, *, max_points, roi_box):
        calls.append((len(input_points), max_points, roi_box))
        return {"display_points": input_points[:2].tolist(), "sampling_method": "TEST_SAMPLER"}

    monkeypatch.setattr(sampler, "sample_point_cloud_feature_aware", observed)
    result = worker.preview(tmp_path / "input.ply", "ply", 1.0, 500_000)
    assert calls == [(500_001, 500_000, None)]
    assert result["sampling_method"] == "TEST_SAMPLER"
    assert result["total_sampled_surface_points"] == 500_001


def test_small_point_cloud_preview_via_http(fixture_client):
    client, _ = fixture_client
    points = np.column_stack((np.arange(150, dtype="<f4"), np.zeros(150), np.ones(150))).astype("<f4")
    raw = (
        b"ply\nformat binary_little_endian 1.0\nelement vertex 150\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
        + points.tobytes()
    )
    project = client.post("/api/v1/projects", json={"name": "Small scan"})
    assert project.status_code == 201, project.text
    base = f"/api/v1/projects/{project.json()['id']}"
    upload = client.post(
        base + "/upload?expected_revision=0&filename=small.ply",
        content=raw, headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset = upload.json()["asset_id"]
    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
        response = client.get(base + f"/assets/{asset}/preview?max_points=200")
    assert response.status_code == 200, response.text
    assert worker.call_args.kwargs.get("stdin") == subprocess.DEVNULL
    doc = response.json()
    assert doc["sampling_method"] == "IDENTITY_WITHIN_BUDGET"
    assert doc["display_points"] == points.tolist()
    assert doc["source_sha256"] == hashlib.sha256(raw).hexdigest()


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
    assert c.get(address+'?max_points=500001').status_code==422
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


def test_stl_preview_marks_open_edges_in_its_coordinate_space(tmp_path):
    import trimesh
    mesh=trimesh.creation.box(extents=(80,40,5))
    mesh.update_faces(np.arange(len(mesh.faces)-1))
    path=tmp_path/'open.stl';mesh.export(path)
    raw=preview(path,'stl',1.,300)
    scaled=preview(path,'stl',2.,300)
    assert raw['open_boundary']['edge_count']==3
    assert len(raw['open_boundary']['display_points'])==3
    assert np.asarray(scaled['open_boundary']['display_points']) == pytest.approx(
        np.asarray(raw['open_boundary']['display_points'])*2)


def test_stl_preview_accepts_mesh_larger_than_legacy_vertex_limit(tmp_path,monkeypatch):
    import trimesh
    from scan2cad_recovery import preview_worker

    class LargeMesh:
        vertices=np.zeros((500_001,3),dtype=np.float64)
    monkeypatch.setattr(preview_worker,'load_scan',lambda *_: np.array([[0.,0.,0.],[1.,1.,1.]]))
    calls=[]
    def load_mesh(*args,**kwargs):
        calls.append(kwargs)
        return LargeMesh()
    monkeypatch.setattr(trimesh,'load',load_mesh)
    path=tmp_path/'large.stl';path.write_bytes(b'unit-test-mesh')
    doc=preview(path,'stl',1.,300)
    assert doc['status']=='PREVIEW_ONLY'
    assert calls[0]['process'] is True
    assert doc['bounds']['source']=='EXACT_MESH_VERTEX_ENVELOPE'
    assert doc['display_point_count']==2


def test_viewer_dom_and_script_are_local_not_cdn(fixture_client):
    c,root=fixture_client
    html=c.get('/studio/').text
    js=c.get('/studio/dist/viewer.js')
    assert js.status_code==200
    assert 'webgl2' in js.text and 'scan2cadViewer' in js.text
    assert 'id="scan-viewport"' in html
    assert '<script src="/studio/dist/viewer.js"></script>' in html
    assert 'cdn.' not in html


def test_vr_mesh_opt_in_emits_real_existing_triangles_without_filling_faces(tmp_path):
    import trimesh
    mesh = trimesh.creation.box(extents=(80, 40, 5))
    # Remove one face to prove the VR preview does not synthesize a closed body.
    mesh.update_faces(np.arange(len(mesh.faces) - 1))
    source = tmp_path / "open-object.stl"
    mesh.export(source)
    desktop = preview(source, "stl", 1., 400)
    assert desktop["status"] == "PREVIEW_ONLY"
    assert "display_faces" not in desktop
    assert "display_vertices" not in desktop

    vr = preview(source, "stl", 1., 400, max_mesh_faces=2400)
    assert vr["status"] == "PREVIEW_ONLY"
    assert vr["display_mesh_lod"] == "REAL_SOURCE_TRIANGLES_SAMPLED_NOT_COMPLETE"
    assert vr["display_triangle_count"] == len(mesh.faces)
    assert len(vr["display_faces"]) == len(mesh.faces)
    assert len(vr["display_vertices"]) == 3 * len(mesh.faces)
    assert vr["open_boundary"]["edge_count"] == 3
    assert len(vr["display_points"]) == 400
    assert vr["bounds"] == desktop["bounds"]


def test_vr_mesh_opt_in_keeps_point_only_ply_as_points(monkeypatch):
    import builtins

    desktop = preview(PLY, "ply", 1., 200)
    original_import = builtins.__import__

    def check_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "trimesh":
            pytest.fail("the points-only PLY was loaded again as a mesh")
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", check_import)
    vr = preview(PLY, "ply", 1., 200, max_mesh_faces=2400)
    assert vr["status"] == "PREVIEW_ONLY"
    assert "display_faces" not in vr
    assert "display_vertices" not in vr
    assert vr == desktop
    assert vr["open_boundary"] is None


@pytest.mark.parametrize("limit", [-1, 500001, True])
def test_vr_mesh_face_budget_is_rejected_before_loading(limit):
    with pytest.raises(ValueError, match="INVALID_VR_MESH_BUDGET"):
        preview(PLY, "ply", 1., 100, max_mesh_faces=limit)


def test_vr_triangle_ply_preserves_existing_mesh_faces(tmp_path):
    import trimesh
    mesh = trimesh.creation.box(extents=(40, 20, 6))
    source = tmp_path / "mesh.ply"
    mesh.export(source)
    result = preview(source, "ply", 1., 200, max_mesh_faces=50)
    assert result["status"] == "PREVIEW_ONLY"
    assert result["display_triangle_count"] == len(mesh.faces)
    assert len(result["display_faces"]) == len(mesh.faces)
    assert len(result["display_vertices"]) == len(mesh.faces) * 3
    assert result["display_mesh_lod"] == "REAL_SOURCE_TRIANGLES_SAMPLED_NOT_COMPLETE"
    assert result["open_boundary"]["edge_count"] == 0
