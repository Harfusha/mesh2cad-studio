import io
import json
import numpy as np
import pytest
import trimesh

from scan2cad_recovery.general_reconstruction import prepare_open_surface_draft, GeneralReconstructionError
from scan2cad_recovery import general_reconstruction, scan_cleaning
from scan2cad_recovery import api
pytestmark = pytest.mark.browser


def test_dense_open_mesh_budget_allows_one_bounded_detail_refinement():
    assert general_reconstruction._maximum_open_surface_face_budget(
        1_677_518, 320_000
    ) == 640_000
    assert general_reconstruction._maximum_open_surface_face_budget(
        500_000, 320_000
    ) == 640_000


def open_mesh():
    mesh=trimesh.creation.icosphere(subdivisions=1,radius=5.)
    mesh.update_faces(np.arange(len(mesh.faces)-1))
    return mesh


def test_over_budget_best_effort_uses_separate_fit_budget_and_stays_review_only(tmp_path, monkeypatch):
    mesh=open_mesh();source=mesh.export(file_type='stl')
    deviation={'kind':'SAMPLED_ESTIMATE','max_mm':.46,'allowed_deviation_mm':.08,
               'sampling_spacing_mm':.16,'within_limit':False,'certified':False}

    def over_budget(vertices,faces,*,max_faces,**kwargs):
        error=ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
        error.best_effort={'vertices':vertices,'faces':faces,'deviation':deviation}
        raise error

    captured={}
    def fake_write(vertices,faces,output_dir,**kwargs):
        captured['face_count']=len(faces)
        captured['face_budget']=kwargs['simplification_face_budget']
        output_dir.mkdir(parents=True,exist_ok=True)
        (output_dir/'validation.json').write_text(json.dumps(
            {'status':'OPEN_SURFACE','certified':False,'volume_mm3':None}))
        stl_path=output_dir/'model.stl'
        trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(general_reconstruction,'_initial_open_surface_face_budget',lambda _count:4)
    monkeypatch.setattr(general_reconstruction,'_maximum_open_surface_face_budget',lambda *_args:128)
    monkeypatch.setattr(general_reconstruction,'_TESSELLATED_STEP_FACE_THRESHOLD',1)
    monkeypatch.setattr(scan_cleaning,'prepare_reviewed_mesh',over_budget)
    monkeypatch.setattr(general_reconstruction,'_write_tessellated_open_surface_draft',fake_write)
    result=prepare_open_surface_draft(source,'stl',1.,tmp_path/'candidate')

    assert captured['face_count']==len(mesh.faces)
    assert captured['face_budget']['strategy']=='SOURCE_PRESERVED_AFTER_QUALITY_FAILURE'
    assert result['simplification_quality_review']=={
        'status':'REVIEW_REQUIRED','reason':'SIMPLIFICATION_DEVIATION_TOO_HIGH'}
    assert result['simplification_deviation'] is None
    assert result['validation']['simplification_fallback']['rejected_simplification_deviation']['max_mm']==pytest.approx(.46)


def test_dense_source_keeps_full_geometry_without_running_cpu_reducer(tmp_path, monkeypatch):
    mesh = open_mesh()
    source = tmp_path / 'over-cap-open-scan.stl'
    mesh.export(source)
    captured = {}
    reducer_calls = []

    def unexpected_reduction(*args, **kwargs):
        reducer_calls.append(True)
        raise AssertionError('dense source should bypass CPU mesh reduction')

    def write_tessellated(vertices, faces, output_dir, **kwargs):
        captured['face_count'] = len(faces)
        captured['face_budget'] = kwargs['simplification_face_budget']
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / 'validation.json').write_text(json.dumps({
            'status': 'OPEN_SURFACE', 'candidate_kind': 'OPEN_SURFACE',
            'certified': False, 'volume_mm3': None,
        }))
        stl_path=output_dir/'model.stl'
        trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(general_reconstruction, '_OPEN_SURFACE_CANDIDATE_FACE_LIMIT', 8)
    monkeypatch.setattr(general_reconstruction, '_initial_open_surface_face_budget', lambda _count: 4)
    monkeypatch.setattr(general_reconstruction, '_maximum_open_surface_face_budget', lambda *_args: 16)
    monkeypatch.setattr(general_reconstruction, '_TESSELLATED_STEP_FACE_THRESHOLD', 1)
    monkeypatch.setattr(general_reconstruction, '_planar_patch_fit_tolerance', lambda *_args: 0.0)
    monkeypatch.setattr(general_reconstruction, 'prepare_with_adaptive_face_budget', unexpected_reduction)
    monkeypatch.setattr(general_reconstruction, '_write_tessellated_open_surface_draft', write_tessellated)

    result = prepare_open_surface_draft(
        source.read_bytes(), 'stl', 1.0, tmp_path / 'over-cap-candidate'
    )

    assert reducer_calls == []
    assert captured['face_count'] == len(mesh.faces)
    assert captured['face_budget']['strategy'] == 'SOURCE_PRESERVED_DENSE_INPUT'
    assert captured['face_budget']['reduction_ceiling'] == 16
    assert result['simplification_quality_review']['status'] == 'REVIEW_REQUIRED'
    assert result['simplification_deviation'] is None
    assert result['validation']['source_geometry_preserved'] is True
    assert result['validation']['simplification_fallback']['reason'] == 'SOURCE_EXCEEDS_REDUCTION_BUDGET'


def test_rejected_best_effort_mesh_keeps_source_geometry(tmp_path, monkeypatch):
    mesh = open_mesh()
    source = tmp_path / 'rejected-best-effort.stl'
    mesh.export(source)
    candidate_faces = np.asarray(mesh.faces[:12], dtype=np.int64)
    deviation = {
        'kind': 'SAMPLED_ESTIMATE', 'max_mm': 0.5,
        'allowed_deviation_mm': 0.1, 'sampling_spacing_mm': 0.2,
        'within_limit': False, 'certified': False,
    }
    budgets = []
    captured = {}

    def over_budget(vertices, faces, *, max_faces, **kwargs):
        budgets.append(max_faces)
        error = ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
        error.best_effort = {
            'vertices': vertices,
            'faces': candidate_faces,
            'deviation': deviation,
            'face_budget': {'used': len(candidate_faces)},
        }
        raise error

    def write_tessellated(vertices, faces, output_dir, **kwargs):
        captured['face_count'] = len(faces)
        captured['face_budget'] = kwargs['simplification_face_budget']
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / 'validation.json').write_text(json.dumps({
            'status': 'OPEN_SURFACE', 'candidate_kind': 'OPEN_SURFACE',
            'certified': False, 'volume_mm3': None,
        }))
        stl_path=output_dir/'model.stl'
        trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(general_reconstruction, '_initial_open_surface_face_budget', lambda _count: 4)
    monkeypatch.setattr(general_reconstruction, '_maximum_open_surface_face_budget', lambda *_args: 128)
    monkeypatch.setattr(general_reconstruction, '_TESSELLATED_STEP_FACE_THRESHOLD', 1)
    monkeypatch.setattr(general_reconstruction, '_planar_patch_fit_tolerance', lambda *_args: 0.0)
    monkeypatch.setattr(scan_cleaning, 'prepare_reviewed_mesh', over_budget)
    monkeypatch.setattr(general_reconstruction, '_write_tessellated_open_surface_draft', write_tessellated)

    result = prepare_open_surface_draft(
        source.read_bytes(), 'stl', 1.0, tmp_path / 'rejected-candidate'
    )

    assert budgets[0] == 4 and budgets[-1] == 128
    assert captured['face_count'] == len(mesh.faces)
    assert captured['face_budget']['strategy'] == 'SOURCE_PRESERVED_AFTER_QUALITY_FAILURE'
    assert result['simplification_deviation'] is None
    assert result['validation']['simplification_fallback']['rejected_candidate_face_count'] == 12
    assert result['validation']['simplification_fallback']['reason'] == 'SIMPLIFICATION_DEVIATION_TOO_HIGH'


