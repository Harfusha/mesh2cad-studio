import numpy as np
import trimesh

from scan2cad_recovery import mcp_server
from test_scan_cleaning_mcp import _project_with_scans
import pytest
pytestmark = pytest.mark.unit


def test_mirror_mesh_review_is_bounded_and_follows_exclusions(tmp_path, monkeypatch):
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    vertices = np.array([[1, 0, 0], [1, 1, 0], [1, 0, 1], [1, 3, 0], [1, 4, 0], [1, 3, 1]], float)
    path = tmp_path / 'partial.stl'
    trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [3, 4, 5]], process=False).export(path)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    calibrated = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'measured test reference')
    preview = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_PLANE', calibrated['revision'],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert preview['status'] == 'REVIEW_REQUIRED'
    review = preview['mesh_review']
    assert review['status'] == 'PREVIEW_ONLY'
    assert review['added_face_count'] == 2
    assert review['symmetry_evidence'] == 'SAMPLED_MESH_SUPPORT'
    assert review['support_ratio'] == 0
    assert len(review['added_preview']) == 2
    assert 'added_triangles' not in review
    assert preview['candidate_created'] is False
    refused = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], preview['revision'], True,
                                                mesh_mask_sha256='0' * 64, proposal_sha256=preview['proposal_sha256'])
    assert refused['reason'] == 'MESH_REVIEW_MISMATCH'
    assert refused['candidate_created'] is False
    revised = mcp_server.scan_cleaning_resume(project, preview['workflow_id'], preview['revision'],
        excluded_regions=[{'center': [-1, 0.1, 0.1], 'radius': .2}])
    assert revised['mesh_review']['added_face_count'] == 1
    assert revised['mesh_review']['protected_face_count'] == 1


def test_mirror_mesh_review_over_stdio_mcp(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    store, project, _, _, _ = _project_with_scans(tmp_path)
    vertices = np.array([[1, 0, 0], [1, 1, 0], [1, 0, 1], [1, 3, 0], [1, 4, 0], [1, 3, 1]], float)
    path = tmp_path / 'partial.stl'
    trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [3, 4, 5]], process=False).export(path)

    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                async def call(name, args):
                    result = await client.call_tool(name, args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                scan = await call('project_add_scan', {'project_id': project, 'input_path': str(path), 'expected_revision': 3})
                preview = await call('symmetry_repair_propose', {'project_id': project, 'asset_id': scan['asset_id'],
                    'mode': 'MIRROR_PLANE', 'expected_revision': scan['revision'],
                    'plane_point': [0, 0, 0], 'plane_normal': [1, 0, 0]})
                assert preview['coordinate_space'] == 'SOURCE_UNITS'
                assert preview['mesh_review']['added_face_count'] == 2
                assert preview['mesh_review']['symmetry_evidence'] == 'SAMPLED_MESH_SUPPORT'
                assert preview['candidate_created'] is False
    anyio.run(run)


def test_supported_reviewed_mirror_mesh_can_create_new_open_step(tmp_path, monkeypatch):
    import hashlib
    import cadquery as cq

    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    vertices = np.array([[1, 0, 0], [1, 4, 0], [1, 0, 4], [1, 4, 4],
                         [-1, 0, 0], [-1, 4, 0], [-1, 0, 4], [-1, 4, 4],
                         [1, 6, 0], [1, 7, 0], [1, 6, 1]], float)
    faces = [[0, 1, 2], [1, 3, 2], [4, 6, 5], [5, 6, 7], [8, 9, 10]]
    path = tmp_path / 'part.stl'
    trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(path)
    original_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    scan = mcp_server.project_add_scan(project, str(path), 3)
    with store.connect() as c:
        asset = store.row(c, 'assets', scan['asset_id'], project)
        stored_source = store.path(project, asset['relative_path'])
    calibrated = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'measured reference')
    preview = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_PLANE', calibrated['revision'],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    review = preview['mesh_review']
    assert review['status'] == 'REVIEW_REQUIRED'
    assert review['support_ratio'] > .65
    assert review['added_face_count'] == 1
    assert review['after_preview']['display_points']
    assert review['mask_sha256']
    unconfirmed = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], preview['revision'], False,
                                                    mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert unconfirmed['status'] == 'NEEDS_CONFIRMATION'
    refused = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], preview['revision'], True,
                                                mesh_mask_sha256='0' * 64, proposal_sha256=preview['proposal_sha256'])
    assert refused['reason'] == 'MESH_REVIEW_MISMATCH'
    result = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], preview['revision'], True,
                                               mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['validation']['status'] == 'OPEN_SURFACE'
    assert result['candidate_created'] is True
    shape = cq.importers.importStep(result['step_path']).val()
    assert shape.isValid() and len(shape.Solids()) == 0 and len(shape.Faces()) == 6
    output_mesh = trimesh.load(result['artifacts']['model.stl']['path'], force='mesh', process=False)
    def key(triangle):
        return tuple(sorted(tuple(round(float(x), 6) for x in p) for p in triangle))
    output_faces = {key(t) for t in output_mesh.triangles}
    original_faces = {key(vertices[f]) for f in faces}
    assert original_faces <= output_faces
    assert hashlib.sha256(path.read_bytes()).hexdigest() == original_hash
    assert hashlib.sha256(stored_source.read_bytes()).hexdigest() == original_hash
    assert result['unknown_regions']


