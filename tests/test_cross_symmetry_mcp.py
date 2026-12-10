import numpy as np
from pathlib import Path
from typing import Any, TextIO

from scan2cad_recovery import mcp_server
from scan2cad_recovery.importers import write_binary_ply
from test_cross_symmetry import rectangle_cloud
from test_scan_cleaning_mcp import _project_with_scans
import pytest
pytestmark = pytest.mark.integration


def test_cross_can_be_adjusted_in_same_project_without_creating_a_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    points, _ = rectangle_cloud(17, (4, -2, .4))
    path = tmp_path / 'rectangle.ply'
    write_binary_ply(path, points)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    result = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_CROSS', scan['revision'])
    assert result['status'] == 'REVIEW_REQUIRED'
    assert result['kind'] == 'MIRROR_CROSS'
    assert result['coordinate_space'] == 'SOURCE_UNITS'
    assert result['consensus']['group_count'] > 0
    assert result['consensus']['candidate_created'] is False
    assert len(result['consensus']['preview_points']) <= 128
    cross = result['cross']
    updated = mcp_server.scan_cleaning_resume(project, result['workflow_id'], result['revision'],
        cross_origin=cross['origin'], normal_u=cross['normals'][0], normal_v=cross['normals'][1])
    assert updated['status'] == 'REVIEW_REQUIRED'
    assert updated['consensus']['group_count'] > 0
    assert updated['asset_id'] == scan['asset_id']
    assert updated['cross']['origin'] == cross['origin']
    assert updated['revision'] == result['revision'] + 1
    confirmed = mcp_server.scan_cleaning_confirm(project, result['workflow_id'], updated['revision'], True, proposal_sha256=updated['proposal_sha256'])
    assert confirmed['candidate_created'] is False
    calibrated = mcp_server.scan_set_scale(project, scan['asset_id'], updated['revision'], 1., 'measured reference')
    new_proposal = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_CROSS', calibrated['revision'])
    confirmed = mcp_server.scan_cleaning_confirm(project, new_proposal['workflow_id'], new_proposal['revision'], True, proposal_sha256=new_proposal['proposal_sha256'])
    assert confirmed['status'] == 'NEEDS_CLARIFICATION'
    assert confirmed['reason'] == 'CROSS_MESH_REVIEW_REQUIRED'
    assert confirmed['candidate_created'] is False
    with store.connect() as c:
        assert not c.execute('SELECT 1 FROM artifacts WHERE project_id=? AND kind=?', (project, 'model.step')).fetchone()


def test_cross_resume_rejects_calibration_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    points, _ = rectangle_cloud()
    path = tmp_path / 'rectangle.ply'; write_binary_ply(path, points)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    proposal = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_CROSS', scan['revision'])
    calibrated = mcp_server.scan_set_scale(project, scan['asset_id'], proposal['revision'], 1., 'measured reference')
    result = mcp_server.scan_cleaning_resume(project, proposal['workflow_id'], calibrated['revision'])
    assert result['status'] == 'NEEDS_REVIEW'
    assert result['reason'] == 'CALIBRATION_CHANGED'


def test_cross_proposal_exposes_partial_evidence_without_creating_cad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    points = np.array([[sx*x, sy*y, 0.] for x in (2., 4., 6.) for y in (2., 4., 6.)
                       for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1))])
    path = tmp_path / 'partial.ply'
    write_binary_ply(path, points[:-1])
    scan = mcp_server.project_add_scan(project, str(path), 3)
    result = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_CROSS', scan['revision'],
        cross_origin=[0, 0, 0], normal_u=[1, 0, 0], normal_v=[0, 1, 0])
    assert result['consensus']['partial_group_count'] == 1
    assert result['consensus']['partial_preview_points'][0] == [6., 6., 0.]
    assert result['repair_available'] is False
    assert result['candidate_created'] is False


def test_cross_over_real_stdio_mcp(tmp_path: Path) -> None:
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import TextContent
    _, project, _, _, _ = _project_with_scans(tmp_path)
    points, rotation = rectangle_cloud(17, (4, -2, .4))
    path = tmp_path / 'rectangle.ply'; write_binary_ply(path, points[:-1])
    async def run(errlog: TextIO) -> None:
        params = StdioServerParameters(command=sys.executable, args=['-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path)])
        async with stdio_client(params, errlog=errlog) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                async def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
                    result = await client.call_tool(name, args)
                    assert not result.isError and result.content, result
                    first = result.content[0]
                    assert isinstance(first, TextContent), first
                    payload: object = json.loads(first.text)
                    assert isinstance(payload, dict), payload
                    return payload
                scan = await call('project_add_scan', {'project_id': project, 'input_path': str(path), 'expected_revision': 3})
                proposal = await call('symmetry_repair_propose', {'project_id': project, 'asset_id': scan['asset_id'],
                    'mode': 'MIRROR_CROSS', 'expected_revision': scan['revision'],
                    'cross_origin': [4., -2., .4], 'normal_u': rotation[:, 0].tolist(),
                    'normal_v': rotation[:, 1].tolist()})
                assert proposal['status'] == 'REVIEW_REQUIRED'
                assert proposal['consensus']['partial_group_count'] == 1
                cross = proposal['cross']
                changed = await call('scan_cleaning_resume', {'project_id': project, 'workflow_id': proposal['workflow_id'],
                    'expected_revision': proposal['revision'], 'cross_origin': cross['origin'],
                    'normal_u': cross['normals'][0], 'normal_v': cross['normals'][1]})
                assert changed['kind'] == 'MIRROR_CROSS' and len(changed['quadrant_similarity']) == 4
                assert changed['candidate_created'] is False
    # Windows subprocess startup requires a real descriptor even under pytest capture.
    with (tmp_path / 'mcp-stdio.stderr.log').open('w', encoding='utf-8') as errlog:
        anyio.run(run, errlog)


def test_cross_http_respects_authentication_and_project_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    points, _ = rectangle_cloud()
    path = tmp_path / 'rectangle.ply'; write_binary_ply(path, points)
    scan = mcp_server.project_add_scan(project, str(path), 3)
    token = 'cross-test-token-' + 'x' * 32
    body = {'asset_id': scan['asset_id'], 'mode': 'MIRROR_CROSS', 'expected_revision': scan['revision']}
    with TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1") as client:
        url = f'/api/v1/projects/{project}/scan-cleaning/symmetry/propose'
        assert client.post(url, json=body).status_code == 401
        response = client.post(url, json={**body, 'expected_revision': scan['revision'] - 1},
                               headers={'Authorization': f'Bearer {token}'})
        assert response.status_code == 409
        response = client.post(url, json=body, headers={'Authorization': f'Bearer {token}'})
        assert response.status_code == 200
        assert response.json()['kind'] == 'MIRROR_CROSS'