def test_draft_preserves_open_mesh_and_labels_unknowns(tmp_path):
    import cadquery as cq
    mesh=open_mesh();source=mesh.export(file_type='stl')
    out=tmp_path/'candidate'
    result=prepare_open_surface_draft(source,'stl',1.,out)
    shape=cq.importers.importStep(str(out/'model.step')).val()
    assert shape.isValid() and len(shape.Solids())==0 and len(shape.Faces())==len(mesh.faces)
    assert result['status']=='OPEN_SURFACE' and result['unknown_regions']
    validation=json.loads((out/'validation.json').read_text())
    assert validation['status']=='OPEN_SURFACE' and validation['certified'] is False
    assert validation['volume_mm3'] is None
    assert result['observed_open_boundaries']
    assert validation['observed_open_boundaries'] == result['observed_open_boundaries']
    assert validation['topology_backend'] == 'INDEXED_EDGE_SHELL'
    assert validation['sewing_performed'] is False
    assert validation['valid_faces_represented'] == len(mesh.faces)
    assert validation['step_geometry_match']['matches'] is True
    assert validation['step_geometry_match']['unmatched_face_count'] == 0
    assert source==mesh.export(file_type='stl')


def test_open_surface_draft_reports_stage_timings_for_bottleneck_analysis(tmp_path):
    result=prepare_open_surface_draft(
        open_mesh().export(file_type='stl'),'stl',1.,tmp_path/'timed-candidate'
    )

    timings=result['stage_timings_seconds']
    assert set(timings)=={
        'input_load','vertex_deduplication','source_topology',
        'quality_limited_reduction','candidate_topology_and_boundaries',
        'stl_roundtrip','cad_surface_candidate','validation_report','total',
    }
    assert all(np.isfinite(value) and value>=0 for value in timings.values())
    assert result['validation']['stage_timings_seconds']==timings
    assert timings['total']>=timings['cad_surface_candidate']


def test_over_tolerance_reduction_keeps_source_mesh_in_candidate(tmp_path, monkeypatch):
    mesh=open_mesh()
    raw=mesh.export(file_type='stl')
    out=tmp_path/'quality-limit-fallback'
    expected={}
    captured={}

    def reject_reduction(vertices,faces,*,max_faces,**kwargs):
        expected['vertices']=vertices.copy()
        expected['faces']=faces.copy()
        deviation={
            'kind':'SAMPLED_ESTIMATE',
            'max_mm':.461,
            'allowed_deviation_mm':.08,
            'within_limit':False,
            'certified':False,
        }
        error=ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
        error.best_effort={
            'vertices':vertices[:3].copy(),
            'faces':np.array([[0,1,2]],dtype=np.int64),
            'deviation':deviation,
        }
        raise error

    def capture_tessellated(vertices,faces,output_dir,**kwargs):
        captured['vertices']=np.asarray(vertices).copy()
        captured['faces']=np.asarray(faces).copy()
        output_dir.mkdir(parents=True,exist_ok=True)
        (output_dir/'validation.json').write_text(json.dumps(
            {'status':'OPEN_SURFACE','certified':False,'volume_mm3':None}))
        stl_path=output_dir/'model.stl'
        trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(general_reconstruction,'_OPEN_SURFACE_CANDIDATE_FACE_LIMIT',4)
    monkeypatch.setattr(general_reconstruction,'_initial_open_surface_face_budget',lambda _count:4)
    monkeypatch.setattr(general_reconstruction,'_maximum_open_surface_face_budget',lambda *_args:128)
    monkeypatch.setattr(general_reconstruction,'_TESSELLATED_STEP_FACE_THRESHOLD',1)
    monkeypatch.setattr(scan_cleaning,'prepare_reviewed_mesh',reject_reduction)
    monkeypatch.setattr(general_reconstruction,'_write_tessellated_open_surface_draft',capture_tessellated)

    result=prepare_open_surface_draft(raw,'stl',1.,out)

    assert expected, result
    assert np.array_equal(captured['vertices'],expected['vertices'])
    assert np.array_equal(captured['faces'],expected['faces'])
    validation=json.loads((out/'validation.json').read_text())
    assert validation['source_geometry_preserved'] is True
    assert validation['simplification_quality_review']=={
        'status':'REVIEW_REQUIRED','reason':'SIMPLIFICATION_DEVIATION_TOO_HIGH'}
    assert result['simplification_deviation'] is None
    assert validation['simplification_fallback']['rejected_simplification_deviation']['max_mm']==pytest.approx(.461)
    assert validation['simplification_fallback']['reason']=='SIMPLIFICATION_DEVIATION_TOO_HIGH'


def test_api_keeps_open_surface_stage_timings_in_response_and_lineage(
    fixture_client, monkeypatch
):
    client, _ = fixture_client
    project = client.post('/api/v1/projects', json={'name': 'Open scan timing'}).json()
    base = f"/api/v1/projects/{project['id']}"
    source = open_mesh().export(file_type='stl')
    uploaded = client.post(
        f"{base}/upload?expected_revision=0&filename=open-scan.stl",
        content=source,
        headers={'Content-Type': 'application/octet-stream'},
    )
    assert uploaded.status_code == 201, uploaded.text
    asset_id = uploaded.json()['asset_id']
    calibrated = client.post(base + '/calibrate', json={
        'expected_revision': 1,
        'asset_id': asset_id,
        'scale_mm_per_source_unit': 1.,
        'reference_id': 'confirmed-scan-scale',
        'user_confirmed': True,
    })
    assert calibrated.status_code == 200, calibrated.text

    monkeypatch.setattr(api, 'SMART_RECONSTRUCTION_AVAILABLE', True)

    def missing_torch():
        raise ModuleNotFoundError(name='torch')

    monkeypatch.setattr(api, '_new_smart_gpu_engine', missing_torch)
    built = client.post(base + '/smart-gpu/reconstruct', json={
        'expected_revision': 2,
        'asset_id': asset_id,
        'user_confirmed': True,
    })
    assert built.status_code == 201, built.text
    result = built.json()
    timings = result['stage_timings_seconds']
    assert timings and timings['input_load'] >= 0 and timings['total'] >= timings['input_load']
    lineage = client.get(result['artifacts']['lineage.json']['url'])
    assert lineage.status_code == 200, lineage.text
    assert json.loads(lineage.content)['stage_timings_seconds'] == timings


@pytest.mark.parametrize(('input_faces','expected'),[
    (79,20_000),(100_000,60_000),(200_000,100_000),(1_600_000,320_000),
])
def test_dense_mesh_starts_at_a_budget_scaled_to_input_complexity(input_faces,expected):
    assert general_reconstruction._initial_open_surface_face_budget(input_faces)==expected


