import hashlib
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery import mcp_server
from scan2cad_recovery.importers import ScanError, write_binary_ply
from scan2cad_recovery.store import Store, ident, utc
pytestmark = pytest.mark.integration


def _project_with_scans(root: Path, fixture_unit_scale=1.0):
    store = Store(root)
    project_id = ident("project")
    part_id, fixture_id = ident("asset"), ident("asset")
    fixture = np.array([[x, y, z] for x in (-1., 1.) for y in (-1., 1.)
                        for z in np.linspace(0, 1, 9)])
    part = np.array([[x, y, z] for x in (-.4, .4) for y in (-.4, .4)
                     for z in np.linspace(0, 1, 15)])
    scans = {part_id: np.vstack((fixture, part)), fixture_id: fixture / fixture_unit_scale}
    with store.transaction() as c:
        c.execute("INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                  (project_id, "test", 3, utc()))
        for asset_id, points in scans.items():
            relative = f"raw/{asset_id}.ply"
            raw_path = store.path(project_id, relative)
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            write_binary_ply(raw_path, points)
            blob = raw_path.read_bytes()
            digest = hashlib.sha256(blob).hexdigest()
            c.execute("INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                      "VALUES(?,?,?,?,?,?,?)",
                      (asset_id, project_id, "ply", relative, digest, asset_id + ".ply", utc()))
            c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) "
                      "VALUES(?,?,?,?,?)", (asset_id, project_id,
                                            fixture_unit_scale if asset_id == fixture_id else 1.0,
                                            "Test physical reference", utc()))
    return store, project_id, part_id, fixture_id, scans


def test_mcp_fixture_proposal_converts_different_confirmed_units(tmp_path, monkeypatch):
    store, project_id, part_id, fixture_id, scans = _project_with_scans(tmp_path, fixture_unit_scale=10.0)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    result = mcp_server.fixture_removal_propose(project_id, part_id, fixture_id, 3)
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['removed_count'] == len(scans[fixture_id])
    assert result['coordinate_space'] == 'MM'
    assert result['registration']['scale_applied'] is False


@pytest.mark.parametrize('flow,which', [('fixture','part'),('fixture','fixture'),('symmetry','part')])
def test_cleaning_rejects_changed_source_without_saving_workflow(tmp_path, monkeypatch, flow, which):
    store, project, part, fixture, scans = _project_with_scans(tmp_path)
    asset_id = part if which == 'part' else fixture
    with store.connect() as c:
        asset = store.row(c, 'assets', asset_id, project)
        path = store.path(project, asset['relative_path'])
    write_binary_ply(path, scans[asset_id] + np.array([12., 0., 0.]))
    monkeypatch.setattr(mcp_server, '_store_instance', store)
    if flow == 'fixture':
        result = mcp_server.fixture_removal_propose(project, part, fixture, 3)
    else:
        result = mcp_server.symmetry_repair_propose(project, part, 'MIRROR_PLANE', 3)
    assert result['status'] == 'INTEGRITY_ERROR'
    assert result['reason'] == 'REFERENCED_FILE_HASH_MISMATCH'
    assert 'Nahrajte původní soubor znovu' in result['question']
    with store.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM workflows WHERE project_id=?',(project,)).fetchone()[0] == 0
        assert c.execute('SELECT revision FROM projects WHERE id=?',(project,)).fetchone()[0] == 3


def test_cleaning_reads_verified_snapshot_when_source_changes(tmp_path, monkeypatch):
    from scan2cad_recovery import importers
    store, project, part, _, scans = _project_with_scans(tmp_path)
    with store.connect() as c:
        asset = store.row(c, 'assets', part, project)
        source = store.path(project, asset['relative_path'])
    expected = source.read_bytes()
    load = importers.load_scan
    def change_source_then_load(path, kind):
        source.write_bytes(b'changed after verification')
        assert path.read_bytes() == expected
        return load(path, kind)
    monkeypatch.setattr(importers, 'load_scan', change_source_then_load)
    _, scale, points = mcp_server._cleaning_asset(store, project, part)
    assert scale == 1.
    assert np.allclose(points, scans[part])


def test_cleaning_http_explains_changed_source(tmp_path):
    store, project, part, fixture, scans = _project_with_scans(tmp_path)
    with store.connect() as c:
        asset = store.row(c, 'assets', part, project)
        source = store.path(project, asset['relative_path'])
    write_binary_ply(source, scans[part] + np.array([1., 0., 0.]))
    token = 'integrity-' + 'x' * 40
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        result = client.post(f'/api/v1/projects/{project}/scan-cleaning/fixture/propose',
            json={'part_asset_id':part,'fixture_asset_id':fixture,'expected_revision':3},
            headers={'Authorization':f'Bearer {token}'}).json()
    assert result['status'] == 'INTEGRITY_ERROR'
    assert 'Nahrajte původní soubor znovu' in result['question']
    assert result['candidate_created'] is False


def test_confirmation_rejects_source_changed_after_review(tmp_path, monkeypatch):
    store, project, part, fixture, scans = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', store)
    proposal = mcp_server.fixture_removal_propose(project, part, fixture, 3)
    assert proposal['status'] == 'REVIEW_REQUIRED'
    with store.connect() as c:
        asset = store.row(c, 'assets', fixture, project)
        source = store.path(project, asset['relative_path'])
    write_binary_ply(source, scans[fixture] + np.array([2., 0., 0.]))
    result = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True, proposal_sha256=proposal['proposal_sha256'])
    assert result['status'] == 'INTEGRITY_ERROR'
    assert result['candidate_created'] is False
    with store.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM artifacts WHERE project_id=?',(project,)).fetchone()[0] == 0
        assert c.execute('SELECT revision FROM projects WHERE id=?',(project,)).fetchone()[0] == proposal['revision']


def test_cleaning_integrity_over_real_mcp_stdio(tmp_path):
    import anyio, json, sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    store, project, part, fixture, scans = _project_with_scans(tmp_path)
    with store.connect() as c:
        asset = store.row(c, 'assets', part, project)
        source = store.path(project, asset['relative_path'])
    write_binary_ply(source, scans[part] + np.array([2., 0., 0.]))
    async def run():
        params = StdioServerParameters(command=sys.executable, args=[
            '-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                response = await session.call_tool('fixture_removal_propose', {
                    'project_id':project,'part_asset_id':part,'fixture_asset_id':fixture,'expected_revision':3})
                assert not response.isError
                result = json.loads(response.content[0].text)
                assert result['status'] == 'INTEGRITY_ERROR'
                assert result['candidate_created'] is False
                assert 'Nahrajte původní soubor znovu' in result['question']
    anyio.run(run)


