import hashlib

import numpy as np
import pytest
import trimesh

from scan2cad_recovery import mcp_server
from scan2cad_recovery import scan_cleaning
from scan2cad_recovery.general_reconstruction import HAS_OCP
from scan2cad_recovery.store import Store, ident, utc
pytestmark = pytest.mark.integration


def setup_project(tmp_path, monkeypatch):
    store = Store(tmp_path); project, asset, old = ident('project'), ident('asset'), ident('cad')
    fixture = trimesh.creation.box(extents=[2, 2, 2]); fixture.apply_translation([0, 0, -3])
    part = trimesh.creation.box(extents=[2, 3, 4]); part.apply_translation([0, 0, 3])
    raw = trimesh.util.concatenate((fixture, part)).export(file_type='stl')
    rel = f'raw/{asset}.stl'; digest = store.publish(project, rel, raw)
    old_rel = f'cad/{old}/model.step'; old_digest = store.publish(project, old_rel, b'previous candidate')
    with store.transaction() as c:
        c.execute('INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)', (project, 'test', 3, utc()))
        c.execute('INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)',
                  (asset, project, 'stl', rel, digest, 'scan.stl', utc()))
        c.execute('INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)',
                  (asset, project, 1., 'test reference', utc()))
        c.execute('INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)',
                  (ident('artifact'), project, old, 'model.step', old_rel, old_digest, utc()))
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path); monkeypatch.setattr(mcp_server, '_store_instance', None)
    return store, project, asset, (rel, digest, old_rel, old_digest, raw)


def test_manual_cut_resume_without_edits_reuses_review(tmp_path, monkeypatch):
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 0], [0, 0, 1], -1)
    saved_review = proposal['mesh_review']

    def unexpected_recompute(*args, **kwargs):
        pytest.fail('Reopening an unchanged proposal must reuse its source-bound review')

    monkeypatch.setattr(mcp_server, '_manual_fixture_mesh_review', unexpected_recompute)
    resumed = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], proposal['revision'])

    assert resumed['status'] == 'REVIEW_REQUIRED'
    assert resumed['revision'] == proposal['revision']
    assert resumed['mesh_review']['mask_sha256'] == saved_review['mask_sha256']
    assert resumed['after_preview'] == saved_review['after_preview']
    assert resumed['candidate_created'] is False

    with store.transaction() as c:
        c.execute('UPDATE calibrations SET scale=? WHERE project_id=? AND asset_id=?', (2., project, asset))
    changed_scale = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], proposal['revision'])
    assert changed_scale['status'] == 'NEEDS_REVIEW'
    assert changed_scale['reason'] == 'CALIBRATION_CHANGED'
    assert changed_scale['candidate_created'] is False


def test_manual_cut_reports_shared_mesh_preprocessing_backend_and_timing(tmp_path, monkeypatch):
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)

    proposal = mcp_server.manual_fixture_cut_propose(
        project, asset, 3, [0, 0, 0], [0, 0, 1], -1
    )

    preprocessing = proposal['mesh_review']['mesh_preprocessing']
    assert preprocessing['vertex_deduplication_backend'] in {'cpu', 'cuda', 'pymeshlab'}
    assert preprocessing['vertex_deduplication_seconds'] >= 0
    assert proposal['candidate_created'] is False


def test_manual_cut_backend_is_reported_over_real_mcp_stdio(tmp_path, monkeypatch):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _, project, asset, _ = setup_project(tmp_path, monkeypatch)

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)],
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                response = await session.call_tool('manual_fixture_cut_propose', {
                    'project_id': project,
                    'asset_id': asset,
                    'expected_revision': 3,
                    'point': [0, 0, 0],
                    'normal': [0, 0, 1],
                    'removed_side': -1,
                })
                assert not response.isError
                result = json.loads(response.content[0].text)
                preprocessing = result['mesh_review']['mesh_preprocessing']
                assert preprocessing['vertex_deduplication_backend'] in {
                    'cpu', 'cuda', 'pymeshlab',
                }
                assert preprocessing['vertex_deduplication_seconds'] >= 0
                assert result['candidate_created'] is False

    anyio.run(run)


