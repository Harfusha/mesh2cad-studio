import json

import pytest

from scan2cad_recovery import mcp_server
from scan2cad_recovery.general_reconstruction import HAS_OCP
from scan2cad_recovery.store import Conflict
from test_manual_fixture_flow import setup_project
pytestmark = pytest.mark.integration


def test_candidate_source_domain_service_is_shared():
    from scan2cad_recovery.services.candidate_source_service import candidate_to_scan

    assert callable(candidate_to_scan)


def build_candidate(project, asset):
    proposal = mcp_server.manual_fixture_cut_propose(project, asset, 3, [0, 0, 0], [0, 0, 1], -1)
    result = mcp_server.scan_cleaning_confirm(project, proposal['workflow_id'], proposal['revision'], True,
        mesh_mask_sha256=proposal['mesh_review']['mask_sha256'], proposal_sha256=proposal['proposal_sha256'])
    assert result['validation']['status'] == 'VALID'
    return result


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_verified_candidate_becomes_derived_source_with_inherited_unknowns(tmp_path, monkeypatch):
    store, project, asset, original = setup_project(tmp_path, monkeypatch)
    candidate = build_candidate(project, asset)
    result = mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], candidate['revision'])
    assert result['status'] == 'CREATED' and result['revision'] == candidate['revision'] + 1
    assert result['source_kind'] == 'DERIVED_CAD' and result['unknown_regions']
    with store.connect() as c:
        row = store.row(c, 'assets', result['asset_id'], project)
        calibration = c.execute('SELECT scale,evidence_json FROM calibrations WHERE asset_id=?', (result['asset_id'],)).fetchone()
        evidence = json.loads(calibration['evidence_json'])
        assert calibration['scale'] == 1.0
        assert evidence['method'] == 'DERIVED_CAD' and evidence['source_candidate_id'] == candidate['candidate_id']
        assert evidence['unknown_regions'] == result['unknown_regions']
    assert store.read_checked(project, original[0], original[1]) == original[4]
    again = mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], result['revision'])
    assert again['status'] == 'ALREADY_EXISTS' and again['asset_id'] == result['asset_id']
    next_proposal = mcp_server.manual_fixture_cut_propose(project, result['asset_id'], result['revision'],
        [0, 0, 2], [0, 0, 1], -1)
    assert next_proposal['source_kind'] == 'DERIVED_CAD'
    for region in result['unknown_regions']:
        assert region in next_proposal['unknown_regions']
    assert next_proposal['candidate_created'] is False


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_derived_symmetry_cannot_treat_unknown_surface_as_scan_evidence(tmp_path, monkeypatch):
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    candidate = build_candidate(project, asset)
    derived = mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], candidate['revision'])
    result = mcp_server.symmetry_repair_propose(project, derived['asset_id'], 'MIRROR_CROSS', derived['revision'])
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['reason'] == 'DERIVED_SOURCE_COVERAGE_UNKNOWN'
    assert result['source_kind'] == 'DERIVED_CAD'
    assert result['unknown_regions'] == derived['unknown_regions']
    assert result['candidate_created'] is False


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_derivation_rejects_stale_revision_and_invalid_candidate(tmp_path, monkeypatch):
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    candidate = build_candidate(project, asset)
    with pytest.raises(Conflict):
        mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], candidate['revision'] - 1)
    result = mcp_server.cad_candidate_to_scan(project, 'cad-000000000000000000000000', candidate['revision'])
    assert result['status'] == 'NOT_FOUND'
    with store.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM assets WHERE project_id=?', (project,)).fetchone()[0] == 1


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_reused_derived_source_is_verified_before_return(tmp_path, monkeypatch):
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    candidate = build_candidate(project, asset)
    source = mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], candidate['revision'])
    with store.connect() as c:
        row = store.row(c, 'assets', source['asset_id'], project)
    path = store.path(project, row['relative_path']); path.write_bytes(b'corrupt')
    repeated = mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], source['revision'])
    assert repeated['status'] == 'NEEDS_REVIEW'
    assert path.read_bytes() == b'corrupt'


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_derived_source_http_auth_revision_and_reconstruction_guard(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    candidate = build_candidate(project, asset)
    token = 'derived-test-' + 'x' * 32
    url = f"/api/v1/projects/{project}/cad/candidates/{candidate['candidate_id']}/derived-source"
    headers = {'Authorization': f'Bearer {token}'}
    with TestClient(create_app(tmp_path, token=token), base_url='http://127.0.0.1') as client:
        assert client.post(url, json={'expected_revision': candidate['revision']}).status_code == 401
        assert client.post(url, json={'expected_revision': candidate['revision'] - 1}, headers=headers).status_code == 409
        response = client.post(url, json={'expected_revision': candidate['revision']}, headers=headers)
        assert response.status_code == 200
        source = response.json()
        assert source['status'] == 'CREATED'
        repeated = mcp_server.cad_candidate_to_scan(project, candidate['candidate_id'], source['revision'])
        assert repeated['status'] == 'ALREADY_EXISTS'
        assert repeated['asset_id'] == source['asset_id']
        assert repeated['revision'] == source['revision']
        assets = client.get(f'/api/v1/projects/{project}/assets', headers=headers).json()
        assert next(a for a in assets if a['asset_id'] == source['asset_id'])['source_kind'] == 'DERIVED_CAD'
        rejected = mcp_server.scan_to_cad(project_id=project, asset_id=source['asset_id'], expected_revision=source['revision'])
        assert rejected['reason'] == 'DERIVED_SOURCE_NOT_PHYSICAL_SCAN'


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_derived_source_continues_over_real_mcp_stdio(tmp_path, monkeypatch):
    import anyio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    _, project, asset, _ = setup_project(tmp_path, monkeypatch)
    candidate = build_candidate(project, asset)
    async def run():
        params = StdioServerParameters(command=sys.executable, args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                response = await session.call_tool('cad_candidate_to_scan', {'project_id':project,
                    'candidate_id':candidate['candidate_id'], 'expected_revision':candidate['revision']})
                source = json.loads(response.content[0].text)
                assert source['status'] == 'CREATED'
                response = await session.call_tool('manual_fixture_cut_propose', {'project_id':project,
                    'asset_id':source['asset_id'], 'expected_revision':source['revision'],
                    'point':[0,0,2], 'normal':[0,0,1], 'removed_side':-1})
                proposal = json.loads(response.content[0].text)
                assert proposal['source_kind'] == 'DERIVED_CAD'
                assert all(region in proposal['unknown_regions'] for region in source['unknown_regions'])
    anyio.run(run)