def test_fixture_and_resume_http_reject_stale_project_revision(tmp_path):
    store, project, part, fixture, _ = _project_with_scans(tmp_path)
    token = 'fixture-test-' + 'x' * 40
    headers = {'Authorization': f'Bearer {token}'}
    base = f'/api/v1/projects/{project}/scan-cleaning'
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        body = {'part_asset_id': part, 'fixture_asset_id': fixture, 'expected_revision': 2}
        assert client.post(base + '/fixture/propose', json=body, headers=headers).status_code == 409
        with store.connect() as c:
            assert c.execute('SELECT COUNT(*) FROM workflows WHERE project_id=?', (project,)).fetchone()[0] == 0
        response = client.post(base + '/fixture/propose', json={**body, 'expected_revision': 3}, headers=headers)
        assert response.status_code == 200
        proposal = response.json()
        resume = f"{base}/{proposal['workflow_id']}/resume"
        assert client.post(resume, json={'expected_revision': 3}, headers=headers).status_code == 409
        with store.connect() as c:
            assert c.execute('SELECT revision FROM projects WHERE id=?', (project,)).fetchone()[0] == proposal['revision']


@pytest.mark.parametrize('during_resume', [False, True])
def test_fixture_rejects_revision_changed_during_geometry_analysis(tmp_path, monkeypatch, during_resume):
    import scan2cad_recovery.scan_cleaning as cleaning
    store, project, part, fixture, _ = _project_with_scans(tmp_path)
    token = 'fixture-race-' + 'x' * 40
    headers = {'Authorization': f'Bearer {token}'}
    base = f'/api/v1/projects/{project}/scan-cleaning'
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        body = {'part_asset_id': part, 'fixture_asset_id': fixture, 'expected_revision': 3}
        if during_resume:
            first = client.post(base + '/fixture/propose', json=body, headers=headers).json()
            url = f"{base}/{first['workflow_id']}/resume"
            expected = first['revision']
            request = {'expected_revision': expected}
        else:
            url, expected, request = base + '/fixture/propose', 3, body
        original = cleaning.propose_fixture_removal
        def concurrent_change(*args, **kwargs):
            result = original(*args, **kwargs)
            with store.transaction() as c:
                store.bump(c, project, expected)
            return result
        monkeypatch.setattr(cleaning, 'propose_fixture_removal', concurrent_change)
        response = client.post(url, json=request, headers=headers)
        assert response.status_code == 409
        with store.connect() as c:
            assert c.execute('SELECT revision FROM projects WHERE id=?', (project,)).fetchone()[0] == expected + 1
            assert c.execute('SELECT COUNT(*) FROM workflows WHERE project_id=?', (project,)).fetchone()[0] == int(during_resume)


