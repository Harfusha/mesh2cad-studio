import os
import re
import importlib.util
import socket
import subprocess
import sys
import time

import httpx
import pytest

from conftest import ROOT, find_chrome
from test_browser_gui import wait_for_browser_condition
from scan2cad_recovery import mcp_server
from scan2cad_recovery.importers import write_binary_ply
from test_cross_symmetry import rectangle_cloud
from test_scan_cleaning_mcp import _project_with_scans
pytestmark = pytest.mark.browser


def test_cross_mesh_evidence_remains_an_estimated_preview(tmp_path, monkeypatch):
    import trimesh
    from test_cross_mesh_evidence import mesh
    playwright=pytest.importorskip('playwright.sync_api');chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces=mesh();path=tmp_path/'mesh.stl'
    trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    proposal=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',scan['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    assert proposal['mesh_review']['added_face_count']==1
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'cross-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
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
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page();page.goto(base+'/studio/')
            page.locator('#advanced-tools-section > summary').click();page.locator('#refresh-projects').click()
            page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#scan-cleaning-panel > summary').click()
            page.get_by_text('Pokračovat v rozpracovaném návrhu',exact=True).click()
            page.locator('#clean-history-refresh').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-history').options.length > 1")
            page.locator('#clean-history').select_option(proposal['workflow_id']);page.locator('#clean-history-load').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-consensus-review').textContent.includes('možných ploch')")
            assert 'povrch zůstává neznámý' in page.locator('#clean-consensus-review').inner_text()
            assert 'nejde o naskenovaná data' in page.locator('#scan-viewport-status').inner_text()
            assert page.locator('#clean-accept').is_disabled()
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


def test_cross_review_can_create_open_step_in_browser(tmp_path,monkeypatch):
    import trimesh
    from test_cross_mesh_evidence import mesh
    playwright=pytest.importorskip('playwright.sync_api');chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces=mesh();path=tmp_path/'mesh.stl';trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'test scanner units')
    proposal=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',cal['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    assert proposal['mesh_review']['status']=='REVIEW_REQUIRED'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'cross-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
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
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page();page.goto(base+'/studio/')
            page.locator('#advanced-tools-section > summary').click();page.locator('#refresh-projects').click()
            page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#scan-cleaning-panel > summary').click()
            page.get_by_text('Pokračovat v rozpracovaném návrhu',exact=True).click()
            page.locator('#clean-history-refresh').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-history').options.length > 1")
            page.locator('#clean-history').select_option(proposal['workflow_id']);page.locator('#clean-history-load').click()
            page.locator('#clean-comparison').wait_for(state='visible',timeout=20000)
            assert page.locator('#clean-accept').is_disabled()
            assert 'odhad' in page.locator('#clean-review').inner_text()
            page.locator('#clean-show-after').click()
            page.locator('#clean-confirm-faces').check();page.locator('#clean-confirm').check()
            page.locator('#clean-accept').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-download').textContent.includes('otevřený povrch')", timeout=30000)
            assert 'STEP' in page.locator('#clean-download').inner_text()
            with page.expect_download() as downloaded:
                page.locator('#clean-download a').click()
            step=tmp_path/'cross-result.step';downloaded.value.save_as(step)
            import cadquery as cq
            shape=cq.importers.importStep(str(step)).val()
            assert shape.isValid() and len(shape.Faces())==len(faces)+1
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


def test_dense_cross_preview_shows_reduction_or_fails_closed(tmp_path,monkeypatch):
    import trimesh
    from test_cross_mesh_evidence import mesh
    playwright=pytest.importorskip('playwright.sync_api');chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    vertices,faces=mesh()
    source=trimesh.util.concatenate((trimesh.creation.icosphere(subdivisions=5),
                                     trimesh.Trimesh(vertices=vertices,faces=faces,process=False)))
    path=tmp_path/'dense.stl';source.export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'test scanner units')
    proposal=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',cal['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    if importlib.util.find_spec('pymeshlab') is None:
        assert proposal['mesh_review']['status']=='UNAVAILABLE'
        assert 'PyMeshLab' in proposal['mesh_review']['reason']
        assert proposal['candidate_created'] is False
        return
    assert proposal['mesh_review']['status']=='REVIEW_REQUIRED', proposal['mesh_review']
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'cross-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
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
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page();page.goto(base+'/studio/')
            page.locator('#advanced-tools-section > summary').click();page.locator('#refresh-projects').click()
            page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#scan-cleaning-panel > summary').click()
            page.get_by_text('Pokračovat v rozpracovaném návrhu',exact=True).click()
            page.locator('#clean-history-refresh').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-history').options.length > 1")
            page.locator('#clean-history').select_option(proposal['workflow_id']);page.locator('#clean-history-load').click()
            page.locator('#clean-comparison').wait_for(state='visible',timeout=30000)
            text=page.locator('#clean-review').inner_text()
            assert 'zjednodušena' in text and 'odhad' in text and 'nikoli kalibrované měření' in text
            assert page.locator('#clean-accept').is_disabled()
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


def test_mirror_cross_is_distinct_and_adjustable_in_studio(tmp_path, monkeypatch):
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if chrome is None:
        pytest.skip('Chromium unavailable')
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    points, _ = rectangle_cloud(17, (4, -2, .4))
    path = tmp_path / 'rectangle.ply'; write_binary_ply(path, points[:-1])
    scan = mcp_server.project_add_scan(project, str(path), 3)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    token = 'cross-ui-' + 'x' * 40
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path), '--port', str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(base + '/health', timeout=1, trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(.1)
        else:
            pytest.fail('server did not start')
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True)
            page = browser.new_page()
            page.goto(base + '/studio/')
            page.locator('#advanced-tools-section > summary').click()
            page.locator('#refresh-projects').click()
            page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#asset-list').select_option(scan['asset_id'])
            page.locator('#scan-cleaning-panel > summary').click()
            page.locator('#cleaning-kind').select_option('symmetry')
            page.locator('#clean-symmetry-mode').select_option('MIRROR_CROSS')
            assert not page.locator('#clean-axis-gizmo-label').is_visible()
            page.locator('#clean-propose').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('čtyř')")
            assert page.locator('#clean-axis-controls').is_visible()
            assert page.locator('#clean-sector-review').locator('.wizard-card').count() == 4
            assert 'společných čtveřic' in page.locator('#clean-consensus-review').inner_text()
            assert re.search(r'Dalších [1-9][0-9]* míst', page.locator('#clean-consensus-review').inner_text())
            assert 'Oranžově' in page.locator('#scan-viewport-status').inner_text()
            assert 'odhad' in page.locator('#scan-viewport-status').inner_text()
            assert page.evaluate('window.scan2cadViewer.proposalCount') > 0
            assert 'CAD' in page.locator('#clean-review').inner_text()
            assert not page.locator('#clean-confirm-wrap').is_visible()
            assert page.locator('#clean-accept').is_disabled()
            previous = page.locator('#clean-axis-center').inner_text()
            page.locator('#clean-axis-rz').fill('1')
            assert page.evaluate('window.scan2cadViewer.proposalCount') == 0
            assert 'přepočítat' in page.locator('#scan-viewport-status').inner_text()
            assert 'přepočítat' in page.locator('#clean-consensus-review').inner_text()
            page.locator('#clean-adjust').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('Orientační skóre')")
            assert page.locator('#clean-sector-review').locator('.wizard-card').count() == 4
            assert page.locator('#clean-axis-center').inner_text() != previous
            assert 'záměrně nesouměrné' in page.locator('#clean-review').inner_text()
            browser.close()
    finally:
        server.terminate(); server.wait(timeout=10)