def test_protected_asymmetry_invalidates_reviewed_mirror_mask(tmp_path, monkeypatch):
    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    vertices = np.array([[1, 0, 0], [1, 4, 0], [1, 0, 4], [1, 4, 4],
                         [-1, 0, 0], [-1, 4, 0], [-1, 0, 4], [-1, 4, 4],
                         [1, 6, 0], [1, 7, 0], [1, 6, 1]], float)
    path = tmp_path / 'part.stl'
    trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [1, 3, 2], [4, 6, 5], [5, 6, 7], [8, 9, 10]], process=False).export(path)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    calibration = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'measured reference')
    preview = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_PLANE', calibration['revision'],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    old_mask = preview['mesh_review']['mask_sha256']
    updated = mcp_server.scan_cleaning_resume(project, preview['workflow_id'], preview['revision'],
        excluded_regions=[{'center': [-1, 6.1, .1], 'radius': .2}])
    assert updated['mesh_review']['protected_face_count'] == 1
    assert updated['mesh_review']['added_face_count'] == 0
    rejected = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], updated['revision'], True,
                                                 mesh_mask_sha256=old_mask, proposal_sha256=updated['proposal_sha256'])
    assert rejected['candidate_created'] is False
    with store.connect() as c:
        assert not c.execute('SELECT 1 FROM artifacts WHERE project_id=? AND kind=?', (project, 'model.step')).fetchone()


def test_supported_mirror_confirmation_through_stdio(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _, project, _, _, _ = _project_with_scans(tmp_path)
    vertices = np.array([[1, 0, 0], [1, 4, 0], [1, 0, 4], [1, 4, 4],
                         [-1, 0, 0], [-1, 4, 0], [-1, 0, 4], [-1, 4, 4],
                         [1, 6, 0], [1, 7, 0], [1, 6, 1]], float)
    path = tmp_path / 'part.stl'
    trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [1, 3, 2], [4, 6, 5], [5, 6, 7], [8, 9, 10]], process=False).export(path)

    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                async def call(name, args):
                    result = await client.call_tool(name, args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                scan = await call('project_add_scan', {'project_id': project, 'input_path': str(path), 'expected_revision': 3})
                calibration = await call('scan_set_scale', {'project_id': project, 'asset_id': scan['asset_id'],
                    'expected_revision': scan['revision'], 'scale_mm_per_source_unit': 1., 'reference_id': 'measured reference'})
                preview = await call('symmetry_repair_propose', {'project_id': project, 'asset_id': scan['asset_id'],
                    'mode': 'MIRROR_PLANE', 'expected_revision': calibration['revision'],
                    'plane_point': [0, 0, 0], 'plane_normal': [1, 0, 0]})
                assert preview['mesh_review']['status'] == 'REVIEW_REQUIRED'
                built = await call('scan_cleaning_confirm', {'project_id': project, 'workflow_id': preview['workflow_id'],
                    'expected_revision': preview['revision'], 'confirmed': True,
                    'mesh_mask_sha256': preview['mesh_review']['mask_sha256'], "proposal_sha256": preview['proposal_sha256']})
                assert built['status'] == 'REVIEW_REQUIRED' and built['candidate_created']
                verified = await call('cad_validate', {'project_id': project, 'candidate_id': built['candidate_id']})
                assert verified['status'] == 'OPEN_SURFACE' and verified['brep_valid']
                assert built['step_path'] and built['unknown_regions']
    anyio.run(run)


def test_dense_mesh_preview_preserves_boundaries_and_reports_estimate(tmp_path, monkeypatch):
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    mesh = trimesh.creation.icosphere(subdivisions=6)
    mesh.update_faces(mesh.triangles_center[:, 0] > -.85)
    mesh.remove_unreferenced_vertices()
    path = tmp_path / 'dense.stl'
    mesh.export(path)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    calibration = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'measured reference')
    preview = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_PLANE', calibration['revision'],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    review = preview['mesh_review']
    assert review['status'] == 'REVIEW_REQUIRED'
    assert review['original_face_count'] == len(mesh.faces)
    assert review['after_preview']['remaining_face_count'] <= 25_000
    assert review['simplification_deviation']['kind'] == 'SAMPLED_ESTIMATE'
    assert review['simplification_deviation']['certified'] is False
    assert review['original_support_ratio'] >= .7
    assert review['mask_sha256']
    result = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], preview['revision'], True,
                                               mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['validation']['status'] == 'OPEN_SURFACE'
    assert result['simplification_deviation']['kind'] == 'SAMPLED_ESTIMATE'
    assert result['step_path']