def test_fixture_revision_conflicts_over_stdio_mcp(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    _, project, part, fixture, _ = _project_with_scans(tmp_path)
    async def run():
        params = StdioServerParameters(command=sys.executable, args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                body = {'project_id': project, 'part_asset_id': part, 'fixture_asset_id': fixture, 'expected_revision': 2}
                stale = await client.call_tool('fixture_removal_propose', body)
                assert stale.isError
                body['expected_revision'] = 3
                result = await client.call_tool('fixture_removal_propose', body)
                assert not result.isError
                proposal = json.loads(result.content[0].text)
                stale_resume = await client.call_tool('scan_cleaning_resume',
                    {'project_id': project, 'workflow_id': proposal['workflow_id'], 'expected_revision': 3})
                assert stale_resume.isError
    anyio.run(run)


def test_manual_fixture_cut_review_and_status_over_stdio_mcp(tmp_path, monkeypatch):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from scan2cad_recovery.general_reconstruction import HAS_OCP
    if not HAS_OCP:
        pytest.skip('OpenCASCADE required for mesh preview')
    from test_manual_fixture_flow import setup_project
    _, project, asset, original = setup_project(tmp_path, monkeypatch)

    async def run():
        params = StdioServerParameters(command=sys.executable,
            args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                available = {item.name for item in (await client.list_tools()).tools}
                assert {'manual_fixture_cut_suggest', 'manual_fixture_cut_propose',
                        'manual_fixture_region_propose',
                        'scan_cleaning_status', 'scan_cleaning_confirm'} <= available
                response = await client.call_tool('manual_fixture_cut_propose', {
                    'project_id': project, 'asset_id': asset, 'expected_revision': 3,
                    'point': [0, 0, 0], 'normal': [0, 0, 1],
                    'removed_side': -1, 'margin': 0.0,
                })
                assert not response.isError
                proposal = json.loads(response.content[0].text)
                assert proposal['status'] == 'REVIEW_REQUIRED'
                assert proposal['candidate_created'] is False
                assert proposal['unknown_regions']
                status_response = await client.call_tool('scan_cleaning_status', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                })
                assert not status_response.isError
                status = json.loads(status_response.content[0].text)
                assert status['proposal']['kind'] == 'MANUAL_FIXTURE_CUT'
                assert status['proposal']['mesh_review']['removed_face_count'] > 0
                region_response = await client.call_tool('manual_fixture_region_propose', {
                    'project_id': project, 'asset_id': asset, 'expected_revision': proposal['revision'],
                    'remove_strokes': [{'center': [0, 0, -3], 'radius': 3.0}],
                    'keep_strokes': [{'center': [0, 0, 3], 'radius': 2.0}],
                })
                assert not region_response.isError
                region = json.loads(region_response.content[0].text)
                assert region['status'] == 'REVIEW_REQUIRED'
                assert region['candidate_created'] is False
                resumed_response = await client.call_tool('scan_cleaning_resume', {
                    'project_id': project, 'workflow_id': region['workflow_id'],
                    'expected_revision': region['revision'],
                    'remove_strokes': [{'center': [0, 0, -3.1], 'radius': 3.1}],
                    'keep_strokes': [{'center': [0, 0, 3], 'radius': 2.0}],
                })
                assert not resumed_response.isError
                resumed = json.loads(resumed_response.content[0].text)
                assert resumed['revision'] == region['revision'] + 1
                confirm_response = await client.call_tool('scan_cleaning_confirm', {
                    'project_id': project, 'workflow_id': region['workflow_id'],
                    'expected_revision': resumed['revision'], 'confirmed': True,
                    'proposal_sha256': resumed['proposal_sha256'],
                    'mesh_mask_sha256': resumed['mesh_review']['mask_sha256'],
                })
                assert not confirm_response.isError
                confirmed = json.loads(confirm_response.content[0].text)
                assert confirmed['validation']['status'] == 'VALID'
                assert confirmed['step_path'] and confirmed['candidate_created'] is True
    anyio.run(run)
    with mcp_server.get_store().connect() as connection:
        assert connection.execute('SELECT revision FROM projects WHERE id=?', (project,)).fetchone()[0] == 7
        assert connection.execute('SELECT sha256 FROM assets WHERE id=?', (asset,)).fetchone()[0] == original[1]
        assert connection.execute("SELECT COUNT(*) FROM artifacts WHERE project_id=? AND kind='model.step'",
                                  (project,)).fetchone()[0] == 2


def test_fixture_confirm_propagates_revision_conflict_during_build(tmp_path, monkeypatch):
    from scan2cad_recovery.store import Conflict
    store, project, part, fixture, _ = _project_with_scans(tmp_path)
    token = 'fixture-confirm-race-' + 'x' * 40
    headers = {'Authorization': f'Bearer {token}'}
    base = f'/api/v1/projects/{project}/scan-cleaning'
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        proposal = client.post(base + '/fixture/propose', headers=headers,
            json={'part_asset_id': part, 'fixture_asset_id': fixture, 'expected_revision': 3}).json()
        def revision_conflict(*args, **kwargs):
            raise Conflict('REVISION_CONFLICT')
        monkeypatch.setattr(mcp_server, '_build_reviewed_fixture_mesh_candidate', revision_conflict)
        response = client.post(f"{base}/{proposal['workflow_id']}/confirm", headers=headers,
            json={'expected_revision': proposal['revision'], 'confirmed': True,
                  'proposal_sha256': proposal['proposal_sha256'], 'mesh_mask_sha256': 'reviewed'})
        assert response.status_code == 409
        with store.connect() as c:
            assert c.execute('SELECT COUNT(*) FROM artifacts WHERE project_id=?', (project,)).fetchone()[0] == 0


def test_fixture_protected_region_survives_resume_and_confirmation(tmp_path, monkeypatch):
    import scan2cad_recovery.scan_cleaning as cleaning
    _, project, part, fixture, scans = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    first = mcp_server.fixture_removal_propose(project, part, fixture, 3)
    protected = {'center': [-1., -1., .5], 'radius': .6}
    revised = mcp_server.scan_cleaning_resume(project, first['workflow_id'], first['revision'],
                                              excluded_regions=[protected])
    assert revised['status'] == 'REVIEW_REQUIRED'
    assert revised['removed_count'] == first['removed_count'] - 9
    assert mcp_server.scan_cleaning_status(project, first['workflow_id'])['proposal']['excluded_regions'] == [protected]
    selected = []
    original_apply = cleaning.apply_fixture_removal
    def capture(points, proposal, selected_indices):
        selected.extend(selected_indices)
        return original_apply(points, proposal, selected_indices)
    monkeypatch.setattr(cleaning, 'apply_fixture_removal', capture)
    result = mcp_server.scan_cleaning_confirm(project, first['workflow_id'], revised['revision'], True, proposal_sha256=revised['proposal_sha256'])
    assert result['reason'] == 'SURFACE_TOPOLOGY_REQUIRED'
    protected_indices = {i for i, point in enumerate(scans[part])
                         if np.linalg.norm(point - np.asarray(protected['center'])) <= protected['radius']}
    assert selected and not protected_indices.intersection(selected)


def test_fixture_can_start_with_a_protected_region(tmp_path, monkeypatch):
    _, project, part, fixture, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    region = {'center': [-1., -1., .5], 'radius': .6}
    result = mcp_server.fixture_removal_propose(project, part, fixture, 3, excluded_regions=[region])
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['removed_count'] == 27 and result['protected_count'] == 9
    assert mcp_server.scan_cleaning_status(project, result['workflow_id'])['proposal']['excluded_regions'] == [region]


def test_fixture_rejects_invalid_protected_region_without_revision_change(tmp_path, monkeypatch):
    _, project, part, fixture, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    first = mcp_server.fixture_removal_propose(project, part, fixture, 3)
    result = mcp_server.scan_cleaning_resume(project, first['workflow_id'], first['revision'],
                                             excluded_regions=[{'center': [0, 0, 0], 'radius': -1}])
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert mcp_server.scan_cleaning_status(project, first['workflow_id'])['revision'] == first['revision']


def test_mcp_fixture_proposal_reports_mesh_evidence_without_applying_face_mask(tmp_path, monkeypatch):
    import trimesh
    import scan2cad_recovery.scan_cleaning as cleaning

    store, project_id, part_id, fixture_id, _ = _project_with_scans(tmp_path)
    part_mesh = trimesh.creation.box(extents=[2., 2., 2.])
    part_mesh.apply_translation([10., 0., 0.])
    fixture_mesh = trimesh.creation.box(extents=[2., 2., 2.])
    for asset_id, mesh in ((part_id, part_mesh), (fixture_id, fixture_mesh)):
        raw = mesh.export(file_type='stl')
        relative = f'raw/{asset_id}.stl'
        store.publish(project_id, relative, raw)
        with store.transaction() as c:
            c.execute('UPDATE assets SET kind=?,relative_path=?,sha256=? WHERE id=?',
                      ('stl', relative, hashlib.sha256(raw).hexdigest(), asset_id))
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    monkeypatch.setattr(cleaning, 'propose_fixture_removal', lambda *_a, **_k: {
        'status': 'REVIEW_REQUIRED', 'removed_indices': [0], 'removed_points': [[9., 0., 0.]],
        'registration': {'transform': {'rotation': np.eye(3).tolist(), 'translation': [10., 0., 0.]}},
        'candidate_created': False, 'unknown_regions': []})
    result = mcp_server.fixture_removal_propose(project_id, part_id, fixture_id, 3)
    assert result['mesh_review']['status'] == 'REVIEW_ONLY'
    assert result['mesh_review']['proposed_face_count'] == 12
    assert result['mesh_review']['face_mask_applied'] is False
    saved = mcp_server.scan_cleaning_status(project_id, result['workflow_id'])
    assert saved['proposal']['mesh_review'] == result['mesh_review']


def test_mcp_fixture_proposal_resume_confirm_and_candidate_history(tmp_path, monkeypatch):
    store, project_id, part_id, fixture_id, scans = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    previous = ident("cad")
    previous_step = f"cad/{previous}/model.step"
    store.publish(project_id, previous_step, b"previous candidate")
    with store.transaction() as c:
        c.execute("INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                  "VALUES(?,?,?,?,?,?,?)",
                  (ident("artifact"), project_id, previous, "model.step", previous_step,
                   hashlib.sha256(b"previous candidate").hexdigest(), utc()))

    before = store.read_checked(project_id, f"raw/{part_id}.ply",
                                hashlib.sha256(store.path(project_id, f"raw/{part_id}.ply").read_bytes()).hexdigest())
    proposal = mcp_server.fixture_removal_propose(project_id, part_id, fixture_id, 3)
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["kind"] == "FIXTURE_REMOVAL"
    assert proposal["coordinate_space"] == "MM"
    assert proposal["calibration_status"] == "CONFIRMED"
    assert proposal["removed_count"] == len(scans[fixture_id])
    assert proposal["unknown_regions"]
    status = mcp_server.scan_cleaning_status(project_id, proposal["workflow_id"])
    assert status["status"] == "REVIEW_REQUIRED"
    assert status["proposal"]["coordinate_space"] == "MM"
    assert status["revision"] == proposal["revision"]

    class FakeEngine:
        def process_and_reconstruct(self, source, output, *, scale_mm, enable_design_intent):
            output.mkdir(parents=True)
            (output / "model.step").write_bytes(b"new valid STEP test fixture")
            (output / "model.cad.json").write_text("{}")
            (output / "validation.json").write_text("{}")
            return {"metrology": {"calibrated": False}, "primitives": []}

    monkeypatch.setattr(mcp_server, "_new_smart_gpu_engine", FakeEngine)
    monkeypatch.setattr(mcp_server, "_validate_cleaning_candidate",
                        lambda *_: {"status": "VALID", "solid_count": 1})
    built = mcp_server.scan_cleaning_confirm(
        project_id, proposal["workflow_id"], proposal["revision"], True, proposal_sha256=proposal['proposal_sha256'],
    )
    assert built["status"] == "NEEDS_CLARIFICATION"
    assert built["reason"] == "SURFACE_TOPOLOGY_REQUIRED"
    assert built["candidate_created"] is False
    assert store.read_checked(project_id, f"raw/{part_id}.ply",
                              hashlib.sha256(store.path(project_id, f"raw/{part_id}.ply").read_bytes()).hexdigest()) == before
    assert store.path(project_id, previous_step).read_bytes() == b"previous candidate"


def test_fixture_confirmation_does_not_invent_hidden_surface(tmp_path, monkeypatch):
    store, project_id, part_id, fixture_id, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    proposal = mcp_server.fixture_removal_propose(project_id, part_id, fixture_id, 3)
    assert proposal['status'] == 'REVIEW_REQUIRED'

    class ForbiddenHullEngine:
        def process_and_reconstruct(self, *args, **kwargs):
            raise AssertionError('Unobserved surface must not be filled by a convex hull')

    monkeypatch.setattr(mcp_server, '_new_smart_gpu_engine', ForbiddenHullEngine)
    result = mcp_server.scan_cleaning_confirm(project_id, proposal['workflow_id'], proposal['revision'], True, proposal_sha256=proposal['proposal_sha256'])
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['reason'] == 'SURFACE_TOPOLOGY_REQUIRED'
    assert result['candidate_created'] is False
    assert result['unknown_regions']
    assert mcp_server.scan_cleaning_status(project_id, proposal['workflow_id'])['revision'] == proposal['revision']


def test_mirror_mcp_proposal_returns_only_the_bounded_viewer_preview(tmp_path, monkeypatch):
    _, project_id, part_id, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)

    proposal = mcp_server.symmetry_repair_propose(
        project_id, part_id, "MIRROR_PLANE", 3,
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0],
    )

    assert proposal["kind"] == "MIRROR_PLANE"
    assert "added_points_preview" not in proposal
    assert len(proposal.get("added_preview", [])) <= 128

    resumed = mcp_server.scan_cleaning_resume(
        project_id, proposal["workflow_id"], proposal["revision"],
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0],
    )

    assert resumed["kind"] == "MIRROR_PLANE"
    assert resumed["asset_id"] == part_id
    assert "added_points_preview" not in resumed