def test_manual_cut_preserves_exact_geometry_when_simplification_exceeds_limit(
    tmp_path, monkeypatch
):
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    deviation = {
        'kind': 'SAMPLED_ESTIMATE',
        'max_mm': 0.8,
        'allowed_deviation_mm': 0.2,
        'within_limit': False,
        'certified': False,
    }

    def over_budget(vertices, faces, **_kwargs):
        error = ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
        error.best_effort = {
            'vertices': np.asarray(vertices),
            'faces': np.asarray(faces),
            'deviation': deviation,
        }
        raise error

    monkeypatch.setattr(scan_cleaning, 'prepare_reviewed_mesh', over_budget)
    proposal = mcp_server.manual_fixture_cut_propose(
        project, asset, 3, [0, 0, 0], [0, 0, 1], -1
    )

    assert proposal['status'] == 'REVIEW_REQUIRED'
    review = proposal['mesh_review']
    assert review['remaining_geometry_preserved'] is True
    assert review['simplification_face_budget']['strategy'] == 'SOURCE_PRESERVED'
    assert review['simplification_fallback']['reason'] == 'SIMPLIFICATION_DEVIATION_TOO_HIGH'
    assert review['simplification_fallback']['deviation']['within_limit'] is False
    assert review['after_preview']
    assert review['after_preview']['deviation'] is None
    assert proposal['candidate_created'] is False
    if HAS_OCP:
        built = mcp_server.scan_cleaning_confirm(
            project,
            proposal['workflow_id'],
            proposal['revision'],
            True,
            mesh_mask_sha256=review['mask_sha256'], proposal_sha256=proposal['proposal_sha256'],
        )
        assert built['candidate_created'] is True
        assert built['validation']['status'] == 'VALID'
        assert built['step_path']


def test_manual_cut_raises_face_budget_before_rejecting_reduction(tmp_path, monkeypatch):
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    fixture = trimesh.creation.box(extents=[2, 2, 2])
    fixture.apply_translation([0, 0, -3])
    part = trimesh.creation.icosphere(subdivisions=6, radius=1.5)
    part.apply_translation([0, 0, 3])
    raw = trimesh.util.concatenate((fixture, part)).export(file_type='stl')
    rel = f'raw/{ident("asset")}.stl'
    digest = store.publish(project, rel, raw)
    with store.transaction() as c:
        c.execute('UPDATE assets SET relative_path=?, sha256=? WHERE project_id=? AND id=?',
                  (rel, digest, project, asset))

    budgets = []
    received = []

    def needs_more_detail(vertices, faces, *, max_faces=25_000, **_kwargs):
        budgets.append(max_faces)
        received.append((vertices, faces))
        if max_faces < len(faces):
            error = ValueError('SIMPLIFICATION_DEVIATION_TOO_HIGH')
            error.best_effort = {
                'vertices': np.asarray(vertices),
                'faces': np.asarray(faces),
                'deviation': {
                    'kind': 'SAMPLED_ESTIMATE', 'max_mm': 0.8,
                    'allowed_deviation_mm': 0.2, 'within_limit': False,
                    'certified': False,
                },
            }
            raise error
        return {'vertices': np.asarray(vertices), 'faces': np.asarray(faces),
                'deviation': None}

    monkeypatch.setattr(scan_cleaning, 'prepare_reviewed_mesh', needs_more_detail)
    proposal = mcp_server.manual_fixture_cut_propose(
        project, asset, 3, [0, 0, 0], [0, 0, 1], -1
    )

    assert proposal['status'] == 'REVIEW_REQUIRED', proposal
    assert len(budgets) == 2
    assert budgets[0] < budgets[1]
    assert budgets[1] == proposal['mesh_review']['after_preview']['remaining_face_count']
    assert received[0][0] is received[1][0]
    assert received[0][1] is received[1][1]
    assert proposal['mesh_review']['simplification_face_budget']['refinements'] == 1
    assert proposal['candidate_created'] is False