def test_over_budget_surface_preserves_source_without_running_lossy_reduction(tmp_path, monkeypatch):
    mesh=open_mesh();source=mesh.export(file_type='stl')
    seen={}
    monkeypatch.setattr(general_reconstruction,'_OPEN_SURFACE_CANDIDATE_FACE_LIMIT',20)
    monkeypatch.setattr(general_reconstruction,'_TESSELLATED_STEP_FACE_THRESHOLD',20)
    monkeypatch.setattr(general_reconstruction,'_initial_open_surface_face_budget',lambda _count:20)

    def reduction_must_not_run(*_args,**_kwargs):
        raise AssertionError('source-preserving open-surface draft must skip lossy reduction')

    def write_source(vertices,faces,output_dir,**kwargs):
        seen['vertices']=vertices.copy();seen['faces']=faces.copy()
        output_dir.mkdir(parents=True,exist_ok=True)
        (output_dir/'validation.json').write_text(json.dumps({
            'status':'OPEN_SURFACE',
            'tessellated_step':{'matches':True},'step_geometry_match':{'matches':True},
            'solid_count':0,'volume_mm3':None,
        }))
        stl_path=output_dir/'model.stl'
        trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'surface_representation':'TESSELLATED_AP242',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(general_reconstruction,'prepare_with_adaptive_face_budget',reduction_must_not_run)
    monkeypatch.setattr(general_reconstruction,'_write_tessellated_open_surface_draft',write_source)

    result=prepare_open_surface_draft(source,'stl',1.,tmp_path/'candidate')

    source_triangles=np.sort(mesh.triangles,axis=1)
    candidate_triangles=np.sort(seen['vertices'][seen['faces']],axis=1)
    assert np.allclose(candidate_triangles,source_triangles,rtol=0,atol=1e-6)
    assert result['simplification_deviation'] is None
    assert result['simplification_face_budget']['reduction_applied'] is False
    assert result['simplification_face_budget']['strategy']=='SOURCE_PRESERVED_DENSE_INPUT'
    assert result['simplification_face_budget']['maximum']==len(mesh.faces)
    assert result['simplification_face_budget']['reduction_ceiling']==40
    assert result['validation']['source_geometry_preserved'] is True
    assert result['surface_representation']=='TESSELLATED_AP242'


def test_dense_open_surface_uses_quality_gated_candidate_and_keeps_source(tmp_path, monkeypatch):
    monkeypatch.setattr(general_reconstruction, '_TESSELLATED_STEP_FACE_THRESHOLD', 1)
    mesh=open_mesh();source=mesh.export(file_type='stl')
    calls=[]
    def adaptive(prepare,vertices,faces,**kwargs):
        calls.append((prepare,kwargs))
        used=np.unique(faces[0])
        return {
            'vertices':vertices[used].copy(),
            'faces':np.asarray([[0,1,2]],dtype=np.int64),
            'deviation':{'kind':'SAMPLED_ESTIMATE','max_mm':.01,
                         'allowed_deviation_mm':.08,'within_limit':True,
                         'certified':False},
            'face_budget':{'initial':20_000,'used':1,'maximum':320_000,
                           'refinements':0,'reduction_applied':True},
        }
    monkeypatch.setattr(general_reconstruction,'prepare_with_adaptive_face_budget',adaptive)
    load_calls=[]
    original_load=trimesh.load
    def track_load(*args,**kwargs):
        load_calls.append((args,kwargs))
        return original_load(*args,**kwargs)
    monkeypatch.setattr(general_reconstruction.trimesh,'load',track_load)
    out=tmp_path/'tessellated-candidate'

    result=prepare_open_surface_draft(source,'stl',1.,out)

    validation=json.loads((out/'validation.json').read_text())
    cad_ir=json.loads((out/'model.cad.json').read_text())
    assert result['surface_representation']=='TESSELLATED_AP242'
    assert calls and calls[0][0] is scan_cleaning.prepare_reviewed_mesh
    assert calls[0][1]['initial_faces']==20_000
    assert calls[0][1]['maximum_faces']==640_000
    assert validation['surface_representation']=='TESSELLATED_AP242'
    assert validation['validation_kind']=='TESSELLATED_EXCHANGE_FORMAT'
    assert validation['step_geometry_match']['matches'] is True
    assert validation['solid_count']==0 and validation['volume_mm3'] is None
    assert validation['unknown_regions']
    assert cad_ir['parameters']['surface_representation']=='TESSELLATED_AP242'
    assert result['simplification_deviation']['max_mm']==pytest.approx(.01)
    assert validation['source_geometry_preserved'] is False
    assert validation['simplification_face_budget']['reduction_applied'] is True
    assert validation['simplification_face_budget']['used']==1
    assert validation['valid_faces_represented']==1
    assert result['stage_timings_seconds']['stl_roundtrip']==0.0
    assert len(load_calls)==2  # source import plus validation of exported STL sections
    assert str(load_calls[1][0][0]).endswith('model.stl')
    assert 'TESSELLATED_SHAPE_REPRESENTATION' in (out/'model.step').read_text(errors='replace')


def test_dense_open_surface_uses_supported_analytic_patches_and_keeps_unknown_side(tmp_path, monkeypatch):
    monkeypatch.setattr(general_reconstruction, '_TESSELLATED_STEP_FACE_THRESHOLD', 1)
    mesh=trimesh.creation.box(extents=(12.,8.,6.))
    mesh=mesh.subdivide().subdivide()
    mesh.update_faces(mesh.face_normals[:,2] < 0.9)  # leave the top surface unobserved
    mesh.remove_unreferenced_vertices()
    source=mesh.export(file_type='stl')
    out=tmp_path/'analytic-open-surface'
    load_calls=[]
    original_load=trimesh.load
    def track_load(*args,**kwargs):
        load_calls.append((args,kwargs))
        return original_load(*args,**kwargs)
    monkeypatch.setattr(general_reconstruction.trimesh,'load',track_load)

    result=prepare_open_surface_draft(source,'stl',1.,out)

    validation=result['validation']
    patches=validation['planar_patch_aggregation']
    assert patches['patch_count'] >= 4
    assert patches['max_projection_mm'] <= patches['tolerance_mm']
    assert validation['candidate_kind']=='OPEN_SURFACE'
    assert validation['solid_count']==0 and validation['volume_mm3'] is None
    assert validation['unknown_regions']
    assert validation['open_boundary_loop_count']==1
    assert result['stage_timings_seconds']['stl_roundtrip']==0.0
    assert len(load_calls)==3  # source, STEP candidate, and exported STL sections
    assert str(load_calls[-1][0][0]).endswith('model.stl')
    assert mesh.export(file_type='stl')==source


def test_step_triangle_roundtrip_match_tolerates_kernel_precision():
    vertices=np.asarray([[100.0,0,0],[101.0,0,0],[100.0,1.0,0]],dtype=float)
    faces=np.asarray([[0,1,2]],dtype=np.int64)
    imported=vertices[[2,0,1]]+np.asarray([2e-8,-2e-8,1e-8])

    class Point:
        def __init__(self,values): self.values=values
        def toTuple(self): return tuple(self.values)
    class Vertex:
        def __init__(self,values): self.values=values
        def Center(self): return Point(self.values)
    class Face:
        def Vertices(self): return [Vertex(point) for point in imported]
    class Shape:
        def Faces(self): return [Face()]

    report=general_reconstruction._step_triangle_geometry_report(
        vertices,faces,Shape(),tolerance=1e-7
    )
    assert report['matches'] is True
    assert report['unmatched_face_count']==0
    assert report['max_vertex_deviation_mm'] <= 1e-7