def test_api_resume_forwards_clarification_answer(tmp_path, monkeypatch):
    token = "scan-cleaning-api-test-token-0123456789"
    captured = {}

    def resume(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return {"status": "NEEDS_CLARIFICATION", "question": "Which features are intentional?"}

    monkeypatch.setattr(mcp_server, "_scan_cleaning_resume_impl", resume)
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        response = client.post(
            "/api/v1/projects/project-test/scan-cleaning/workflow-test/resume",
            json={"expected_revision": 4, "clarification_answer": "Otvory jsou záměrné."},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200, response.text
    assert response.json()["question"] == "Which features are intentional?"
    assert captured["kwargs"]["clarification_answer"] == "Otvory jsou záměrné."


def test_api_exposes_the_same_project_bound_proposal_and_status(tmp_path):
    _, project_id, part_id, fixture_id, _ = _project_with_scans(tmp_path)
    token = "scan-cleaning-api-test-token-0123456789"
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        body = {"part_asset_id": part_id, "fixture_asset_id": fixture_id,
                "expected_revision": 3}
        denied = client.post(f"/api/v1/projects/{project_id}/scan-cleaning/fixture/propose", json=body)
        assert denied.status_code == 401
        response = client.post(
            f"/api/v1/projects/{project_id}/scan-cleaning/fixture/propose", json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        proposal = response.json()
        assert proposal["status"] == "REVIEW_REQUIRED"
        status = client.get(
            f"/api/v1/projects/{project_id}/scan-cleaning/{proposal['workflow_id']}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert status.status_code == 200
        assert status.json()["proposal"]["kind"] == "FIXTURE_REMOVAL"
        assert status.json()["revision"] == proposal["revision"]


def test_mcp_add_scan_attaches_second_scan_to_existing_project_with_revision_check(tmp_path, monkeypatch):
    store, project_id, part_id, fixture_id, _ = _project_with_scans(tmp_path)
    source = tmp_path / "additional_fixture.ply"
    write_binary_ply(source, np.array([[x, y, z] for x in (-1., 1.)
                                      for y in (-1., 1.) for z in np.linspace(0, 1, 9)]))
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)

    added = mcp_server.project_add_scan(project_id, str(source), expected_revision=3)
    assert added["status"] == "IMPORTED"
    assert added["project_id"] == project_id
    assert added["revision"] == 4
    assert added["asset_id"] not in {part_id, fixture_id}
    assert Path(added["source_path"]).is_file()
    assert mcp_server.project_add_scan(project_id, str(source), expected_revision=3)["status"] == "REFUSED"
    calibrated = mcp_server.scan_set_scale(
        project_id, added["asset_id"], added["revision"], 1.0, "ověřená testovací reference",
    )
    assert calibrated["status"] == "CALIBRATED"
    proposal = mcp_server.fixture_removal_propose(
        project_id, part_id, added["asset_id"], calibrated["revision"],
    )
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["project_id"] == project_id
    assert proposal["removed_count"] > 0


def test_mcp_scan_staging_rejects_handle_rerouted_outside_allowed_root(tmp_path, monkeypatch):
    import os
    if os.name != "nt":
        pytest.skip("Windows handle path verification")
    source = tmp_path / "allowed.ply"
    source.write_bytes(b"scan")
    destination = tmp_path / "staged.ply"
    outside = tmp_path.parent / "outside.ply"
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr("scan2cad_recovery.path_policy._windows_handle_path", lambda fd: outside)

    with pytest.raises(Exception, match="UNAPPROVED_LOCAL_PATH"):
        mcp_server._stage_approved_scan(source, destination)
    assert not destination.exists()


def test_mcp_scan_staging_rejects_archived_payload_before_mesh_parser(tmp_path, monkeypatch):
    source = tmp_path / "archive.ply"
    source.write_bytes(bytes.fromhex("504b0304") + b"zip payload")
    destination = tmp_path / "stage.ply"
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)

    with pytest.raises(ScanError, match="COMPRESSED_OR_ARCHIVE_INPUT"):
        mcp_server._stage_approved_scan(source, destination)
    assert not destination.exists()


def test_rotational_proposal_excludes_protected_source_sectors(tmp_path, monkeypatch):
    store, project_id, _, _, _ = _project_with_scans(tmp_path)
    cylinder = np.array([[np.cos(a), np.sin(a), z]
                         for z in np.linspace(-2,2,17)
                         for a in np.linspace(0,2*np.pi,24,endpoint=False)
                         if not (np.isclose(z,-1.75) and a >= 1.5*np.pi)])
    source = tmp_path / 'rotational.ply'
    write_binary_ply(source, cylinder)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    added = mcp_server.project_add_scan(project_id, str(source), expected_revision=3)
    raw_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    raw_before = store.read_checked(project_id, f"raw/{added['asset_id']}.ply", raw_sha256)
    calibrated = mcp_server.scan_set_scale(project_id, added['asset_id'], added['revision'], 1., 'scanner units')
    proposal = mcp_server.symmetry_repair_propose(project_id, added['asset_id'], 'ROTATIONAL_AXIS',
        calibrated['revision'], gizmo='line', axis_origin=[0,0,0], axis_direction=[0,0,1])
    assert proposal['status'] == 'REVIEW_REQUIRED' and proposal['added_count'] > 0
    changed = mcp_server.scan_cleaning_resume(project_id, proposal['workflow_id'], proposal['revision'],
        excluded_regions=[{'center':[.8,.6,-1.75], 'radius':.8}])
    assert changed['status'] == 'REVIEW_REQUIRED'
    assert changed['added_count'] < proposal['added_count']
    assert not changed['candidate_created']
    assert store.read_checked(project_id, f"raw/{added['asset_id']}.ply", raw_sha256) == raw_before


def test_rotational_protected_sector_over_mcp_stdio(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    _, project_id, _, _, _ = _project_with_scans(tmp_path)
    cylinder = np.array([[np.cos(a),np.sin(a),z]
                         for z in np.linspace(-2,2,17)
                         for a in np.linspace(0,2*np.pi,24,endpoint=False)
                         if not (np.isclose(z,-1.75) and a >= 1.5*np.pi)])
    source=tmp_path/'rotational-stdio.ply'; write_binary_ply(source,cylinder)

    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path)])
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    result=await session.call_tool(name,args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                added=await call('project_add_scan',{'project_id':project_id,'input_path':str(source),'expected_revision':3})
                cal=await call('scan_set_scale',{'project_id':project_id,'asset_id':added['asset_id'],
                    'expected_revision':added['revision'],'scale_mm_per_source_unit':1.,'reference_id':'scanner units'})
                proposal=await call('symmetry_repair_propose',{'project_id':project_id,'asset_id':added['asset_id'],
                    'mode':'ROTATIONAL_AXIS','expected_revision':cal['revision'],'gizmo':'line',
                    'axis_origin':[0,0,0],'axis_direction':[0,0,1]})
                changed=await call('scan_cleaning_resume',{'project_id':project_id,'workflow_id':proposal['workflow_id'],
                    'expected_revision':proposal['revision'],
                    'excluded_regions':[{'center':[.8,.6,-1.75],'radius':.8}]})
                assert proposal['status']==changed['status']=='REVIEW_REQUIRED'
                assert changed['added_count'] < proposal['added_count'] and not changed['candidate_created']
                blocked=await call('scan_cleaning_resume',{'project_id':project_id,'workflow_id':proposal['workflow_id'],
                    'expected_revision':changed['revision'],
                    'excluded_regions':[{'center':[0,0,0],'radius':10}]})
                assert blocked['status']=='NEEDS_CLARIFICATION'
                assert blocked['reason']=='INSUFFICIENT_UNPROTECTED_POINTS'
                assert blocked['question'] and not blocked['candidate_created']
    anyio.run(run)


def test_rotational_cross_can_be_adjusted_after_review_proposal(tmp_path, monkeypatch):
    store, project_id, _, _, _ = _project_with_scans(tmp_path)
    cylinder = np.array([[np.cos(angle), np.sin(angle), z]
                         for z in np.linspace(-2, 2, 17)
                         for angle in np.linspace(0, 2*np.pi, 24, endpoint=False)])
    source = tmp_path / "cylinder.ply"
    write_binary_ply(source, cylinder)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    added = mcp_server.project_add_scan(project_id, str(source), expected_revision=3)
    calibrated = mcp_server.scan_set_scale(
        project_id, added["asset_id"], added["revision"], 1.0, "ověřená testovací reference",
    )
    proposal = mcp_server.symmetry_repair_propose(
        project_id, added["asset_id"], "ROTATIONAL_AXIS", calibrated["revision"], gizmo="cross",
    )
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["repair_available"] is False
    blocked = mcp_server.scan_cleaning_confirm(
        project_id, proposal["workflow_id"], proposal["revision"], True, proposal_sha256=proposal['proposal_sha256'],
    )
    assert blocked["status"] == "NEEDS_REVIEW"
    assert blocked["candidate_created"] is False
    rotated_direction = [0, -np.sin(np.radians(1)), np.cos(np.radians(1))]
    adjusted = mcp_server.scan_cleaning_resume(
        project_id, proposal["workflow_id"], proposal["revision"],
        axis_origin=[0.05, 0, 0], axis_direction=rotated_direction,
    )
    assert adjusted["status"] == "REVIEW_REQUIRED"
    assert adjusted["kind"] == "ROTATIONAL_AXIS"
    assert adjusted["asset_id"] == added["asset_id"]
    assert adjusted["revision"] == proposal["revision"] + 1
    assert adjusted["initial_axis"]["origin"] == pytest.approx([0.05, 0, 0])
    assert adjusted["axis"]["direction"] == pytest.approx(rotated_direction)
    assert len(adjusted["sector_profile_similarity"]) == 4


def test_symmetry_axis_can_be_proposed_without_scale_but_candidate_cannot(tmp_path, monkeypatch):
    store, project_id, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    cylinder = np.array([[np.cos(angle), np.sin(angle), z]
                         for z in np.linspace(-2, 2, 17)
                         for angle in np.linspace(0, 2*np.pi, 24, endpoint=False)])
    source = tmp_path / "unscaled-cylinder.ply"
    write_binary_ply(source, cylinder)
    added = mcp_server.project_add_scan(project_id, str(source), expected_revision=3)

    proposal = mcp_server.symmetry_repair_propose(
        project_id, added["asset_id"], "ROTATIONAL_AXIS", added["revision"], gizmo="cross",
    )

    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["axis"]["origin"]
    assert proposal["axis"]["direction"]
    assert len(proposal["sector_profile_similarity"]) == 4
    assert proposal["scale_mm_per_source_unit"] is None
    assert proposal["coordinate_space"] == "SOURCE_UNITS"
    assert proposal["calibration_status"] == "UNCONFIRMED"
    status = mcp_server.scan_cleaning_status(project_id, proposal["workflow_id"])
    assert status["proposal"]["scale"] is None
    assert status["proposal"]["coordinate_space"] == "SOURCE_UNITS"
    rotated_direction = [0, -np.sin(np.radians(1)), np.cos(np.radians(1))]
    adjusted = mcp_server.scan_cleaning_resume(
        project_id, proposal["workflow_id"], proposal["revision"],
        axis_origin=[0.05, 0, 0], axis_direction=rotated_direction,
    )
    assert adjusted["status"] == "REVIEW_REQUIRED"

    blocked = mcp_server.scan_cleaning_confirm(
        project_id, proposal["workflow_id"], adjusted["revision"], True, proposal_sha256=adjusted['proposal_sha256'],
    )
    assert blocked["status"] == "NEEDS_CLARIFICATION"
    assert blocked["reason"] == "CALIBRATION_REQUIRED"
    assert blocked["candidate_created"] is False


def test_mirror_plane_can_be_proposed_without_scale(tmp_path, monkeypatch):
    _, project_id, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    half = np.array([[x, y, z] for x in (0.0, 0.5, 1.0)
                     for y in (-0.2, 0.2) for z in (-0.2, 0.2)])
    source = tmp_path / "unscaled-half.ply"
    write_binary_ply(source, half)
    added = mcp_server.project_add_scan(project_id, str(source), expected_revision=3)

    proposal = mcp_server.symmetry_repair_propose(
        project_id, added["asset_id"], "MIRROR_PLANE", added["revision"],
        plane_point=[0.0, 0.0, 0.0], plane_normal=[1.0, 0.0, 0.0],
    )

    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["added_count"] > 0
    status = mcp_server.scan_cleaning_status(project_id, proposal["workflow_id"])
    assert status["proposal"]["scale"] is None
    assert status["proposal"]["coordinate_space"] == "SOURCE_UNITS"
    assert status["proposal"]["calibration_status"] == "UNCONFIRMED"


def test_fixture_removal_still_requires_scale_for_both_scans(tmp_path, monkeypatch):
    store, project_id, part_id, fixture_id, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    with store.transaction() as c:
        c.execute("DELETE FROM calibrations WHERE project_id=? AND asset_id=?",
                  (project_id, fixture_id))

    proposal = mcp_server.fixture_removal_propose(project_id, part_id, fixture_id, 3)

    assert proposal["status"] == "NEEDS_CLARIFICATION"
    assert proposal["reason"] == "CALIBRATION_REQUIRED"
    assert proposal["candidate_created"] is False
    with store.connect() as c:
        assert c.execute("SELECT revision FROM projects WHERE id=?", (project_id,)).fetchone()[0] == 3


def test_mcp_refuses_approximate_dimensions_as_physical_scale(tmp_path, monkeypatch):
    store, project_id, part_id, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path)
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    with store.transaction() as connection:
        connection.execute("DELETE FROM calibrations WHERE project_id=? AND asset_id=?", (project_id, part_id))
    result = mcp_server.scan_set_scale(
        project_id, part_id, 3, 1.0,
        "user-stated-approximate-overall-dimensions-138x58x11-mm",
    )
    assert result["status"] == "ESTIMATE_NOT_CALIBRATION"
    assert result["calibration_created"] is False
    with store.connect() as connection:
        assert store.project(connection, project_id)["revision"] == 3
        assert connection.execute(
            "SELECT COUNT(*) FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, part_id),
        ).fetchone()[0] == 0