def test_manual_cut_preserves_dense_reviewed_mesh_when_reduction_cap_would_lose_detail(
    tmp_path, monkeypatch
):
    from scan2cad_recovery import general_reconstruction

    store, project, asset, original = setup_project(tmp_path, monkeypatch)
    monkeypatch.setattr(general_reconstruction, '_OPEN_SURFACE_CANDIDATE_FACE_LIMIT', 8)

    proposal = mcp_server.manual_fixture_cut_propose(
        project, asset, 3, [0, 0, 0], [0, 0, 1], -1
    )

    assert proposal['status'] == 'REVIEW_REQUIRED', proposal
    assert proposal['candidate_created'] is False
    review = proposal['mesh_review']
    assert review['after_preview']['removed_face_count'] == 12
    assert review['after_preview']['remaining_face_count'] == 12
    assert review['after_preview']['deviation'] is None
    assert review['simplification_face_budget']['strategy'] == 'SOURCE_PRESERVED'
    assert review['simplification_face_budget']['used'] == 12
    assert review['simplification_face_budget']['maximum'] == 8
    assert review['unknown_regions']
    if HAS_OCP:
        built = mcp_server.scan_cleaning_confirm(
            project,
            proposal['workflow_id'],
            proposal['revision'],
            True,
            mesh_mask_sha256=review['mask_sha256'], proposal_sha256=proposal['proposal_sha256'],
        )
        assert built['candidate_created'] is True
        assert built['validation']['status'] == 'VALID'
        assert built['step_path']
    assert store.read_checked(project, original[0], original[1]) == original[4]
    assert store.read_checked(project, original[2], original[3]) == b'previous candidate'


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_manual_cut_preview_resume_confirm_and_preserve_candidates(tmp_path, monkeypatch):
    store, project, asset, original = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 0], [0, 0, 1], -1)
    assert proposal['status'] == 'REVIEW_REQUIRED'
    assert proposal['mesh_review']['removed_face_count'] == 12
    assert proposal['unknown_regions'] and proposal['candidate_created'] is False
    assert proposal['mesh_review']['after_preview']
    rejected = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], False, proposal_sha256=proposal['proposal_sha256'])
    assert rejected['status'] == 'NEEDS_CONFIRMATION'
    changed = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], proposal['revision'],
                                               plane_point=[0, 0, .1])
    assert changed['revision'] == proposal['revision'] + 1
    assert changed['mesh_review']['mask_sha256'] != proposal['mesh_review']['mask_sha256']
    stale = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], changed['revision'], True,
        mesh_mask_sha256=proposal['mesh_review']['mask_sha256'], proposal_sha256=changed['proposal_sha256'])
    assert stale['reason'] == 'MESH_REVIEW_MISMATCH' and stale['candidate_created'] is False
    built = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], changed['revision'], True,
        mesh_mask_sha256=changed['mesh_review']['mask_sha256'], proposal_sha256=changed['proposal_sha256'])
    assert built['validation']['status'] == 'VALID'
    assert built['step_path'] and built['candidate_created'] is True
    assert store.read_checked(project, original[0], original[1]) == original[4]
    assert store.read_checked(project, original[2], original[3]) == b'previous candidate'


def test_manual_cut_all_faces_never_creates_candidate(tmp_path, monkeypatch):
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 100], [0, 0, 1], -1)
    assert proposal['status'] == 'NEEDS_CLARIFICATION'
    assert proposal['reason'] == 'CUT_REMOVES_ALL_FACES'
    assert proposal['candidate_created'] is False


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_manual_region_brush_review_resume_confirm_preserves_source_and_candidates(tmp_path, monkeypatch):
    store, project, asset, original = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_region_propose(project, asset, 3,
        [{'center': [0, 0, -3], 'radius': 3.0}],
        [{'center': [0, 0, 3], 'radius': 2.0}])
    assert proposal['status'] == 'REVIEW_REQUIRED'
    assert proposal['candidate_created'] is False
    assert proposal['mesh_review']['simplification_face_budget']['used'] == 12
    assert proposal['unknown_regions']
    assert proposal['mesh_review']['removed_face_count'] == 12
    assert proposal['mesh_review']['mask_sha256']
    assert proposal['coordinate_frame_id'] == 'SCAN_CALIBRATED'
    wrong_frame = mcp_server._manual_fixture_region_propose_impl(
        store, project, asset, proposal['revision'],
        [{'center': [0, 0, -3], 'radius': 3.0}], coordinate_frame_id='PART_LOCAL')
    assert wrong_frame['reason'] == 'MANUAL_REGION_FRAME_REQUIRED'
    stale_source = mcp_server._manual_fixture_region_propose_impl(
        store, project, asset, proposal['revision'],
        [{'center': [0, 0, -3], 'radius': 3.0}], source_sha256='0' * 64)
    assert stale_source['status'] == 'STALE_SOURCE'

    stale = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True,
        mesh_mask_sha256='0' * 64, proposal_sha256=proposal['proposal_sha256'])
    assert stale['status'] == 'NEEDS_REVIEW'
    assert stale['candidate_created'] is False

    changed = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], proposal['revision'],
        remove_strokes=[{'center': [0, 0, -3.1], 'radius': 3.1}],
        keep_strokes=[{'center': [0, 0, 3], 'radius': 2.0}])
    assert changed['revision'] == proposal['revision'] + 1
    assert changed['mesh_review']['mask_sha256'] != proposal['mesh_review']['mask_sha256']

    built = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], changed['revision'], True,
        mesh_mask_sha256=changed['mesh_review']['mask_sha256'], proposal_sha256=changed['proposal_sha256'])
    assert built['validation']['status'] == 'VALID'
    assert built['step_path'] and built['candidate_created'] is True
    assert store.read_checked(project, original[0], original[1]) == original[4]
    assert store.read_checked(project, original[2], original[3]) == b'previous candidate'


