import hashlib
from pathlib import Path

import numpy as np
import pytest
import trimesh

from scan2cad_recovery import mcp_server
from test_rotational_mesh_evidence import mesh, subdivided_mesh, edge_split_mesh
from test_scan_cleaning_mcp import _project_with_scans
from conftest import ROOT, find_chrome, open_existing_project_in_browser
pytestmark = pytest.mark.browser


def test_rotational_mesh_creates_reviewed_step_without_changing_source(tmp_path, monkeypatch):
    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    vertices, faces = mesh()
    source = trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=2,radius=.5),
                                      trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path = tmp_path/'rotational.stl';source.export(path); original=path.read_bytes()
    scan = mcp_server.project_add_scan(project,str(path),3)
    scale = mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'scanner units')
    preview = mcp_server.symmetry_repair_propose(project,scan['asset_id'],'ROTATIONAL_AXIS',scale['revision'],
        gizmo='line',axis_origin=[0,0,0],axis_direction=[0,0,1])
    review = preview['mesh_review']
    assert review['status']=='REVIEW_REQUIRED' and review['added_face_count']==1
    assert review['mask_sha256'] and review['after_preview'] and review['unknown_regions']
    denied = mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],False,
                                               mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert denied['status']=='NEEDS_CONFIRMATION'
    mismatch = mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True,
                                                 mesh_mask_sha256='wrong', proposal_sha256=preview['proposal_sha256'])
    assert mismatch['reason']=='MESH_REVIEW_MISMATCH' and not mismatch['candidate_created']
    changed = mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True,
        axis_origin=[1,0,0],mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert changed['reason']=='AXIS_CHANGE_REQUIRES_NEW_PREVIEW'
    result = mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True,
                                               mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert result['candidate_created'] and result['validation']['status']=='OPEN_SURFACE'
    assert result['step_path'] and result['unknown_regions']
    with store.connect() as c:
        asset=store.row(c,'assets',scan['asset_id'],project)
        assert store.read_checked(project,asset['relative_path'],asset['sha256'])==original
        row=c.execute("SELECT relative_path,sha256 FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='lineage.json'",(project,result['candidate_id'])).fetchone()
        import json
        lineage=json.loads(store.read_checked(project,row['relative_path'],row['sha256']))
        assert lineage['engine']=='REVIEWED_ROTATIONAL_MESH'
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app
    with TestClient(create_app(tmp_path,token='T'*48),base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+'T'*48}) as client:
        detail=client.get(f"/api/v1/projects/{project}/cad/candidates/{result['candidate_id']}")
        assert detail.status_code==200,detail.text
        assert detail.json()['validation']['status']=='OPEN_SURFACE'


def test_rotational_mesh_protected_source_invalidates_old_review(tmp_path,monkeypatch):
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces=mesh()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=2,radius=.5),
                                   trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'protected.stl';source.export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'scanner units')
    preview=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'ROTATIONAL_AXIS',cal['revision'],
        gizmo='line',axis_origin=[0,0,0],axis_direction=[0,0,1])
    center=vertices[faces[4]].mean(axis=0).tolist()
    updated=mcp_server.scan_cleaning_resume(project,preview['workflow_id'],preview['revision'],
        excluded_regions=[{'center':center,'radius':.05}])
    assert not updated.get('mesh_review',{}).get('mask_sha256')
    result=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],updated['revision'],True,
        mesh_mask_sha256=preview['mesh_review']['mask_sha256'], proposal_sha256=updated['proposal_sha256'])
    assert not result['candidate_created']


def test_rotational_subdivided_support_creates_reviewed_step(tmp_path,monkeypatch):
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces,_=subdivided_mesh()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=2,radius=.5),
                                   trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'subdivided.stl';source.export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'scanner units')
    preview=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'ROTATIONAL_AXIS',cal['revision'],
        gizmo='line',axis_origin=[0,0,0],axis_direction=[0,0,1])
    review=preview['mesh_review']
    assert review['requires_full_resolution'] and review['added_face_count']==1 and review['mask_sha256']
    result=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True,
                                             mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert result['candidate_created'] and result['validation']['status']=='OPEN_SURFACE'
    assert result['step_path'] and result['unknown_regions']


def test_subdivided_support_after_reduction_cannot_be_confirmed(tmp_path,monkeypatch):
    import scan2cad_recovery.scan_cleaning as cleaning
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces,_=subdivided_mesh()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=2,radius=.5),
                                   trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'reduced.stl';source.export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'scanner units')
    def simulate_reduction(vertices,faces,**kwargs):
        return {'vertices':vertices,'faces':faces,'deviation':{'kind':'SAMPLED_ESTIMATE','max_mm':.001}}
    monkeypatch.setattr(cleaning,'prepare_reviewed_mesh',simulate_reduction)
    preview=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'ROTATIONAL_AXIS',cal['revision'],
        gizmo='line',axis_origin=[0,0,0],axis_direction=[0,0,1])
    review=preview['mesh_review']
    assert review['reason']=='FULL_RESOLUTION_SUPPORT_REQUIRED' and review['mask_sha256'] is None
    result=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True, proposal_sha256=preview['proposal_sha256'])
    assert not result['candidate_created']