@pytest.mark.parametrize('mode', ['MIRROR_PLANE', 'ROTATIONAL_AXIS'])
@pytest.mark.parametrize('initial_scale,new_scale', [(None, 1.0), (1.0, 2.0)])
def test_symmetry_preview_cannot_cross_calibration_change(tmp_path, monkeypatch, mode, initial_scale, new_scale):
    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    if mode == 'MIRROR_PLANE':
        points = np.array([[x, y, z] for x in (0., .5, 1.) for y in (-.2, .2) for z in (-.2, .2)])
        params = {'plane_point': [0., 0., 0.], 'plane_normal': [1., 0., 0.]}
    else:
        points = np.array([[np.cos(a), np.sin(a), z] for z in np.linspace(-2, 2, 17)
                           for a in np.linspace(0, 2*np.pi, 24, endpoint=False)])
        params = {'gizmo': 'cross'}
    path = tmp_path / 'source.ply'
    write_binary_ply(path, points)
    asset = mcp_server.project_add_scan(project, str(path), expected_revision=3)
    rev = asset['revision']
    if initial_scale is not None:
        calibrated = mcp_server.scan_set_scale(project, asset['asset_id'], rev, initial_scale, 'measured test reference')
        rev = calibrated['revision']
    proposal = mcp_server.symmetry_repair_propose(project, asset['asset_id'], mode, rev, **params)
    assert proposal['status'] == 'REVIEW_REQUIRED'
    if initial_scale is None:
        changed = mcp_server.scan_set_scale(project, asset['asset_id'], proposal['revision'], new_scale, 'new measured test reference')
        assert changed['status'] == 'CALIBRATED'
        rev = changed['revision']
    else:
        # Existing calibration is immutable through the public API; simulate a
        # changed stored scale to verify old proposals still fail closed.
        with store.transaction() as c:
            c.execute('UPDATE calibrations SET scale=? WHERE project_id=? AND asset_id=?', (new_scale, project, asset['asset_id']))
            rev = store.bump(c, project, proposal['revision'])

    resumed = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], rev)
    assert resumed['status'] == 'NEEDS_REVIEW'
    assert resumed['reason'] == 'CALIBRATION_CHANGED'
    confirmed = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], rev, True, proposal_sha256=proposal['proposal_sha256'])
    assert confirmed['status'] == 'PROPOSAL_HASH_MISMATCH'
    assert confirmed['candidate_created'] is False
    with store.connect() as c:
        assert store.project(c, project)['revision'] == rev