def test_manual_cut_preview_shows_dense_bounded_surface_sample(tmp_path, monkeypatch):
    _, project, _, _ = setup_project(tmp_path, monkeypatch)
    lower = trimesh.creation.icosphere(subdivisions=3, radius=1.)
    lower.apply_translation([0, 0, -3])
    upper = trimesh.creation.icosphere(subdivisions=3, radius=1.)
    upper.apply_translation([0, 0, 3])
    source = tmp_path / 'dense.stl'
    trimesh.util.concatenate([lower, upper]).export(source)
    scan = mcp_server.project_add_scan(project, str(source), 3)
    cal = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'scanner units')
    review = mcp_server._manual_fixture_cut_propose_impl(
        mcp_server.get_store(), project, scan['asset_id'], cal['revision'],
        [0, 0, 0], [0, 0, 1], -1)['mesh_review']
    assert review['status'] == 'REVIEW_REQUIRED'
    assert len(review['removed_preview']) >= 512
    assert len(review['removed_preview']) <= 2048
    assert len(review['after_preview']['display_points']) >= 512
    assert len(review['after_preview']['display_points']) <= 2048


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_manual_cut_keeps_a_hidden_surface_open_and_marked_unknown(tmp_path, monkeypatch):
    import cadquery as cq
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 2], [0, 0, 1], -1)
    assert proposal['mesh_review']['after_preview']['new_boundary_edge_count'] > 0
    result = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True,
        mesh_mask_sha256=proposal['mesh_review']['mask_sha256'], proposal_sha256=proposal['proposal_sha256'])
    assert result['validation']['status'] == 'OPEN_SURFACE'
    assert result['unknown_regions'] and result['step_path']
    assert len(cq.importers.importStep(result['step_path']).val().Solids()) == 0


def test_manual_cut_invalidated_when_calibration_changes(tmp_path, monkeypatch):
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 0], [0, 0, 1], -1)
    with store.transaction() as c:
        c.execute('UPDATE calibrations SET scale=? WHERE project_id=? AND asset_id=?', (2., project, asset))
        revision = store.bump(c, project, proposal['revision'])
    resumed = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], revision)
    assert resumed['reason'] == 'CALIBRATION_CHANGED'
    refused = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], revision, True,
        mesh_mask_sha256=proposal['mesh_review']['mask_sha256'], proposal_sha256=proposal['proposal_sha256'])
    assert refused['status'] == 'PROPOSAL_HASH_MISMATCH' and refused['candidate_created'] is False


def test_manual_cut_exclusion_reduces_selected_faces(tmp_path, monkeypatch):
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 0], [0, 0, 1], -1)
    updated = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], proposal['revision'],
        excluded_regions=[{'center': [0., 0., -4.], 'radius': 2.}])
    assert updated['mesh_review']['protected_face_count'] > 0
    assert updated['mesh_review']['removed_face_count'] < proposal['mesh_review']['removed_face_count']


def test_automatic_manual_cut_suggestion_is_read_only(tmp_path, monkeypatch):
    import numpy as np
    from scan2cad_recovery.importers import write_binary_ply
    store, project, _, _ = setup_project(tmp_path, monkeypatch)
    rng = np.random.default_rng(5)
    body = np.column_stack((rng.uniform(-5, 5, 6000), rng.uniform(-30, 50, 6000), rng.uniform(-1, 1, 6000)))
    stand = np.column_stack((rng.uniform(-6, 6, 2000), rng.uniform(-45, -30, 2000), rng.uniform(-6, 6, 2000)))
    path = tmp_path / 'auto.ply'; write_binary_ply(path, np.vstack((body, stand)))
    added = mcp_server.project_add_scan(project, str(path), 3)
    calibrated = mcp_server.scan_set_scale(project, added['asset_id'], added['revision'], 1., 'physical reference')
    result = mcp_server.manual_fixture_cut_suggest(project, added['asset_id'], calibrated['revision'])
    assert result['status'] == 'REVIEW_REQUIRED' and result['candidate_created'] is False
    with store.connect() as c:
        assert c.execute('SELECT revision FROM projects WHERE id=?', (project,)).fetchone()[0] == calibrated['revision']
        assert c.execute('SELECT COUNT(*) FROM workflows WHERE project_id=?', (project,)).fetchone()[0] == 0