def test_step_triangle_roundtrip_match_rejects_material_geometry_change():
    vertices=np.asarray([[0.,0,0],[1.,0,0],[0.,1.0,0]],dtype=float)
    faces=np.asarray([[0,1,2]],dtype=np.int64)
    imported=vertices+np.asarray([0.,0.,1e-4])

    class Point:
        def __init__(self,values): self.values=values
        def toTuple(self): return tuple(self.values)
    class Vertex:
        def __init__(self,values): self.values=values
        def Center(self): return Point(self.values)
    class Face:
        def Vertices(self): return [Vertex(point) for point in imported]
    class Shape:
        def Faces(self): return [Face()]

    report=general_reconstruction._step_triangle_geometry_report(
        vertices,faces,Shape(),tolerance=1e-7
    )
    assert report['matches'] is False
    assert report['unmatched_face_count']==1
    assert report['max_vertex_deviation_mm'] > 1e-7


def test_open_surface_draft_retries_with_more_detail_and_records_budget(tmp_path, monkeypatch):
    mesh=open_mesh()
    raw=mesh.export(file_type='stl')
    budgets=[]
    reconstruction_budgets=[]

    def prepare(vertices, faces, *, max_faces, all_vertices_referenced=False):
        budgets.append(max_faces)
        if max_faces==20_000:
            raise ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
        return {'vertices':vertices.copy(),'faces':faces.copy(),
                'deviation':{'kind':'SAMPLED_ESTIMATE','max_mm':0.01,'certified':False}}

    def reconstruct(_path, output_dir, **kwargs):
        reconstruction_budgets.append(kwargs.get('max_faces'))
        output_dir.mkdir(parents=True,exist_ok=True)
        (output_dir/'validation.json').write_text(json.dumps({'status':'SUCCESS'}))
        stl_path=output_dir/'model.stl'
        kwargs['preloaded_mesh'].export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(scan_cleaning,'prepare_reviewed_mesh',prepare)
    monkeypatch.setattr(general_reconstruction,'reconstruct_arbitrary_scan',reconstruct)

    result=prepare_open_surface_draft(raw,'stl',1.,tmp_path/'candidate')

    assert budgets==[20_000,40_000]
    assert reconstruction_budgets==[40_000]
    assert result['status']=='OPEN_SURFACE'
    assert result['unknown_regions']==[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}]
    assert result['simplification_face_budget']=={
        'initial':20_000,'used':40_000,'maximum':640_000,'refinements':1,
        'candidate_face_count':len(mesh.faces),'reduction_applied':False,
    }
    assert result['validation']['simplification_face_budget']==result['simplification_face_budget']
    assert raw==mesh.export(file_type='stl')


def test_open_surface_draft_preserves_source_and_marks_quality_review_at_cap(tmp_path, monkeypatch):
    mesh=open_mesh()
    raw=mesh.export(file_type='stl')
    reconstruction_budgets=[]

    def prepare(vertices, faces, *, max_faces, all_vertices_referenced=False):
        error=ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
        error.best_effort={
            'vertices':vertices.copy(),'faces':faces.copy(),
            'deviation':{'kind':'SAMPLED_ESTIMATE','max_mm':0.4 if max_faces==40_000 else 0.8,
                         'allowed_deviation_mm':0.2,'within_limit':False,'certified':False},
        }
        raise error

    def reconstruct(_path, output_dir, **kwargs):
        reconstruction_budgets.append(kwargs.get('max_faces'))
        output_dir.mkdir(parents=True,exist_ok=True)
        (output_dir/'validation.json').write_text(json.dumps({'status':'SUCCESS'}))
        stl_path=output_dir/'model.stl'
        kwargs['preloaded_mesh'].export(stl_path)
        return {'status':'SUCCESS','candidate_kind':'OPEN_SURFACE',
                'files':{'stl':str(stl_path)}}

    monkeypatch.setattr(scan_cleaning,'prepare_reviewed_mesh',prepare)
    monkeypatch.setattr(general_reconstruction,'reconstruct_arbitrary_scan',reconstruct)

    result=prepare_open_surface_draft(raw,'stl',1.,tmp_path/'candidate')

    assert result['simplification_face_budget']=={
        'initial':20_000,'used':len(mesh.faces),'maximum':len(mesh.faces),
        'reduction_ceiling':640_000,'refinements':5,
        'ceiling_reached':True,'strategy':'SOURCE_PRESERVED_AFTER_QUALITY_FAILURE',
        'best_effort_candidate_face_count':len(mesh.faces),
        'candidate_face_count':len(mesh.faces),'reduction_applied':False,
    }
    assert result['simplification_quality_review']=={
        'status':'REVIEW_REQUIRED','reason':'SIMPLIFICATION_DEVIATION_TOO_HIGH',
    }
    assert result['simplification_deviation'] is None
    assert result['validation']['simplification_quality_review']==result['simplification_quality_review']
    assert result['validation']['simplification_fallback']['reason']=='SIMPLIFICATION_DEVIATION_TOO_HIGH'
    assert result['validation']['simplification_fallback']['rejected_simplification_deviation']['max_mm']==pytest.approx(.4)
    assert reconstruction_budgets==[]


def test_draft_rejects_point_cloud_without_filling_holes(tmp_path):
    cloud=trimesh.points.PointCloud(np.asarray(open_mesh().vertices)).export(file_type='ply')
    with pytest.raises(GeneralReconstructionError,match='TOPOLOGY_REQUIRED'):
        prepare_open_surface_draft(cloud,'ply',1.,tmp_path/'candidate')


def test_draft_rejects_nonmanifold_input(tmp_path):
    mesh=open_mesh();mesh.faces=np.vstack([mesh.faces,mesh.faces[0]])
    with pytest.raises(GeneralReconstructionError,match='NONMANIFOLD_MESH'):
        prepare_open_surface_draft(mesh.export(file_type='stl'),'stl',1.,tmp_path/'candidate')


@pytest.mark.parametrize('tamper_before', [True, False])
def test_api_reconstructs_only_verified_source_snapshot(fixture_client, monkeypatch, tamper_before):
    from scan2cad_recovery.store import Store
    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name': 'integrity'}).json()['id']
    raw = open_mesh().export(file_type='stl')
    aid = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',
        content=raw, headers={'Content-Type':'application/octet-stream'}).json()['asset_id']
    assert client.post(f'/api/v1/projects/{pid}/calibrate', json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True}).status_code == 200
    store = Store(root)
    with store.connect() as c:
        asset = store.row(c, 'assets', aid, pid)
        original = store.path(pid, asset['relative_path'])
    called = []
    class Engine:
        def process_and_reconstruct(self, path, output, **kwargs):
            called.append(True)
            original.write_bytes(b'changed during processing')
            assert path.read_bytes() == raw
            return {'status':'SURFACE_TOPOLOGY_REQUIRED'}
    monkeypatch.setattr(api,'SMART_RECONSTRUCTION_AVAILABLE',True)
    monkeypatch.setattr(api, '_new_smart_gpu_engine', Engine)
    if tamper_before:
        original.write_bytes(b'changed before processing')
    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})
    assert response.status_code == (409 if tamper_before else 422)
    assert bool(called) is not tamper_before
    with store.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM artifacts WHERE project_id=?',(pid,)).fetchone()[0] == 0