def test_stdio_mcp_rejects_symmetry_preview_after_scale_confirmation(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _, project, _, _, _ = _project_with_scans(tmp_path)
    points = np.array([[x, y, z] for x in (0., .5, 1.) for y in (-.2, .2) for z in (-.2, .2)])
    path = tmp_path / 'source.ply'
    write_binary_ply(path, points)

    async def run():
        server = StdioServerParameters(command=sys.executable, args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(server) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                added = await call('project_add_scan', {'project_id': project, 'input_path': str(path), 'expected_revision': 3})
                proposal = await call('symmetry_repair_propose', {'project_id': project, 'asset_id': added['asset_id'],
                    'mode': 'MIRROR_PLANE', 'expected_revision': added['revision'],
                    'plane_point': [0, 0, 0], 'plane_normal': [1, 0, 0]})
                assert proposal['status'] == 'REVIEW_REQUIRED'
                calibrated = await call('scan_set_scale', {'project_id': project, 'asset_id': added['asset_id'],
                    'expected_revision': proposal['revision'], 'scale_mm_per_source_unit': 2,
                    'reference_id': 'measured test reference'})
                blocked = await call('scan_cleaning_resume', {'project_id': project,
                    'workflow_id': proposal['workflow_id'], 'expected_revision': calibrated['revision']})
                assert blocked['reason'] == 'CALIBRATION_CHANGED'
                blocked = await call('scan_cleaning_confirm', {'project_id': project,
                    'workflow_id': proposal['workflow_id'], 'expected_revision': calibrated['revision'], 'confirmed': True, "proposal_sha256": proposal['proposal_sha256']})
                assert blocked['status'] == 'PROPOSAL_HASH_MISMATCH'
                assert blocked['candidate_created'] is False

    anyio.run(run)


def test_symmetry_clarification_and_answer_persist_on_workflow(tmp_path, monkeypatch):
    from scan2cad_recovery import scan_cleaning

    store, project, part_id, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', store)

    question = 'Odpovídají obě navržené osy souměrnosti dílu?'

    def weak_cross(points, cross_origin=None, normal_u=None, normal_v=None, excluded_regions=None):
        return {
            'status': 'NEEDS_CLARIFICATION',
            'reason': 'CROSS_SYMMETRY_WEAK',
            'question': question,
            'cross': {'origin': [0., 0., 0.], 'normals': [[1., 0., 0.], [0., 1., 0.]]},
            'confidence': .2,
            'unknown_regions': [{'reason': 'UNOBSERVED_SOURCE_SURFACE', 'status': 'UNKNOWN'}],
            'repair_available': False,
        }

    monkeypatch.setattr(scan_cleaning, 'propose_mirror_cross', weak_cross)
    monkeypatch.setattr(mcp_server, '_cross_mesh_review', lambda *args, **kwargs: None)

    proposal = mcp_server.symmetry_repair_propose(project, part_id, 'MIRROR_CROSS', 3)
    assert proposal['status'] == 'NEEDS_CLARIFICATION'
    assert proposal['candidate_created'] is False
    with store.connect() as connection:
        source_sha = store.row(connection, 'assets', part_id, project)['sha256']
    status = mcp_server.scan_cleaning_status(project, proposal['workflow_id'])
    assert status['proposal']['question'] == question
    assert status['artifacts'] == []

    invalid = mcp_server.scan_cleaning_resume(
        project, proposal['workflow_id'], proposal['revision'], clarification_answer='  ',
    )
    assert invalid['status'] == 'INVALID_ANSWER'
    oversized = mcp_server.scan_cleaning_resume(
        project, proposal['workflow_id'], proposal['revision'], clarification_answer='x' * 2001,
    )
    assert oversized['status'] == 'INVALID_ANSWER'
    assert oversized['reason'] == 'ANSWER_TOO_LONG'

    answer = 'Osy sedí; oblast záměrně nesouměrného zámku vyloučit.'
    resumed = mcp_server.scan_cleaning_resume(
        project, proposal['workflow_id'], proposal['revision'],
        cross_origin=[0., 0., 0.], normal_u=[1., 0., 0.], normal_v=[0., 1., 0.],
        clarification_answer=answer,
    )
    assert resumed['workflow_id'] == proposal['workflow_id']
    assert resumed['candidate_created'] is False
    status = mcp_server.scan_cleaning_status(project, proposal['workflow_id'])
    assert status['proposal']['clarification_answer'] == answer
    assert status['proposal']['question'] == question
    assert status['artifacts'] == []
    with store.connect() as connection:
        assert store.row(connection, 'assets', part_id, project)['sha256'] == source_sha


def test_symmetry_clarification_answer_roundtrips_over_mcp_stdio(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    store, project, part_id, _, _ = _project_with_scans(tmp_path)
    with store.connect() as connection:
        source_sha = store.row(connection, 'assets', part_id, project)['sha256']
    child = """import sys,types
sys.modules['cadquery']=types.ModuleType('cadquery')
from scan2cad_recovery import mcp_server,scan_cleaning
def weak(*args,**kwargs):
    return {'status':'NEEDS_CLARIFICATION','reason':'CROSS_SYMMETRY_WEAK',
        'question':'Odpovídají obě navržené osy souměrnosti dílu?',
        'cross':{'origin':[0.,0.,0.],'normals':[[1.,0.,0.],[0.,1.,0.]]},
        'confidence':0.2,'unknown_regions':[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}],
        'repair_available':False}
scan_cleaning.propose_mirror_cross=weak
mcp_server._cross_mesh_review=lambda *args,**kwargs:None
mcp_server._prime_scan_runtime=lambda:None
mcp_server.main()
"""
    server = StdioServerParameters(command=sys.executable,
        args=['-c', child, '--data-dir', str(tmp_path)])

    async def run():
        async with stdio_client(server) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()

                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert not result.isError
                    return json.loads(result.content[0].text)

                proposal = await call('symmetry_repair_propose', {
                    'project_id': project, 'asset_id': part_id,
                    'mode': 'MIRROR_CROSS', 'expected_revision': 3,
                })
                assert proposal['status'] == 'NEEDS_CLARIFICATION'
                status = await call('scan_cleaning_status', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                })
                assert status['proposal']['question'] == proposal['question']

                answer = 'Osy sedí; zámek záměrně nesouměrný.'
                resumed = await call('scan_cleaning_resume', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                    'expected_revision': proposal['revision'],
                    'cross_origin': [0., 0., 0.],
                    'normal_u': [1., 0., 0.], 'normal_v': [0., 1., 0.],
                    'clarification_answer': answer,
                })
                assert resumed['workflow_id'] == proposal['workflow_id']
                assert resumed['candidate_created'] is False
                status = await call('scan_cleaning_status', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                })
                assert status['proposal']['clarification_answer'] == answer
                assert status['artifacts'] == []
                assert status['revision'] == resumed['revision']

    anyio.run(run)


