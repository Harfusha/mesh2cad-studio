"""Geometry integration only; project persistence and user review are separate gates."""
import numpy as np
import pytest
import trimesh
from scan2cad_recovery.services.candidate_validation_service import validate_candidate_geometry


from scan2cad_recovery.general_reconstruction import HAS_OCP, reconstruct_arbitrary_scan
from scan2cad_recovery.scan_cleaning import review_fixture_mesh_faces, apply_fixture_mesh_review
pytestmark = pytest.mark.unit


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE / CadQuery required')
def test_disconnected_fixture_removal_produces_valid_part_step(tmp_path):
    import cadquery as cq
    fixture = trimesh.creation.icosphere(subdivisions=1, radius=2.)
    fixture.apply_scale([1., 1.5, .6])
    part = trimesh.creation.box(extents=[2., 3., 5.])
    part.apply_translation([0., 0., 7.])
    original = trimesh.util.concatenate((fixture, part))
    old_vertices, old_faces = original.vertices.copy(), original.faces.copy()
    proposal = review_fixture_mesh_faces(original.triangles, fixture.triangles, tolerance=1e-5)
    assert len(proposal['proposed_faces']) == len(fixture.faces)
    cleaned = apply_fixture_mesh_review(original.vertices, original.faces, proposal,
                                         selected_faces=proposal['proposed_faces'])
    assert cleaned['new_boundary_edge_count'] == 0
    mesh = trimesh.Trimesh(vertices=cleaned['vertices'], faces=cleaned['faces'], process=False)
    path = tmp_path / 'cleaned.stl'; mesh.export(path)
    result = reconstruct_arbitrary_scan(path, tmp_path / 'cad', sewing_tolerance=1e-6)
    assert result['candidate_kind'] == 'SOLID'
    shape = cq.importers.importStep(result['files']['step']).val()
    assert shape.isValid() and len(shape.Solids()) == 1
    assert shape.Volume() == pytest.approx(30., rel=1e-5)
    assert shape.BoundingBox().zmin == pytest.approx(4.5, abs=1e-5)
    np.testing.assert_array_equal(original.vertices, old_vertices)
    np.testing.assert_array_equal(original.faces, old_faces)


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE / CadQuery required')
def test_removing_a_touching_face_exports_only_an_open_surface(tmp_path):
    import cadquery as cq
    original = trimesh.creation.box(extents=[2., 3., 4.])
    fixture_triangles = original.triangles[[0]]
    proposal = review_fixture_mesh_faces(original.triangles, fixture_triangles, tolerance=1e-5)
    assert proposal['proposed_faces'].tolist() == [0]
    cleaned = apply_fixture_mesh_review(original.vertices, original.faces, proposal,
                                         selected_faces=proposal['proposed_faces'])
    assert cleaned['new_boundary_edge_count'] == 3
    mesh = trimesh.Trimesh(vertices=cleaned['vertices'], faces=cleaned['faces'], process=False)
    path = tmp_path / 'cleaned.stl'; mesh.export(path)
    result = reconstruct_arbitrary_scan(path, tmp_path / 'cad', sewing_tolerance=1e-6)
    shape = cq.importers.importStep(result['files']['step']).val()
    assert result['candidate_kind'] == 'OPEN_SURFACE'
    assert shape.isValid() and len(shape.Solids()) == 0
    assert len(shape.Faces()) == len(original.faces) - 1
    assert cleaned['hidden_surface_filled'] is False


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE / CadQuery required')
def test_project_confirmation_builds_a_new_checked_step_from_reviewed_mesh(tmp_path, monkeypatch):
    import hashlib
    import cadquery as cq
    from scan2cad_recovery import mcp_server
    from scan2cad_recovery.store import Store, ident, utc
    store = Store(tmp_path); project = ident('project'); part_id, fixture_id = ident('asset'), ident('asset')
    fixture = trimesh.creation.icosphere(subdivisions=1, radius=2.); fixture.apply_scale([1., 1.5, .6])
    part = trimesh.creation.box(extents=[2., 3., 5.]); part.apply_translation([0., 0., 7.])
    combined = trimesh.util.concatenate((fixture, part))
    blobs = {}
    with store.transaction() as c:
        c.execute('INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)', (project, 'test', 3, utc()))
        for aid, mesh in ((part_id, combined), (fixture_id, fixture)):
            raw = mesh.export(file_type='stl'); relative = f'raw/{aid}.stl'; store.publish(project, relative, raw)
            digest = hashlib.sha256(raw).hexdigest(); blobs[aid] = (relative, digest)
            c.execute('INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)',
                      (aid, project, 'stl', relative, digest, aid+'.stl', utc()))
            c.execute('INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)',
                      (aid, project, 1., 'synthetic_reference', utc()))
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path); monkeypatch.setattr(mcp_server, '_store_instance', None)
    previous = ident('cad'); old_path = f'cad/{previous}/model.step'; old_data = b'previous candidate'
    old_digest = store.publish(project, old_path, old_data)
    with store.transaction() as c:
        c.execute('INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)',
                  (ident('artifact'),project,previous,'model.step',old_path,old_digest,utc()))
    proposal = mcp_server.fixture_removal_propose(project, part_id, fixture_id, 3)
    assert proposal['status'] == 'REVIEW_REQUIRED'
    mask = proposal['mesh_review']['mask_sha256']
    refused = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True,
                                                mesh_mask_sha256='0'*64, proposal_sha256=proposal['proposal_sha256'])
    assert refused['status'] == 'NEEDS_REVIEW' and not refused['candidate_created']
    conflict = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True,
                                                retained_indices=[0], mesh_mask_sha256=mask, proposal_sha256=proposal['proposal_sha256'])
    assert conflict['reason'] == 'POINT_AND_FACE_MASK_CONFLICT' and not conflict['candidate_created']
    result = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True,
                                              mesh_mask_sha256=mask, proposal_sha256=proposal['proposal_sha256'])
    assert result['status'] == 'REVIEW_REQUIRED' and result['validation']['status'] == 'VALID'
    assert result['candidate_id'] and result['step_path']
    repeated = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], result['revision'], True,
                                                mesh_mask_sha256=mask, proposal_sha256=proposal['proposal_sha256'])
    assert repeated['status'] == 'ALREADY_BUILT' and repeated['candidate_id'] == result['candidate_id']
    assert mcp_server.cad_validate(project, result['candidate_id'])['status'] == 'VALID'
    artifact = mcp_server.cad_get_artifact(project, result['artifacts']['model.step']['id'])
    assert artifact['path'] == result['step_path']
    shape = cq.importers.importStep(result['step_path']).val()
    assert shape.isValid() and shape.Volume() == pytest.approx(30., rel=1e-4)
    for relative, digest in blobs.values():
        assert hashlib.sha256(store.read_checked(project, relative, digest)).hexdigest() == digest
    assert store.read_checked(project, old_path, old_digest) == old_data


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE / CadQuery required')
def test_project_confirmation_preserves_open_surface_as_such(tmp_path, monkeypatch):
    import hashlib
    import scan2cad_recovery.scan_cleaning as cleaning
    from scan2cad_recovery import mcp_server
    from scan2cad_recovery.store import Store, ident, utc
    store=Store(tmp_path); project=ident('project'); part_id, fixture_id=ident('asset'),ident('asset')
    part=trimesh.creation.box(extents=[2., 3., 4.])
    fixture=trimesh.Trimesh(vertices=part.vertices, faces=part.faces[[0]], process=False)
    with store.transaction() as c:
        c.execute('INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)',(project,'test',3,utc()))
        for aid, mesh in ((part_id,part),(fixture_id,fixture)):
            raw=mesh.export(file_type='stl'); relative=f'raw/{aid}.stl';store.publish(project,relative,raw)
            c.execute('INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)',
                      (aid,project,'stl',relative,hashlib.sha256(raw).hexdigest(),aid+'.stl',utc()))
            c.execute('INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)',
                      (aid,project,1.,'synthetic_reference',utc()))
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    monkeypatch.setattr(cleaning,'propose_fixture_removal',lambda *_a,**_kw:{
        'status':'REVIEW_REQUIRED','removed_indices':[0],'removed_points':[[0.,0.,0.]],
        'registration':{'transform':{'rotation':np.eye(3).tolist(),'translation':[0.,0.,0.]}},
        'candidate_created':False,'unknown_regions':[{'description':'occluded'}]})
    proposal=mcp_server.fixture_removal_propose(project,part_id,fixture_id,3)
    result=mcp_server.scan_cleaning_confirm(project,proposal['workflow_id'],proposal['revision'],True,
                                            mesh_mask_sha256=proposal['mesh_review']['mask_sha256'], proposal_sha256=proposal['proposal_sha256'])
    assert result['status']=='REVIEW_REQUIRED' and result['validation']['status']=='OPEN_SURFACE'
    assert result['validation']['brep_valid'] is True and result['step_path']
    assert mcp_server.cad_validate(project,result['candidate_id'])['status']=='OPEN_SURFACE'


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE / CadQuery required')
def test_mixed_solid_and_free_surface_is_not_reported_as_valid_solid(tmp_path, monkeypatch):
    import cadquery as cq
    from scan2cad_recovery import mcp_server
    from scan2cad_recovery.store import Store, ident, utc
    box = cq.Workplane('XY').box(1, 1, 1).val()
    wire = cq.Workplane('XY').rect(1, 1).val()
    face = cq.Face.makeFromWires(wire).translate((0, 0, 3))
    compound = cq.Compound.makeCompound([box, face])
    source = tmp_path / 'mixed.step'; compound.exportStep(str(source))
    store=Store(tmp_path / 'workspace'); project=ident('project'); candidate=ident('cad')
    raw=source.read_bytes(); relative=f'cad/{candidate}/model.step'; digest=store.publish(project,relative,raw)
    with store.transaction() as c:
        c.execute('INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)',(project,'test',0,utc()))
        c.execute('INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)',
                  (ident('artifact'),project,candidate,'model.step',relative,digest,utc()))
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path / 'workspace');monkeypatch.setattr(mcp_server,'_store_instance',None)
    assert validate_candidate_geometry(store,project,candidate)['status'] != 'VALID'
    assert mcp_server.cad_validate(project,candidate)['status'] != 'VALID'