def test_api_returns_and_persists_open_surface_detail_budget(fixture_client, monkeypatch):
    from scan2cad_recovery.store import Store

    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name': 'quality-budget'}).json()['id']
    raw = open_mesh().export(file_type='stl')
    aid = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',
        content=raw, headers={'Content-Type':'application/octet-stream'}).json()['asset_id']
    assert client.post(f'/api/v1/projects/{pid}/calibrate', json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True}).status_code == 200

    budget = {'initial':20_000,'used':40_000,'maximum':320_000,'refinements':1}
    deviation = {'kind':'SAMPLED_ESTIMATE','max_mm':0.01,'certified':False}
    boundaries = [{'status':'OBSERVED_BOUNDARY','kind':'OPEN_BOUNDARY_ENVELOPE','edge_count':12,
                   'min':[0.,0.,0.],'max':[1.,1.,0.]}]

    class Engine:
        def process_and_reconstruct(self, *_args, **_kwargs):
            raise ModuleNotFoundError('torch unavailable', name='torch')

    def prepare(_raw, _kind, _scale, output_dir):
        output_dir.mkdir(parents=True, exist_ok=True)
        for name in ('model.step','model.stl','model.py'):
            (output_dir/name).write_bytes(b'candidate')
        (output_dir/'model.cad.json').write_text(json.dumps({'family':'GENERAL_ARBITRARY_BREP'}))
        (output_dir/'validation.json').write_text(json.dumps({
                'status':'OPEN_SURFACE','brep_valid':True,'step_roundtrip_valid':True,'solid_count':0,
                'certified':False,'volume_mm3':None,
            'unknown_regions':[{'status':'UNKNOWN','reason':'UNOBSERVED_SOURCE_SURFACE'}],
            'observed_open_boundaries':boundaries,
        }))
        return {'status':'OPEN_SURFACE','unknown_regions':[{'status':'UNKNOWN','reason':'UNOBSERVED_SOURCE_SURFACE'}],
                'simplification_deviation':deviation,'simplification_face_budget':budget}

    monkeypatch.setattr(api,'SMART_RECONSTRUCTION_AVAILABLE',True)
    monkeypatch.setattr(api,'CAD_RECONSTRUCTION_AVAILABLE',True)
    monkeypatch.setattr(api,'_new_smart_gpu_engine',lambda:Engine())
    monkeypatch.setattr(general_reconstruction,'prepare_open_surface_draft',prepare)

    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})

    assert response.status_code == 201
    assert response.json()['simplification_face_budget'] == budget
    assert response.json()['validation']['observed_open_boundaries'] == boundaries
    with Store(root).connect() as c:
        candidate_id=response.json()['candidate_id']
        artifact=c.execute("SELECT relative_path FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='lineage.json'",
                           (pid,candidate_id)).fetchone()
        assert artifact is not None
        lineage=Store(root).path(pid,artifact['relative_path']).read_text()
    assert json.loads(lineage)['simplification_face_budget'] == budget
    assert json.loads(lineage)['observed_open_boundaries'] == boundaries


def test_api_publishes_open_surface_as_reviewable_draft(fixture_client,monkeypatch):
    from scan2cad_recovery.store import Store
    client,root=fixture_client
    pid=client.post('/api/v1/projects',json={'name':'Otevřený povrch'}).json()['id']
    source=open_mesh().export(file_type='stl')
    upload=client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',content=source,
                       headers={'Content-Type':'application/octet-stream'}).json()
    aid=upload['asset_id']
    assert client.post(f'/api/v1/projects/{pid}/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True}).status_code==200
    class OpenEngine:
        def process_and_reconstruct(self,*args,**kwargs):return {'status':'OPEN_SURFACE'}
    monkeypatch.setattr(api,'SMART_RECONSTRUCTION_AVAILABLE',True)
    monkeypatch.setattr(api, '_new_smart_gpu_engine',OpenEngine)
    response=client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})
    assert response.status_code==201,response.text
    data=response.json()
    assert data['validation']['status']=='OPEN_SURFACE'
    assert data['validation']['unknown_regions'] and data['validation']['volume_mm3'] is None
    assert data['planar_patch_aggregation']==data['validation']['planar_patch_aggregation']
    assert data['mesh_preprocessing']==data['validation']['mesh_preprocessing']
    boundaries=data['validation']['observed_open_boundaries']
    assert boundaries
    assert 'model.step' in data['artifacts']
    reads=[];read_checked=Store.read_checked
    def tracked_read(store,project_id,relative,digest):
        reads.append(relative)
        return read_checked(store,project_id,relative,digest)
    monkeypatch.setattr(Store,'read_checked',tracked_read)
    detail=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}")
    assert detail.status_code==200,detail.text
    assert detail.json()['lineage']['observed_open_boundaries']==boundaries
    assert detail.json()['lineage']['planar_patch_aggregation']==data['planar_patch_aggregation']
    assert not any(path.endswith(('.step','.stl','.py')) for path in reads)
    reads.clear()
    checked=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/validate")
    assert checked.status_code==200 and checked.json()['status']=='OPEN_SURFACE'
    assert [path.rsplit('/',1)[-1] for path in reads if path.endswith(('.step','.stl','.py'))]==['model.step']
    assert checked.json()['solid_count']==0
    assert checked.json()['volume_mm3'] is None
    preview=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/preview").json()
    assert preview['frame_id']=='SCAN_CALIBRATED'
    assert preview['bounds']['extents']==pytest.approx(open_mesh().extents)
    derived=client.post(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/derived-source",
                        json={'expected_revision':data['revision']})
    assert derived.status_code==200,derived.text
    assert derived.json()['source_kind']=='DERIVED_CAD' and derived.json()['unknown_regions']


def test_api_uses_general_cpu_reconstruction_when_torch_unavailable(fixture_client,monkeypatch):
    from scan2cad_recovery import general_reconstruction
    client,root=fixture_client
    pid=client.post('/api/v1/projects',json={'name':'Uzavřený díl bez CUDA'}).json()['id']
    source=trimesh.creation.box(extents=[12.,8.,4.]).export(file_type='stl')
    upload=client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=closed.stl',content=source,
                       headers={'Content-Type':'application/octet-stream'}).json()
    aid=upload['asset_id']
    calibrated=client.post(f'/api/v1/projects/{pid}/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True})
    assert calibrated.status_code==200
    monkeypatch.setattr(api,'SMART_RECONSTRUCTION_AVAILABLE',False)
    monkeypatch.setattr(api,'SMART_GPU_RECONSTRUCTION_AVAILABLE',False)
    monkeypatch.setattr(api,'CAD_RECONSTRUCTION_AVAILABLE',True)
    calls=[]
    reconstruct=general_reconstruction.reconstruct_arbitrary_scan
    def tracked(*args,**kwargs):
        calls.append((args[0],kwargs.get('scale_mm',args[2] if len(args)>2 else None)))
        return reconstruct(*args,**kwargs)
    monkeypatch.setattr(general_reconstruction,'reconstruct_arbitrary_scan',tracked)

    response=client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})

    assert response.status_code==201,response.text
    candidate=response.json()
    assert candidate['validation']['status']=='VALID'
    assert candidate['validation']['candidate_kind']=='SOLID'
    assert candidate['validation']['solid_count']==1
    assert candidate['execution']['mode']=='CPU_GENERAL_RECONSTRUCTION'
    assert len(calls)==1 and calls[0][1]==pytest.approx(1.)
    from scan2cad_recovery.store import Store
    store=Store(root)
    with store.connect() as c:
        asset=store.row(c,'assets',aid,pid)
        assert store.read_checked(pid,asset['relative_path'],asset['sha256'])==source
        step=store.row(c,'artifacts',candidate['artifacts']['model.step']['id'],pid)
    store.path(pid,step['relative_path']).write_bytes(b'tampered')
    corrupt=client.get(f"/api/v1/projects/{pid}/cad/candidates/{candidate['candidate_id']}/validate")
    assert corrupt.status_code==409