def test_mirror_cross_confirm_creates_reviewed_candidate_only_for_preview_mask(tmp_path, monkeypatch):
    import trimesh
    from scan2cad_recovery import scan_cleaning

    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)

    source_mesh = trimesh.creation.icosphere(subdivisions=1)
    source_path = tmp_path / 'cross-source.stl'
    source_mesh.export(source_path)
    added = mcp_server.project_add_scan(project, str(source_path), expected_revision=3)
    calibrated = mcp_server.scan_set_scale(
        project, added['asset_id'], added['revision'], 1.0, 'measured test reference',
    )
    with store.connect() as connection:
        source_sha = store.row(connection, 'assets', added['asset_id'], project)['sha256']

    cross = {'origin': [0., 0., 0.], 'normals': [[1., 0., 0.], [0., 1., 0.]]}

    def strong_cross(*args, **kwargs):
        return {
            'status': 'REVIEW_REQUIRED', 'cross': cross, 'confidence': .96,
            'unknown_regions': [{'reason': 'UNOBSERVED_SOURCE_SURFACE', 'status': 'UNKNOWN'}],
            'repair_available': True,
        }

    mask = 'a' * 64
    reviewed_mesh = trimesh.creation.box(extents=[2., 2., 2.])
    derived = {
        'vertices': np.asarray(reviewed_mesh.vertices), 'faces': np.asarray(reviewed_mesh.faces),
        'nonmanifold_edge_count': 0, 'boundary_edge_count': 0,
        'new_boundary_edge_count': 0, 'simplification_deviation': None,
    }

    def mesh_review(*args, include_geometry=False, **kwargs):
        result = {
            'status': 'REVIEW_REQUIRED', 'mask_sha256': mask,
            'added_face_count': 4, 'support_ratio': .96,
            'original_support_ratio': .96,
            'unknown_regions': [{'reason': 'UNOBSERVED_SOURCE_SURFACE', 'status': 'UNKNOWN'}],
            'after_preview': {'added_faces': 4},
        }
        if include_geometry:
            result['_derived_mesh'] = derived
        return result

    monkeypatch.setattr(scan_cleaning, 'propose_mirror_cross', strong_cross)
    monkeypatch.setattr(mcp_server, '_cross_mesh_review', mesh_review)

    proposal = mcp_server.symmetry_repair_propose(
        project, added['asset_id'], 'MIRROR_CROSS', calibrated['revision'],
    )
    assert proposal['status'] == 'REVIEW_REQUIRED'
    assert proposal['mesh_review']['mask_sha256'] == mask
    assert proposal['unknown_regions'][0]['status'] == 'UNKNOWN'
    assert proposal['candidate_created'] is False

    wrong_mask = mcp_server.scan_cleaning_confirm(
        project, proposal['workflow_id'], proposal['revision'], True,
        mesh_mask_sha256='b' * 64, proposal_sha256=proposal['proposal_sha256'],
    )
    assert wrong_mask['status'] == 'NEEDS_REVIEW'
    assert wrong_mask['candidate_created'] is False

    confirmed = mcp_server.scan_cleaning_confirm(
        project, proposal['workflow_id'], proposal['revision'], True,
        mesh_mask_sha256=mask, proposal_sha256=proposal['proposal_sha256'],
    )
    assert confirmed['candidate_created'] is True
    assert confirmed['candidate_id']
    assert confirmed['status'] == 'REVIEW_REQUIRED'
    assert confirmed['validation']['status'] in ('VALID', 'OPEN_SURFACE')
    assert confirmed['artifacts']['model.step']['path']
    assert Path(confirmed['artifacts']['model.step']['path']).is_file()
    assert confirmed['unknown_regions'][0]['status'] == 'UNKNOWN'
    with store.connect() as connection:
        assert store.row(connection, 'assets', added['asset_id'], project)['sha256'] == source_sha
        status = mcp_server.scan_cleaning_status(project, proposal['workflow_id'])
        assert status['proposal']['candidate_id'] == confirmed['candidate_id']
        assert len(status['artifacts']) == 6