def test_manual_cut_http_auth_and_revision(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    token = 'manual-cut-test-' + 'x' * 32
    url = f'/api/v1/projects/{project}/scan-cleaning/manual-cut/propose'
    body = {'asset_id': asset, 'expected_revision': 3, 'point': [0, 0, 0],
            'normal': [0, 0, 1], 'removed_side': -1}
    with TestClient(create_app(tmp_path, token=token), base_url='http://127.0.0.1') as client:
        assert client.post(url, json=body).status_code == 401
        headers = {'Authorization': f'Bearer {token}'}
        assert client.post(url, json={**body, 'expected_revision': 2}, headers=headers).status_code == 409
        invalid = client.post(url, json={**body, 'margin': None}, headers=headers)
        assert invalid.status_code == 200 and invalid.json()['reason'] == 'CUT_PLANE_INVALID'
        response = client.post(url, json=body, headers=headers)
        assert response.status_code == 200 and response.json()['mesh_review']['removed_face_count'] == 12
    with store.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM workflows WHERE project_id=?', (project,)).fetchone()[0] == 1


def test_manual_region_http_requires_explicit_calibrated_frame(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    token = 'manual-region-frame-' + 'x' * 32
    url = f'/api/v1/projects/{project}/scan-cleaning/manual-region/propose'
    body = {
        'asset_id': asset,
        'expected_revision': 3,
        'remove_strokes': [{'center': [0, 0, -3], 'radius': 3.0}],
    }
    with TestClient(create_app(tmp_path, token=token), base_url='http://127.0.0.1') as client:
        headers = {'Authorization': f'Bearer {token}'}
        missing = client.post(url, json=body, headers=headers)
        wrong = client.post(url, json={**body, 'coordinate_frame_id': 'PART_LOCAL'}, headers=headers)
        missing_hash = client.post(url, json={**body, 'coordinate_frame_id': 'SCAN_CALIBRATED'}, headers=headers)
        stale_hash = client.post(url, json={**body, 'coordinate_frame_id': 'SCAN_CALIBRATED', 'source_sha256': '0' * 64}, headers=headers)
    assert missing.status_code == 422
    assert missing.json()['detail']['code'] == 'MANUAL_REGION_FRAME_REQUIRED'
    assert wrong.status_code == 422
    assert wrong.json()['detail']['code'] == 'MANUAL_REGION_FRAME_REQUIRED'
    assert missing_hash.status_code == 422
    assert missing_hash.json()['detail']['code'] == 'MANUAL_REGION_SOURCE_HASH_REQUIRED'
    assert stale_hash.status_code == 200
    assert stale_hash.json()['status'] == 'STALE_SOURCE'


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_manual_cut_over_fresh_stdio_mcp(tmp_path, monkeypatch):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    async def run():
        params = StdioServerParameters(command=sys.executable, args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                proposal = await client.call_tool('manual_fixture_cut_propose', {'project_id': project, 'asset_id': asset,
                    'expected_revision': 3, 'point': [0, 0, 0], 'normal': [0, 0, 1], 'removed_side': -1})
                assert not proposal.isError
                result = json.loads(proposal.content[0].text)
                assert result['mesh_review']['removed_face_count'] == 12
                revised = await client.call_tool('scan_cleaning_resume', {'project_id': project,
                    'workflow_id': result['workflow_id'], 'expected_revision': result['revision'], 'plane_point': [0, 0, .1]})
                assert not revised.isError
                updated = json.loads(revised.content[0].text)
                assert updated['revision'] == result['revision'] + 1
                built = await client.call_tool('scan_cleaning_confirm', {'project_id': project,
                    'workflow_id': result['workflow_id'], 'expected_revision': updated['revision'], 'confirmed': True,
                    'mesh_mask_sha256': updated['mesh_review']['mask_sha256'],
                    'proposal_sha256': updated['proposal_sha256']})
                assert not built.isError
                output = json.loads(built.content[0].text)
                assert output['validation']['status'] == 'VALID' and output['step_path']
    anyio.run(run)
