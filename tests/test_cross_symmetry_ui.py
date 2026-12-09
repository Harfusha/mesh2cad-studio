import os
import re
import importlib.util
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from conftest import ROOT, find_chrome, open_existing_project_in_browser, select_saved_scan_in_browser
from test_browser_gui import wait_for_browser_condition
from scan2cad_recovery import mcp_server
from scan2cad_recovery.importers import write_binary_ply
from test_cross_symmetry import rectangle_cloud
from test_scan_cleaning_mcp import _project_with_scans
pytestmark = pytest.mark.browser


def test_cross_mesh_evidence_remains_an_estimated_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import trimesh  # type: ignore[import-not-found]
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
            open_existing_project_in_browser(page, project)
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


def test_cross_review_can_create_open_step_in_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
            open_existing_project_in_browser(page, project)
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
            import cadquery as cq  # type: ignore[import-not-found]
            shape=cq.importers.importStep(str(step)).val()
            assert shape.isValid() and len(shape.Faces())==len(faces)+1
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


def test_dense_cross_preview_shows_reduction_or_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
            open_existing_project_in_browser(page, project)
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


def test_mirror_cross_is_distinct_and_adjustable_in_studio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
            open_existing_project_in_browser(page, project)
            select_saved_scan_in_browser(page, scan['asset_id'])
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
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('Orientační shoda:')")
            assert page.locator('#clean-sector-review').locator('.wizard-card').count() == 4
            assert page.locator('#clean-axis-center').inner_text() != previous
            assert 'záměrně nesouměrné' in page.locator('#clean-review').inner_text()
            assert page.locator('#clean-symmetry-map-controls').is_visible()
            page.locator('#clean-symmetry-map-confirm').click()
            assert not page.locator('#clean-symmetry-map-confirm').is_checked()
            assert 'měřítko v mm' in page.locator('#clean-review').inner_text()
            handle = page.locator('#scan-axis-overlay [data-axis-drag-handle]')
            assert handle.is_visible()
            handle.scroll_into_view_if_needed()
            origin_before = page.evaluate('window.scan2cadViewer.symmetryAxis.origin')
            box = handle.bounding_box(); assert box is not None
            page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            page.mouse.down(); page.mouse.move(box['x'] + box['width'] / 2 + 25, box['y'] + box['height'] / 2 + 10, steps=5); page.mouse.up()
            origin_after_drag = page.evaluate('window.scan2cadViewer.symmetryAxis.origin')
            assert origin_after_drag != origin_before
            handle.focus(); page.keyboard.press('ArrowRight')
            assert page.evaluate('window.scan2cadViewer.symmetryAxis.origin') != origin_after_drag
            assert page.evaluate('window.scan2cadViewer.proposalCount') == 0
            mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'test scanner units')
            page.reload()
            open_existing_project_in_browser(page, project)
            select_saved_scan_in_browser(page, scan['asset_id'])
            page.locator('#scan-cleaning-panel > summary').click()
            page.locator('#cleaning-kind').select_option('symmetry')
            page.locator('#clean-symmetry-mode').select_option('MIRROR_CROSS')
            page.get_by_text('Chránit oblast dílu před úpravou', exact=True).click()
            for key, value in {'x': '100', 'y': '100', 'z': '100', 'radius': '0.5'}.items():
                page.locator('#clean-ex-' + key).fill(value)
            page.locator('#clean-add-exclusion').click()
            assert page.locator('#clean-exclusions-list li').count() == 1
            page.locator('#clean-propose').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('Orientační shoda:')")
            assert page.locator('#clean-symmetry-map-controls').is_visible()
            page.locator('#clean-symmetry-map-confirm').click()
            assert not page.locator('#clean-symmetry-map-confirm').is_checked()
            assert 'známým rozlišením' in page.locator('#clean-review').inner_text()
            page.evaluate("""() => {
                window.scan2cadViewer.setPreview({status:'PREVIEW_ONLY',units:'mm',sampling_resolution_mm:.1,
                  display_points:[[1.05,0,0],[-1,0,0],[.5,1,0]],
                  bounds:{min:[-1,0,0],max:[1.05,1,0],extents:[2.05,1,0]},total_sampled_surface_points:3});
                window.scan2cadViewer.setSymmetryHeatmap({mode:'MIRROR_PLANE',plane:{point:[0,0,0],normal:[1,0,0]}});
            }""")
            page.locator('#viewer-layer-options').evaluate('(element) => { element.open = true; }')
            assert page.locator('#viewer-heatmap-mode').input_value() == 'symmetry'
            legend = page.locator('#viewer-heatmap-legend')
            assert 'mm' in legend.text_content()
            assert '2 porovnáno, 1 neznámé' in legend.text_content()
            legends = page.evaluate("""() => {
                const viewer=window.scan2cadViewer,legend=document.querySelector('#viewer-heatmap-legend');
                const set=(points,options)=>{
                  viewer.setPreview({status:'PREVIEW_ONLY',units:'mm',sampling_resolution_mm:.1,display_points:points,
                    bounds:{min:[-1, -1, 0],max:[1, 1, 0],extents:[2, 2, 0]},total_sampled_surface_points:points.length});
                  viewer.setSymmetryHeatmap(options);return legend.textContent;
                };
                return {
                  cross:set([[1,1,0],[-1,1,0],[1,-1,0],[-1,-1,0]],{mode:'MIRROR_CROSS',cross:{origin:[0,0,0],normals:[[1,0,0],[0,1,0]]}}),
                  rotation:set([[1,0,0],[0,1,0],[-1,0,0],[0,-1,0]],{mode:'ROTATIONAL_AXIS',axis:{origin:[0,0,0],direction:[0,0,1]}}),
                  excluded:set([[1,0,0],[-1,0,0]],{mode:'MIRROR_PLANE',plane:{point:[0,0,0],normal:[1,0,0]},exclusions:[{center:[1,0,0],radius:.1}]})
                };
            }""")
            assert '4 porovnáno, 0 neznámé' in legends['cross']
            assert '4 porovnáno, 0 neznámé' in legends['rotation']
            assert '0 porovnáno, 2 neznámé' in legends['excluded']
            page.evaluate("""() => {
                const mode = document.querySelector('#viewer-heatmap-mode');
                mode.value = 'scan'; mode.dispatchEvent(new Event('change', {bubbles:true}));
            }""")
            assert legend.evaluate('(element) => element.hidden')
            page.evaluate("""() => {
                const mode = document.querySelector('#viewer-heatmap-mode');
                mode.value = 'symmetry'; mode.dispatchEvent(new Event('change', {bubbles:true}));
            }""")
            assert not legend.evaluate('(element) => element.hidden')
            page.evaluate("window.scan2cadViewer.setAxisGizmo({origin:[0,0,0],direction:[0,0,1],gizmo:'line'})")
            assert page.locator('#viewer-heatmap-mode option[value="symmetry"]').is_disabled()
            assert legend.evaluate('(element) => element.hidden')
            page.evaluate("window.scan2cadViewer.setPreview({status:'PREVIEW_ONLY',units:'mm',sampling_resolution_mm:.1,display_points:[[0,0,0]],bounds:{min:[0,0,0],max:[0,0,0],extents:[0,0,0]},total_sampled_surface_points:1})")
            assert page.locator('#viewer-heatmap-mode option[value="symmetry"]').is_disabled()
            assert legend.evaluate('(element) => element.hidden')
            page.evaluate("""() => {
                const ply='ply\\nformat ascii 1.0\\nelement vertex 2\\nproperty float x\\nproperty float y\\nproperty float z\\nproperty uchar red\\nproperty uchar green\\nproperty uchar blue\\nend_header\\n0 0 0 0 0 127\\n1 0 0 255 0 0\\n';
                const parsed=window.Scan2CADDeviationHeatmap.parseDeviationPly(new TextEncoder().encode(ply));
                window.scan2cadViewer.setDeviationAvailable(true);
                window.scan2cadViewer.setDeviationHeatmap(parsed);
            }""")
            assert page.locator('#viewer-heatmap-mode').input_value() == 'deviation'
            assert 'CAD–sken [mm]' in legend.text_content()
            page.evaluate('window.scan2cadViewer.setDeviationAvailable(false)')
            assert page.locator('#viewer-heatmap-mode option[value="deviation"]').is_disabled()

            software_page = browser.new_page()
            software_page.add_init_script("""(() => {
                const original=HTMLCanvasElement.prototype.getContext;
                HTMLCanvasElement.prototype.getContext=function(kind,...args){
                  if(kind==='webgl2'){window.__webglBlocked=true;return null;}
                  return original.call(this,kind,...args);
                };
            })()""")
            software_page.goto(base + '/studio/')
            open_existing_project_in_browser(software_page, project)
            software_page.evaluate("""() => {
                const viewer=window.scan2cadViewer;
                viewer.setPreview({status:'PREVIEW_ONLY',units:'mm',sampling_resolution_mm:.1,
                  display_points:[[0,0,0],[1,0,0],[-1,0,0],[.3,.4,0]],
                  bounds:{min:[-1,-1,0],max:[1,1,0],extents:[2,2,0]},total_sampled_surface_points:4});
                viewer.startPointSelection(point=>{window.__pickedPoint=point;return false;});
                viewer.setSymmetryHeatmap({mode:'MIRROR_PLANE',plane:{point:[0,0,0],normal:[1,0,0]}});
            }""")
            software_page.locator('#viewer-layer-options').evaluate('(element) => { element.open = true; }')
            assert software_page.evaluate('window.__webglBlocked')
            canvas_box=software_page.locator('#scan-viewport').bounding_box()
            assert canvas_box is not None
            software_page.locator('#scan-viewport').click(position={'x':canvas_box['width']/2,'y':canvas_box['height']/2})
            assert software_page.evaluate('Array.isArray(window.__pickedPoint)')
            colors = software_page.evaluate("""() => {
                const canvas=document.querySelector('#scan-viewport'),ctx=canvas.getContext('2d');
                const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
                const count=(r,g,b)=>{let n=0;for(let i=0;i<pixels.length;i+=4)if(pixels[i]===r&&pixels[i+1]===g&&pixels[i+2]===b)n++;return n;};
                return {known:count(37,99,235),unknown:count(156,163,175),selected:count(255,230,38)};
            }""")
            assert colors['known'] > 0 and colors['unknown'] > 0 and colors['selected'] > 0, {
                'counts': colors,
                'legend': software_page.locator('#viewer-heatmap-legend').inner_text(),
                'mode': software_page.locator('#viewer-heatmap-mode').input_value(),
            }
            software_page.evaluate("""() => {
                const mode = document.querySelector('#viewer-heatmap-mode');
                mode.value = 'scan'; mode.dispatchEvent(new Event('change', {bubbles:true}));
            }""")
            software_page.wait_for_function("""() => {
                const c=document.querySelector('#scan-viewport'),p=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                for(let i=0;i<p.length;i+=4)if(p[i]===255&&p[i+1]===230&&p[i+2]===38)return true;return false;
            }""")
            software_page.close()
            browser.close()
    finally:
        server.terminate(); server.wait(timeout=10)