def test_smart_gpu_endpoint_uses_reviewable_general_cpu_fallback(fixture_client,monkeypatch):
    client,_=fixture_client
    pid=client.post('/api/v1/projects',json={'name':'CPU záloha'}).json()['id']
    source=open_mesh().export(file_type='stl')
    upload=client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',content=source,
                       headers={'Content-Type':'application/octet-stream'}).json()
    aid=upload['asset_id']
    calibrated=client.post(f'/api/v1/projects/{pid}/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True})
    assert calibrated.status_code==200
    monkeypatch.setattr(api,'SMART_RECONSTRUCTION_AVAILABLE',False)
    monkeypatch.setattr(api,'SMART_GPU_RECONSTRUCTION_AVAILABLE',False)
    def missing_torch_engine():
        raise ModuleNotFoundError("No module named 'torch'",name='torch')
    monkeypatch.setattr(api,'_new_smart_gpu_engine',missing_torch_engine)
    response=client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})
    assert response.status_code==201,response.text
    data=response.json()
    assert data['validation']['status']=='OPEN_SURFACE'
    assert data['validation']['unknown_regions']
    assert data['execution']['device']=='CPU'
    assert data['execution']['mode']=='CPU_OPEN_SURFACE_FALLBACK'
    assert data['execution']['fallback_reason']=='OPEN_SURFACE_REQUIRES_REVIEW'
    assert data['execution']['duration_seconds']>=0
    detail=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}").json()
    assert detail['lineage']['engine']=='VERIFIED_SOURCE_OPEN_SURFACE'
    assert detail['lineage']['execution']==data['execution']


def test_api_falls_back_to_reviewable_open_surface_for_invalid_geometry(fixture_client,monkeypatch):
    client,root=fixture_client
    pid=client.post('/api/v1/projects',json={'name':'Neuzavřený sken'}).json()['id']
    source=open_mesh().export(file_type='stl')
    upload=client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',content=source,
                       headers={'Content-Type':'application/octet-stream'}).json()
    aid=upload['asset_id']
    calibrated=client.post(f'/api/v1/projects/{pid}/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True})
    assert calibrated.status_code==200
    class InvalidGeometryEngine:
        def process_and_reconstruct(self,*args,**kwargs):return {'status':'INVALID_GEOMETRY'}
    monkeypatch.setattr(api, '_new_smart_gpu_engine',InvalidGeometryEngine)
    response=client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})
    assert response.status_code==201,response.text
    data=response.json()
    assert data['validation']['status']=='OPEN_SURFACE'
    assert data['validation']['solid_count']==0 and data['validation']['volume_mm3'] is None
    assert data['validation']['unknown_regions']
    checked=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/validate")
    assert checked.status_code==200 and checked.json()['status']=='OPEN_SURFACE'
    assert checked.json()['solid_count']==0 and checked.json()['volume_mm3'] is None
    from scan2cad_recovery.store import Store
    store=Store(root)
    with store.connect() as c:
        asset=store.row(c,'assets',aid,pid)
        assert store.read_checked(pid,asset['relative_path'],asset['sha256'])==source