def test_mirror_cross_candidate_roundtrips_over_mcp_stdio(tmp_path, monkeypatch):
    import anyio
    import json
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    source_path = tmp_path / 'stdio-cross-source.stl'
    trimesh.creation.icosphere(subdivisions=1).export(source_path)
    added = mcp_server.project_add_scan(project, str(source_path), expected_revision=3)
    calibrated = mcp_server.scan_set_scale(
        project, added['asset_id'], added['revision'], 1.0, 'measured test reference',
    )
    with store.connect() as connection:
        source_sha = store.row(connection, 'assets', added['asset_id'], project)['sha256']

    child = """import numpy as np, trimesh
from scan2cad_recovery import mcp_server, scan_cleaning
cross={'origin':[0.,0.,0.],'normals':[[1.,0.,0.],[0.,1.,0.]]}
mask='a'*64
mesh=trimesh.creation.box(extents=[2.,2.,2.])
derived={'vertices':np.asarray(mesh.vertices),'faces':np.asarray(mesh.faces),
    'nonmanifold_edge_count':0,'boundary_edge_count':0,
    'new_boundary_edge_count':0,'simplification_deviation':None}
def strong(*args,**kwargs):
    return {'status':'REVIEW_REQUIRED','cross':cross,'confidence':0.96,
        'unknown_regions':[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}],
        'repair_available':True}
def review(*args,include_geometry=False,**kwargs):
    result={'status':'REVIEW_REQUIRED','mask_sha256':mask,'added_face_count':4,
        'support_ratio':0.96,'original_support_ratio':0.96,
        'unknown_regions':[{'reason':'UNOBSERVED_SOURCE_SURFACE','status':'UNKNOWN'}],
        'after_preview':{'added_faces':4}}
    if include_geometry: result['_derived_mesh']=derived
    return result
scan_cleaning.propose_mirror_cross=strong
mcp_server._cross_mesh_review=review
mcp_server._prime_scan_runtime=lambda:None
mcp_server.main()
"""
    server = StdioServerParameters(command=sys.executable,
        args=['-c', child, '--data-dir', str(tmp_path)])

    async def run():
        async with stdio_client(server) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()

                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert not result.isError
                    return json.loads(result.content[0].text)

                proposal = await call('symmetry_repair_propose', {
                    'project_id': project, 'asset_id': added['asset_id'],
                    'mode': 'MIRROR_CROSS', 'expected_revision': calibrated['revision'],
                })
                assert proposal['status'] == 'REVIEW_REQUIRED'
                assert proposal['candidate_created'] is False
                assert proposal['mesh_review']['mask_sha256'] == 'a' * 64

                wrong = await call('scan_cleaning_confirm', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                    'expected_revision': proposal['revision'], 'confirmed': True,
                    'mesh_mask_sha256': 'b' * 64, "proposal_sha256": proposal['proposal_sha256'],
                })
                assert wrong['status'] == 'NEEDS_REVIEW'
                assert wrong['candidate_created'] is False

                confirmed = await call('scan_cleaning_confirm', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                    'expected_revision': proposal['revision'], 'confirmed': True,
                    'mesh_mask_sha256': 'a' * 64, "proposal_sha256": proposal['proposal_sha256'],
                })
                assert confirmed['candidate_created'] is True
                assert confirmed['status'] == 'REVIEW_REQUIRED'
                assert confirmed['validation']['status'] in ('VALID', 'OPEN_SURFACE')
                assert Path(confirmed['step_path']).is_file()
                assert confirmed['unknown_regions'][0]['status'] == 'UNKNOWN'

                status = await call('scan_cleaning_status', {
                    'project_id': project, 'workflow_id': proposal['workflow_id'],
                })
                assert status['proposal']['candidate_id'] == confirmed['candidate_id']
                assert len(status['artifacts']) == 6

    anyio.run(run)
    with store.connect() as connection:
        assert store.row(connection, 'assets', added['asset_id'], project)['sha256'] == source_sha