@pytest.mark.parametrize('fixture', [subdivided_mesh, edge_split_mesh], ids=['four-triangles', 'two-triangles'])
def test_rotational_candidate_over_real_mcp_stdio(tmp_path, fixture):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    store,project,_,_,_=_project_with_scans(tmp_path)
    vertices,faces,_=fixture()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=2,radius=.5),
                                   trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'rotational-mcp.stl';source.export(path)
    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path)])
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    result=await session.call_tool(name,args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                scan=await call('project_add_scan',{'project_id':project,'input_path':str(path),'expected_revision':3})
                cal=await call('scan_set_scale',{'project_id':project,'asset_id':scan['asset_id'],
                    'expected_revision':scan['revision'],'scale_mm_per_source_unit':1.,'reference_id':'scanner units'})
                preview=await call('symmetry_repair_propose',{'project_id':project,'asset_id':scan['asset_id'],
                    'expected_revision':cal['revision'],'mode':'ROTATIONAL_AXIS','gizmo':'line',
                    'axis_origin':[0,0,0],'axis_direction':[0,0,1]})
                assert preview['mesh_review']['requires_full_resolution']
                args={'project_id':project,'workflow_id':preview['workflow_id'],'expected_revision':preview['revision'],
                      'mesh_mask_sha256':preview['mesh_review']['mask_sha256'],
                      'proposal_sha256':preview['proposal_sha256']}
                assert (await call('scan_cleaning_confirm',{**args,'confirmed':False}))['status']=='NEEDS_CONFIRMATION'
                result=await call('scan_cleaning_confirm',{**args,'confirmed':True})
                assert result['candidate_created'] and result['validation']['status']=='OPEN_SURFACE'
                assert result['step_path'] and result['unknown_regions']
                status=await call('scan_cleaning_status',{'project_id':project,'workflow_id':preview['workflow_id']})
                assert status['proposal']['candidate_id']==result['candidate_id']
                step_artifact=next(item for item in status['artifacts'] if item['kind']=='model.step')
                assert 'path' not in step_artifact
                assert store.path(project,step_artifact['relative_path']).resolve()==Path(result['step_path']).resolve()
                assert hashlib.sha256(Path(result['step_path']).read_bytes()).hexdigest()==step_artifact['sha256']
    anyio.run(run)


@pytest.mark.parametrize('fixture', [subdivided_mesh, edge_split_mesh], ids=['four-triangles', 'two-triangles'])
def test_rotational_review_and_step_in_browser(tmp_path, monkeypatch, fixture):
    import os
    import socket
    import subprocess
    import sys
    import time
    import httpx
    import pytest
    playwright=pytest.importorskip('playwright.sync_api');chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces,_=fixture()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=2,radius=.5),
                                   trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'rotational-ui.stl';source.export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'scanner units')
    proposal=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'ROTATIONAL_AXIS',cal['revision'],
        gizmo='line',axis_origin=[0,0,0],axis_direction=[0,0,1])
    assert proposal['mesh_review']['mask_sha256']
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'rotation-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path),'--port',str(port)],
        cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(base+'/health',timeout=1,trust_env=False).status_code==200:break
            except httpx.TransportError:pass
            time.sleep(.1)
        else:pytest.fail('server did not start')
        with playwright.sync_playwright() as pw:
            from test_browser_gui import wait_for_browser_condition
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page(accept_downloads=True);page.goto(base+'/studio/')
            open_existing_project_in_browser(page, project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#scan-cleaning-panel > summary').click()
            page.get_by_text('Pokračovat v rozpracovaném návrhu',exact=True).click()
            page.locator('#clean-history-refresh').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-history').options.length > 1")
            page.locator('#clean-history').select_option(proposal['workflow_id'])
            preview_url=f'{base}/api/v1/projects/{project}/assets/{scan["asset_id"]}/preview'
            with page.expect_response(
                lambda response: response.url.startswith(f'{preview_url}?') and 'scan_frame=true' in response.url,
                timeout=60000,
            ) as preview_response_info:
                page.locator('#clean-history-load').click()
            preview_response=preview_response_info.value
            assert preview_response.status==200,preview_response.text()
            preview_doc=preview_response.json()
            assert preview_doc['status']=='PREVIEW_ONLY' and preview_doc['display_point_count']>0
            page.locator('#clean-comparison').wait_for(state='visible',timeout=5000)
            assert page.locator('#clean-axis-gizmo').input_value()=='line'
            assert 'Bod osy' in page.locator('#clean-axis-center').inner_text()
            assert 'odhad' in page.locator('#clean-review').inner_text()
            assert page.locator('#clean-accept').is_disabled()
            page.locator('#clean-show-after').click()
            page.locator('#clean-confirm-faces').check();page.locator('#clean-confirm').check()
            page.locator('#clean-accept').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-download').textContent.includes('otevřený povrch')",timeout=30000)
            with page.expect_download() as downloaded:page.locator('#clean-download a').click()
            step=tmp_path/'rotational-result.step';downloaded.value.save_as(step)
            import cadquery as cq
            shape=cq.importers.importStep(str(step)).val()
            assert shape.isValid() and len(shape.Faces())==len(source.faces)+1
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