def test_version_reports_smart_engine_and_cuda_separately(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(api,'SMART_RECONSTRUCTION_AVAILABLE',True)
    monkeypatch.setattr(api,'SMART_GPU_RECONSTRUCTION_AVAILABLE',False)
    client=TestClient(api.create_app(tmp_path, token='x'*32),base_url='http://127.0.0.1')
    capabilities=client.get('/api/v1/version', headers={'Authorization': 'Bearer ' + 'x'*32}).json()['capabilities']
    assert capabilities['cad_reconstruction'] is True
    assert capabilities['smart_reconstruction'] is True
    assert capabilities['smart_gpu_reconstruction'] is False


def test_open_surface_draft_over_real_mcp_stdio(tmp_path):
    pytest.importorskip('torch')
    import anyio
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    path=tmp_path/'open.stl';open_mesh().export(path); original=path.read_bytes()
    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-m','scan2cad_recovery.mcp_server',
                                                                    '--data-dir',str(tmp_path/'store')],
                                     env={**os.environ,'SCAN2CAD_ALLOWED_FILE_ROOTS':str(tmp_path)})
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    result=await session.call_tool(name,args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                result=await call('scan_to_cad',{'input_path':str(path),
                    'scale_mm_per_source_unit':1.,'reference_id':'test scanner units'})
                assert result['status']=='REVIEW_REQUIRED', result
                assert result['validation']['status']=='OPEN_SURFACE' and result['unknown_regions']
                assert result['artifacts']['model.step']['path']
                checked=await call('cad_validate',{'project_id':result['project_id'],
                    'candidate_id':result['candidate_id']})
                assert checked['status']=='OPEN_SURFACE', checked
                assert checked['brep_valid'] is True and checked['solid_count']==0
                assert checked['volume_mm3'] is None
                assert path.read_bytes()==original
    anyio.run(run)


def test_open_surface_draft_in_browser(tmp_path):
    import os
    import socket
    import subprocess
    import sys
    import time
    import httpx
    from conftest import ROOT, find_chrome, select_saved_project_in_browser, reveal_studio_control
    playwright=pytest.importorskip('playwright.sync_api');chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    source=tmp_path/'open.stl';open_mesh().export(source)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'open-draft-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path/'store'),
        '--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(base+'/health',timeout=1,trust_env=False).status_code==200:break
            except httpx.TransportError:pass
            time.sleep(.1)
        else:pytest.fail('server did not start')
        capabilities=httpx.get(base+'/api/v1/version',timeout=10,trust_env=False,
            headers={'Authorization': f"Bearer {env['SCAN2CAD_SESSION_TOKEN']}"}).json()['capabilities']
        assert capabilities['cad_reconstruction'] is True
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page(accept_downloads=True);page.goto(base+'/studio/');page.locator('#studio-language').select_option('cs')
            validation_responses=[];page_errors=[];console_errors=[];failed_requests=[];network_responses=[]
            page.on('response',lambda response:network_responses.append((response.status,response.url)))
            def capture_validation_response(response):
                if '/validate' not in response.url:
                    return
                try:
                    payload=response.json()
                    assessment=payload.get('result_assessment') if isinstance(payload,dict) else None
                    summary={key:payload.get(key) for key in ('status','reason','assessment_status','validation_kind','surface_representation','step_roundtrip_valid','solid_count','volume_mm3','brep_valid') if isinstance(payload,dict)}
                    if isinstance(payload,dict) and isinstance(payload.get('step_geometry_match'),dict):
                        summary['step_geometry_match']={key:payload['step_geometry_match'].get(key) for key in ('matches','representation','triangle_count','vertex_count','solid_count','max_roundtrip_deviation_mm')}
                    if isinstance(assessment,dict):
                        summary['result_assessment']={key:assessment.get(key) for key in ('geometry_status','validation_status','transport_status','candidate_sha256','source_sha256')}
                except Exception as exc:
                    summary={'body_error':str(exc),'text':response.text()[:1200]}
                validation_responses.append({'status':response.status,'url':response.url,'body':summary})
            page.on('response',capture_validation_response)
            page.on('pageerror',lambda error:page_errors.append(str(error)))
            page.on('console',lambda message:console_errors.append(f'{message.type}: {message.text}'))
            page.on('requestfailed',lambda request:failed_requests.append((request.url,request.failure)))
            page.locator('#wizard-file-input').set_input_files(str(source))
            try:
                page.locator('#wizard-step-2').wait_for(state='visible',timeout=10000)
            except Exception as exc:
                raise AssertionError(
                    f"Upload did not reach step 2: body={page.locator('body').inner_text()[-600:]!r}; "
                    f"page_errors={page_errors}; console={console_errors}; "
                    f"failed_requests={failed_requests}; responses={network_responses}"
                ) from exc
            page.reload()
            page.locator('#wizard-project-select option:nth-child(2)').wait_for(state='attached')
            project_id=page.locator('#wizard-project-select option:nth-child(2)').get_attribute('value')
            select_saved_project_in_browser(page,project_id)
            page.locator('#wizard-project-select option:nth-child(2)').wait_for(state='attached')
            page.locator('#wizard-scan-select option:nth-child(2)').wait_for(state='attached')
            page.locator('#wizard-scan-select').select_option(index=1);page.locator('#wizard-open-scan').click()
            page.locator('#wizard-step-2').wait_for(state='visible')
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            page.locator('#wizard-prepare-btn').click()
            page.locator('#wizard-step-3').wait_for(state='visible')
            page.locator('#wizard-run-btn:not(:disabled)').wait_for(state='attached')
            page.locator('#wizard-run-btn').click()
            page.locator('#wizard-step-4').wait_for(state='visible',timeout=90000)
            assert page.locator('#wizard-success-title').inner_text().startswith('Otevřený povrch')
            assert 'neznámá' in page.locator('#wizard-success-desc').inner_text()
            assert page.get_by_role('button',name='2D DXF Výkres (.dxf)').count()==0
            page.locator('#wizard-other-downloads > summary').click()
            script = page.get_by_role('button', name='Skript CadQuery (.py)')
            assert 'neobsahuje upravitelné parametry' in script.inner_text()
            button=page.get_by_role('button',name='Stáhnout otevřený povrch (STEP)')
            with page.expect_download() as downloaded:button.click()
            step=tmp_path/'draft.step';downloaded.value.save_as(step)
            import cadquery as cq
            shape=cq.importers.importStep(str(step)).val()
            assert shape.isValid() and len(shape.Solids())==0 and len(shape.Faces())==len(open_mesh().faces)
            page.reload();select_saved_project_in_browser(page,project_id)
            page.locator('#wizard-project-select option:nth-child(2)').wait_for(state='attached')
            page.locator('#wizard-scan-select option:nth-child(2)').wait_for(state='attached')
            page.locator('#wizard-scan-select').select_option(index=1);page.locator('#wizard-open-scan').click()
            page.locator('#wizard-step-2').wait_for(state='visible')
            assert page.locator('#wizard-scale-entry').count()==1 and page.locator('#wizard-scale-entry').is_hidden()
            assert 'Měřítko je uložené' in page.locator('#calibration-report').text_content()
            page.wait_for_function("() => document.querySelector('#wizard-run-btn')?.disabled === false", timeout=15_000)
            assert page.locator('#wizard-run-btn').is_enabled()
            source2=tmp_path/'other-open.stl';source2.write_bytes(source.read_bytes())
            page.locator('#wizard-change-file-btn').click()
            page.locator('#wizard-file-input').set_input_files(str(source2))
            page.locator('#wizard-scale-entry:not([hidden])').wait_for(state='visible')
            assert page.locator('#wizard-run-btn').is_disabled()
            assert page.locator('.scale-preset-btn[aria-pressed="true"]').count()==0
            page.reload()
            select_saved_project_in_browser(page,project_id)
            page.locator('#wizard-project-select option:nth-child(2)').wait_for(state='attached')
            page.locator('#wizard-model-select option:nth-child(2)').wait_for(state='attached')
            page.locator('#wizard-model-select').select_option(index=1)
            page.route('**/validate',lambda route:route.fulfill(status=200,content_type='application/json',body='{"status":"INVALID"}'))
            page.locator('#wizard-open-model').click()
            page.get_by_text('nepodařilo načíst nebo ověřit').wait_for(state='visible')
            assert page.locator('#wizard-step-1').is_visible()
            page.unroute('**/validate')
            page.locator('#wizard-open-model').click()
            page.locator('#wizard-step-4').wait_for(state='visible',timeout=15000)
            assert page.locator('#wizard-step-4').is_visible(),f"{page.locator('#wizard-saved-status').inner_text()} responses={validation_responses} errors={page_errors} console={console_errors}"
            assert page.locator('#wizard-success-title').inner_text().startswith('Otevřený povrch')
            assert page.get_by_role('button',name='Stáhnout otevřený povrch (STEP)').count()==1
            reveal_studio_control(page,'#refresh-candidates').click()
            page.locator('#candidate-list option:nth-child(2)').wait_for(state='attached')
            page.locator('#candidate-list').select_option(index=1)
            page.locator('#load-candidate').click()
            page.locator('#lineage').wait_for(state='visible')
            lineage=page.locator('#lineage').inner_text()
            validation_body=validation_responses[-1]['body']
            validation_assessment=validation_body.get('result_assessment') or {}
            assert validation_assessment.get('geometry_status')=='OPEN_SURFACE', {
                key:validation_body.get(key) for key in ('status','reason','validation_kind','surface_representation','step_roundtrip_valid','solid_count','volume_mm3','brep_valid','step_geometry_match')
            }|{'result_assessment':validation_assessment}
            assert 'Geometrie: Otevřený povrch' in lineage, (
                f'lineage={lineage!r}; saved_status={page.locator("#wizard-saved-status").inner_text()!r}; '
                f'validation_responses={validation_responses}; errors={page_errors}; console={console_errors}'
            )
            assert 'CANDIDATE_REQUIRES_REVIEW' not in lineage
            assert page.locator('#rebuild').is_disabled()
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


@pytest.mark.parametrize('kind', ['stl', 'ply'])
def test_large_open_mesh_preflights_before_expensive_gpu_engine(tmp_path, monkeypatch, kind):
    pytest.importorskip('torch')
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / f'open.{kind}'
    source.write_bytes(open_mesh().export(file_type=kind))
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.OPEN_SURFACE_PREFLIGHT_BYTES', 1, raising=False)
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.load_scan',
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            RuntimeError('GPU analysis must not run for an open mesh')))

    result = None
    try:
        result = SmartGPUEngine().process_and_reconstruct(source, tmp_path / 'candidate', scale_mm=1.0)
    except RuntimeError as exc:
        assert str(exc) == 'GPU analysis must not run for an open mesh'

    assert result is not None, 'large open mesh must bypass expensive GPU analysis'
    assert result['status'] == 'OPEN_SURFACE_DRAFT'
    assert result['planar_patch_aggregation']['certified'] is False
    assert result['mesh_preprocessing']['vertex_deduplication_backend'] in {'cpu', 'cuda'}
    assert result['execution']['mode'] == 'OPEN_SURFACE_PREFLIGHT'
    assert result['execution']['device'] in {'CPU', 'CUDA+CPU'}
    assert result['unknown_regions']
    assert (tmp_path / 'candidate' / 'model.step').is_file()