def test_dense_mirror_export_over_stdio_mcp(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _, project, _, _, _ = _project_with_scans(tmp_path)
    mesh = trimesh.creation.icosphere(subdivisions=6)
    mesh.update_faces(mesh.triangles_center[:, 0] > -.85)
    mesh.remove_unreferenced_vertices()
    path = tmp_path / 'dense.stl'
    mesh.export(path)
    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                async def call(name, args):
                    result = await client.call_tool(name, args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                scan = await call('project_add_scan', {'project_id': project, 'input_path': str(path), 'expected_revision': 3})
                cal = await call('scan_set_scale', {'project_id': project, 'asset_id': scan['asset_id'],
                    'expected_revision': scan['revision'], 'scale_mm_per_source_unit': 1., 'reference_id': 'measured reference'})
                proposal = await call('symmetry_repair_propose', {'project_id': project, 'asset_id': scan['asset_id'],
                    'mode': 'MIRROR_PLANE', 'expected_revision': cal['revision'],
                    'plane_point': [0, 0, 0], 'plane_normal': [1, 0, 0]})
                review = proposal['mesh_review']
                assert review['status'] == 'REVIEW_REQUIRED'
                assert review['simplification_deviation']['kind'] == 'SAMPLED_ESTIMATE'
                candidate = await call('scan_cleaning_confirm', {'project_id': project, 'workflow_id': proposal['workflow_id'],
                    'expected_revision': proposal['revision'], 'confirmed': True, 'mesh_mask_sha256': review['mask_sha256'], "proposal_sha256": proposal['proposal_sha256']})
                assert candidate['status'] == 'REVIEW_REQUIRED' and candidate['step_path']
                checked = await call('cad_validate', {'project_id': project, 'candidate_id': candidate['candidate_id']})
                assert checked['status'] == 'OPEN_SURFACE' and checked['brep_valid']
    anyio.run(run)


def test_dense_uncalibrated_mirror_estimate_stays_in_source_units(tmp_path, monkeypatch):
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    mesh = trimesh.creation.icosphere(subdivisions=6)
    mesh.update_faces(mesh.triangles_center[:, 0] > -.85)
    mesh.remove_unreferenced_vertices()
    path = tmp_path / 'uncalibrated.stl'
    mesh.export(path)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    proposal = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_PLANE', scan['revision'],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    review = proposal['mesh_review']
    assert proposal['coordinate_space'] == 'SOURCE_UNITS'
    assert review['status'] == 'PREVIEW_ONLY'
    assert review['reason'] == 'CALIBRATION_REQUIRED'
    assert 'max_source_units' in review['simplification_deviation']
    assert 'max_mm' not in review['simplification_deviation']
    assert review['mask_sha256'] is None


def test_mirror_preview_refuses_reduction_that_changes_protected_geometry(tmp_path, monkeypatch):
    import scan2cad_recovery.scan_cleaning as cleaning
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    vertices = np.array([[1, 0, 0], [1, 1, 0], [1, 0, 1], [1, 3, 0], [1, 4, 0], [1, 3, 1]], float)
    path = tmp_path / 'partial.stl'
    trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [3, 4, 5]], process=False).export(path)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    cal = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'measured reference')
    def refuse(*args, **kwargs):
        raise ValueError('PROTECTED_FACES_CHANGED')
    monkeypatch.setattr(cleaning, 'prepare_reviewed_mesh', refuse)
    result = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_PLANE', cal['revision'],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert result['mesh_review'] == {'status': 'UNAVAILABLE', 'reason': 'PROTECTED_FACES_CHANGED'}
    assert result['candidate_created'] is False