@pytest.mark.parametrize('kind', ['stl', 'obj', 'ply'])
def test_small_open_mesh_uses_topology_preflight_before_expensive_gpu_engine(tmp_path, monkeypatch, kind):
    pytest.importorskip('torch')
    from scan2cad_recovery.smart_cad_engine import OPEN_SURFACE_PREFLIGHT_BYTES, SmartGPUEngine

    source = tmp_path / f'small_open.{kind}'
    encoded = open_mesh().export(file_type=kind)
    source.write_bytes(encoded if isinstance(encoded, bytes) else encoded.encode('utf-8'))
    assert source.stat().st_size < OPEN_SURFACE_PREFLIGHT_BYTES
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.load_scan',
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            RuntimeError('GPU analysis must not run for an open mesh')))

    result = None
    try:
        result = SmartGPUEngine().process_and_reconstruct(source, tmp_path / 'candidate', scale_mm=1.0)
    except RuntimeError as exc:
        assert str(exc) == 'GPU analysis must not run for an open mesh'

    assert result is not None, 'small open mesh must be classified by topology before GPU analysis'
    assert result['status'] == 'OPEN_SURFACE_DRAFT'
    assert result['unknown_regions']
    assert (tmp_path / 'candidate' / 'model.step').is_file()


@pytest.mark.parametrize('face_header', ['', 'element face 0\nproperty list uchar int vertex_indices\n'])
def test_large_point_only_ply_skips_open_mesh_preflight_and_uses_cpu_fallback(tmp_path, monkeypatch, face_header):
    pytest.importorskip('torch')
    import torch
    from scan2cad_recovery import general_reconstruction, smart_cad_engine

    source = tmp_path / 'points.ply'
    source.write_text(
        'ply\nformat ascii 1.0\nelement vertex 4\n'
        'property float x\nproperty float y\nproperty float z\n'
        f'{face_header}end_header\n'
        '0 0 0\n1 0 0\n0 1 0\n0 0 1\n',
        encoding='ascii',
    )
    monkeypatch.setattr(smart_cad_engine, 'OPEN_SURFACE_PREFLIGHT_BYTES', 1)
    preflight_calls = []
    fallback_calls = []

    def reject_preflight(*_args, **_kwargs):
        preflight_calls.append(True)
        raise general_reconstruction.GeneralReconstructionError('TOPOLOGY_REQUIRED')

    def reconstruct(*args, **kwargs):
        fallback_calls.append((args, kwargs))
        return {'status': 'CPU_POINT_CLOUD_SURFACE_RECONSTRUCTION'}

    monkeypatch.setattr(general_reconstruction, 'prepare_open_surface_draft', reject_preflight)
    monkeypatch.setattr(general_reconstruction, 'reconstruct_arbitrary_scan', reconstruct)

    result = smart_cad_engine.SmartGPUEngine(device=torch.device('cpu')).process_and_reconstruct(
        source, tmp_path / 'candidate', scale_mm=1.0
    )

    assert result['status'] == 'CPU_POINT_CLOUD_SURFACE_RECONSTRUCTION'
    assert preflight_calls == []
    assert len(fallback_calls) == 1


def test_api_publishes_large_open_preflight_draft_with_safe_validation(fixture_client, monkeypatch):
    pytest.importorskip('torch')
    import hashlib
    from scan2cad_recovery.store import Store

    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name': 'Open surface preflight'}).json()['id']
    source = open_mesh().export(file_type='stl')
    upload = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',
                         content=source, headers={'Content-Type': 'application/octet-stream'}).json()
    aid = upload['asset_id']
    calibrated = client.post(f'/api/v1/projects/{pid}/calibrate', json={
        'expected_revision': 1, 'asset_id': aid, 'scale_mm_per_source_unit': 1.0,
        'reference_id': 'Creality Ferret confirmed units', 'user_confirmed': True})
    assert calibrated.status_code == 200

    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.OPEN_SURFACE_PREFLIGHT_BYTES', 1)
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.load_scan',
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            RuntimeError('GPU analysis must not run for an open mesh')))
    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct', json={
        'expected_revision': 2, 'asset_id': aid, 'user_confirmed': True})

    assert response.status_code == 201, response.text
    candidate = response.json()
    assert candidate['validation']['status'] == 'OPEN_SURFACE'
    assert candidate['validation']['volume_mm3'] is None
    assert candidate['validation']['unknown_regions']
    assert 'model.step' in candidate['artifacts']
    checked = client.get(f"/api/v1/projects/{pid}/cad/candidates/{candidate['candidate_id']}/validate")
    assert checked.status_code == 200
    assert checked.json()['status'] == 'OPEN_SURFACE'
    assert checked.json()['solid_count'] == 0
    assert checked.json()['volume_mm3'] is None
    with Store(root).connect() as connection:
        stored = connection.execute('SELECT sha256 FROM assets WHERE id=?', (aid,)).fetchone()
        assert stored['sha256'] == hashlib.sha256(source).hexdigest()


def test_smart_gpu_engine_returns_per_stage_timings_for_mcp_diagnostics(tmp_path, monkeypatch):
    torch = pytest.importorskip('torch')
    from scan2cad_recovery import smart_cad_engine

    source = tmp_path / 'mesh.stl'
    source.write_bytes(b'mock mesh')
    timings = {
        'vertex_deduplication': 0.25,
        'source_topology': 0.12,
        'cad_surface_candidate': 8.5,
        'total': 9.0,
    }
    draft = {
        'unknown_regions': [{'status': 'UNKNOWN'}],
        'observed_open_boundaries': [],
        'simplification_deviation': None,
        'simplification_face_budget': {},
        'planar_patch_aggregation': {},
        'mesh_preprocessing': {
            'vertex_deduplication_backend': 'cuda',
            'edge_topology_backend': 'cpu',
        },
        'stage_timings_seconds': timings,
    }
    monkeypatch.setattr(smart_cad_engine, 'OPEN_SURFACE_PREFLIGHT_BYTES', 1)
    monkeypatch.setattr(general_reconstruction, 'prepare_open_surface_draft',
                        lambda *_args: draft)

    result = smart_cad_engine.SmartGPUEngine(device=torch.device('cpu')).process_and_reconstruct(
        source, tmp_path / 'candidate', scale_mm=1.0
    )

    assert result['stage_timings_seconds'] == timings
