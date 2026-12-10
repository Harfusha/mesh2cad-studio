"""Real Chromium DOM click-through; HTTP is bridged outside browser sandbox.

This environment prohibits Chromium loopback navigation. We deliberately use a
Playwright exposed binding to send the browser UI's fetch requests to an actual
Uvicorn server. This exercises UI actions and API/worker/database integration,
but does NOT qualify as direct network/browser or native Windows acceptance.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
import re
from urllib.parse import urlsplit
from pathlib import Path
from typing import Any, cast
import httpx
import pytest
from PIL import Image
from conftest import (
    ROOT, PLY, find_chrome, create_project_in_browser,
    open_model_workflow_in_browser, select_saved_project_in_browser, upload_files_in_browser,
    reveal_studio_control, show_sources_in_browser, prepare_model_in_browser, build_model_in_browser,
    wait_for_photo_annotation_image, wait_for_browser_condition,
)
from scan2cad_recovery.importers import write_binary_ply
pytestmark = pytest.mark.browser


def test_chromium_gui_with_same_origin_session(tmp_path: Path) -> None:
    import trimesh
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    token='browser-e2e-token-'+'b'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=85,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                context=browser.new_context(accept_downloads=True,viewport={'width':1280,'height':960})
                def ui_page() -> Any:
                    page=context.new_page()
                    page.goto(base+'/studio/')
                    page.locator('#studio-language').select_option('cs')
                    assert page.locator('#studio-mode-toggle').count() == 0
                    assert page.locator('#projects-overview').is_visible()
                    assert page.locator('#editor-panel').is_hidden()
                    page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                    assert page.locator('#projects-overview').is_visible()
                    page.set_default_timeout(30_000)
                    return page
                basic_page=ui_page()
                assert not basic_page.locator('#advanced-tools-section').evaluate('(node) => node.open')
                basic_page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Projekty').click()
                basic_page.locator('#projects-overview-name').fill('GUI Basic wizard')
                basic_page.locator('#projects-overview-create button[type="submit"]').click()
                basic_page.locator('#project').filter(has_text='revize 0').wait_for(state='attached')
                basic_page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                assert basic_page.locator('#wizard-step-1').is_visible()
                assert not basic_page.locator('#wizard-source-options').evaluate('(node) => node.open')
                assert not basic_page.locator('#wizard-design-options').evaluate('(node) => node.open')
                progress=basic_page.locator('#wizard-step-3 .pipeline-checklist li')
                assert progress.count()==7
                assert basic_page.locator('#wizard-reconstruction-pause').count()==1
                assert basic_page.locator('#wizard-reconstruction-resume').count()==1
                assert basic_page.locator('#wizard-reconstruction-cancel').count()==1
                assert 'Úloha se bezpečně zastaví' in basic_page.locator('#wizard-step-3').text_content()
                assert basic_page.locator('#wizard-reconstruction-status').get_attribute('aria-live')=='polite'
                with basic_page.expect_file_chooser() as chooser:
                    basic_page.locator('#wizard-dropzone').click()
                chooser.value.set_files(str(PLY))
                wait_for_browser_condition(basic_page, "document.querySelector('#wizard-stat-name').textContent.includes(name)",arg=Path(PLY).name)
                basic_page.locator('.wizard-scale-preset[data-unit="mm"]').click()
                basic_page.wait_for_function("() => document.querySelector('#wizard-prepare-btn')?.disabled === false", timeout=15_000)
                assert basic_page.locator('#wizard-prepare-btn').is_enabled()
                assert not basic_page.locator('#advanced-tools-section').evaluate('(node) => node.open')
                build_model_in_browser(basic_page)
                basic_page.locator('#wizard-step-3').wait_for(state='visible', timeout=85_000)
                assert not basic_page.locator('#advanced-tools-section').evaluate('(node) => node.open')
                basic_page.close()
                page=ui_page()
                nav=page.get_by_role('navigation',name='Hlavní navigace')
                assert nav.get_by_role('link').all_text_contents()==['Projekty','Pracovní prostor','Nastavení']
                nav.get_by_role('link',name='Projekty').click()
                page.locator('#projects-overview-name').fill('Workspace layout')
                page.locator('#projects-overview-create button[type="submit"]').click()
                page.locator('#editor-panel').wait_for(state='visible')
                nav.get_by_role('link',name='Pracovní prostor').click()
                assert page.locator('#editor-panel').is_visible()
                assert page.locator('#pipeline-wizard').is_visible()
                layout_evidence = Path(os.environ.get('SCAN2CAD_LAYOUT_EVIDENCE_DIR', str(tmp_path / 'layout-evidence')))
                layout_evidence.mkdir(parents=True, exist_ok=True)
                advanced_panel = page.locator('#advanced-tools-section')
                if advanced_panel.evaluate('(node) => node.open'):
                    advanced_panel.locator(':scope > summary').click()
                assert not advanced_panel.evaluate('(node) => node.open')
                assert page.locator('#editor-sidebar').is_hidden()
                show_sources_in_browser(page)
                for width, height in ((1366, 768), (1920, 1080)):
                    page.set_viewport_size({'width': width, 'height': height})
                    assert page.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
                    page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; window.scrollTo(0,0); }")
                    assert page.evaluate('window.scrollY') == 0
                    page.screenshot(path=str(layout_evidence / f'{width}x{height}-editor.png'))
                    nav.get_by_role('link',name='Projekty').click()
                    assert page.locator('#projects-overview').is_visible()
                    assert page.locator('#projects-overview-create').is_visible()
                    assert page.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
                    page.evaluate("() => { document.documentElement.style.scrollBehavior='auto'; window.scrollTo(0,0); }")
                    assert page.evaluate('window.scrollY') == 0
                    page.screenshot(path=str(layout_evidence / f'{width}x{height}-projects.png'))
                    nav.get_by_role('link',name='Pracovní prostor').click()
                    assert page.locator('#editor-panel').is_visible()
                    columns = page.locator('#editor-workspace').evaluate("""node => {
                      const rect=selector=>node.querySelector(selector).getBoundingClientRect();
                      return {tracks:getComputedStyle(node).gridTemplateColumns.trim().split(/\\s+/).length,
                        left:rect('.editor-sidebar'),center:rect('.editor-main-column'),right:rect('.editor-inspector')};
                    }""")
                    assert columns['tracks'] == 5 and columns['center']['width'] > columns['left']['width'], columns
                    assert columns['left']['right'] <= columns['center']['x'] <= columns['right']['x'], columns
                page.locator('#workspace-stage-tools').click()
                assert advanced_panel.evaluate('(node) => node.open')
                nav.get_by_role('link',name='Projekty').click()
                assert page.locator('#projects-overview').is_visible()
                assert not page.locator('#editor-panel').is_visible()
                nav.get_by_role('link',name='Nastavení').click()
                assert page.locator('#studio-settings-panel').is_visible()
                page.set_viewport_size({'width':1280,'height':720})
                theme_tokens=page.evaluate("""() => {
                  const style=getComputedStyle(document.documentElement);
                  return {space:style.getPropertyValue('--studio-space-3').trim(),
                    background:style.getPropertyValue('--studio-color-app').trim(),
                    colorScheme:style.colorScheme};
                }""")
                assert theme_tokens['space'] and theme_tokens['background'] and theme_tokens['colorScheme']=='light'
                nav.get_by_role('link',name='Pracovní prostor').click()
                workspace=page.locator('#editor-workspace')
                assert workspace.count()==1
                columns=workspace.evaluate("""node => {
                  const rect=selector=>node.querySelector(selector).getBoundingClientRect();
                  return {display:getComputedStyle(node).display,
                        tracks:(getComputedStyle(node).gridTemplateColumns.match(/minmax\\([^)]*\\)|[^\\s]+/g)||[]).length,
                    left:rect('.editor-sidebar'),center:rect('.editor-main-column'),right:rect('.editor-inspector')};
                }""")
                assert columns['display']=='grid' and columns['tracks']==5
                assert 210<=columns['left']['width']<=360, columns
                assert columns['center']['width']>columns['left']['width']
                assert 300<=columns['right']['width']<=360
                assert columns['left']['right']<=columns['center']['x']<=columns['right']['x']
                right_resizer=page.locator('#editor-right-resizer')
                initial_width=int(right_resizer.get_attribute('aria-valuenow'))
                right_resizer.focus()
                page.keyboard.press('ArrowRight')
                assert int(right_resizer.get_attribute('aria-valuenow'))<initial_width
                page.set_viewport_size({'width':640,'height':720})
                assert workspace.evaluate("node => getComputedStyle(node).gridTemplateColumns.trim().split(/\\s+/).length")==1
                drawer=page.locator('#jobs-diagnostics-drawer')
                page.wait_for_function("() => document.querySelector('#jobs-diagnostics-drawer')?.open === false", timeout=5_000)
                assert not drawer.evaluate('(node) => node.open')
                drawer.locator('summary').click()
                assert drawer.evaluate('(node) => node.open') and page.locator('#log').is_visible()
                drawer.locator('summary').click()
                assert not drawer.evaluate('(node) => node.open')
                page.set_viewport_size({'width':1280,'height':960})
                create_project_in_browser(page, 'GUI E2E recovery')
                recovery_project_id=page.locator('#project-list').input_value()
                nav.get_by_role('link',name='Pracovní prostor').click()
                upload_files_in_browser(page, str(PLY))
                wait_for_browser_condition(page, "name => document.querySelector('#wizard-stat-name').textContent.includes(name)",arg=Path(PLY).name)
                assert 'SHA-256' not in page.locator('#wizard-step-2').text_content()
                assert page.locator('#wizard-reference-photo-input').get_attribute('multiple') is not None
                reference_photo=tmp_path/'front-reference.jpg'
                Image.new('RGB',(1280,960),(18,42,63)).save(reference_photo,format='JPEG')
                page.locator('#wizard-reference-photo-input').set_input_files(str(reference_photo))
                wait_for_browser_condition(page, "document.querySelector('#wizard-reference-photos img')?.alt.includes('front-reference.jpg')")
                assert 'Fotografie slouží jako vizuální podklad' in page.locator('#wizard-step-2').text_content()
                assert 'Neurčují měřítko ani nemění tvar modelu' in page.locator('#wizard-step-2').text_content()
                page.locator('#wizard-custom-scale-toggle').click()
                page.locator('#wizard-custom-scale-input').fill('1')
                page.locator('#wizard-custom-scale-reference').fill('Přibližný celkový rozměr 138 × 58 × 11 mm')
                assert page.locator('#wizard-prepare-btn').is_disabled()
                assert page.locator('#wizard-scale-estimate-warning').is_visible()
                page.locator('#wizard-custom-scale-toggle').click()
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Nastavení').click()
                page.reload()
                assert page.locator('#settings-view').is_visible()
                assert page.locator('#advanced-tools-section').is_hidden()
                assert page.locator('#studio-settings-panel').is_visible()
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Projekty').click()
                page.locator('#projects-overview-refresh').click()
                page.locator('.projects-overview-card').filter(has_text='GUI E2E recovery').get_by_role('button').click()
                page.locator('#editor-panel').wait_for(state='visible')
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
                reveal_studio_control(page, '#asset-list').select_option(index=1)
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display !== 'none'",timeout=5_000)
                wait_for_browser_condition(page, "document.querySelector('#wizard-reference-photos img')?.alt.includes('front-reference.jpg')",timeout=5_000)
                reveal_studio_control(page, '#reference').fill('synthetic-fixture')
                reveal_studio_control(page, '#cal-confirm').check()
                reveal_studio_control(page, '#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 3')")
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                page.locator('#reference-compare > summary').click()
                assert page.locator('#photo-correspondence-controls').is_hidden()
                reveal_studio_control(page, '#photo-annotation-input-mode').select_option('polygon')
                wait_for_photo_annotation_image(page)
                canvas=page.locator('#photo-annotation-canvas')
                bounds=canvas.bounding_box()
                for x,y in [(0.15,0.2),(0.8,0.2),(0.65,0.8)]:
                    canvas.click(position={'x':bounds['width']*x,'y':bounds['height']*y})
                assert '3' in page.locator('#photo-annotation-status').text_content()
                reveal_studio_control(page, '#photo-annotation-input-mode').select_option('correspondence')
                wait_for_browser_condition(page, "document.querySelector('#photo-correspondence-asset').options.length > 1")
                reveal_studio_control(page, '#photo-correspondence-asset').select_option(index=1)
                reveal_studio_control(page, '#scan-view-load').click()
                wait_for_browser_condition(page, "window.scan2cadViewer")
                page.locator('#photo-correspondence-pick-point').wait_for(state='visible', timeout=10_000)
                reveal_studio_control(page, '#photo-correspondence-pick-point').click()
                assert page.locator('#photo-correspondence-cancel-point').is_visible()
                reveal_studio_control(page, '#photo-correspondence-cancel-point').click()
                assert 'Výběr bodu zrušen.' in page.locator('#photo-correspondence-point-status').text_content()
                reveal_studio_control(page, '#photo-correspondence-pick-point').click()
                scan_canvas=page.locator('#scan-viewport')
                scan_bounds=scan_canvas.bounding_box()
                scan_canvas.click(position={'x':scan_bounds['width']*0.5,'y':scan_bounds['height']*0.5})
                wait_for_browser_condition(page, "document.querySelector('#photo-correspondence-point-status').textContent.includes('Bod vybrán')")
                picked_values=[float(page.locator(f'#photo-correspondence-{axis}').input_value()) for axis in ('x','y','z')]
                assert all(value==value and abs(value)!=float('inf') for value in picked_values)
                canvas.click(position={'x':bounds['width']*0.5,'y':bounds['height']*0.5})
                assert '1 z 6 bodů' in page.locator('#photo-correspondence-count').text_content()
                reveal_studio_control(page, '#photo-annotation-clear').click()
                page.locator('#photo-correspondence-manual > summary').click()
                pose_points=[
                    (-80,-60,-20),(-25,-55,15),(35,-45,-10),(75,-30,25),
                    (-65,10,35),(-15,20,-25),(45,15,10),(85,35,-15),
                    (-50,65,-5),(5,70,30),(55,60,-30),(95,75,20),
                ]
                for x,y,z in pose_points:
                    for axis,value in [('x',x),('y',y),('z',z)]:
                        page.locator(f'#photo-correspondence-{axis}').fill(str(value))
                    image_x=0.5+0.6640625*x/(z+1200.0)
                    image_y=0.5+0.8645833333333334*y/(z+1200.0)
                    canvas.click(position={'x':bounds['width']*image_x,
                                           'y':bounds['height']*image_y})
                assert '12 z 6 bodů' in page.locator('#photo-correspondence-count').text_content()
                assert page.locator('#photo-annotation-save').is_enabled()
                reveal_studio_control(page, '#photo-annotation-save').click()
                wait_for_browser_condition(page, "document.querySelector('#photo-annotation-status').textContent.includes('Označení uloženo')")
                saved_annotation=page.evaluate("""async () => {
                    const project=document.querySelector('#project-list').value;
                    const photo=document.querySelector('#reference-compare').dataset.photoId;
                    const response=await fetch(`/api/v1/projects/${project}/reference-photos/${photo}/annotations`);
                    const result=await response.json();return result.annotations[result.annotations.length-1];
                }""")
                assert len(saved_annotation['scan_correspondences'])==12
                assert saved_annotation['geometry_link_status']=='PENDING_CAMERA_POSE'
                assert saved_annotation['projection_status']=='NOT_REGISTERED'
                project_revision_before_pose=page.locator('#project').text_content()
                reveal_studio_control(page, '#photo-camera-pose-estimate').click()
                wait_for_browser_condition(page, "document.querySelector('#photo-camera-pose-result').hidden===false")
                assert 'Poloha kamery je připravena ke kontrole.' in page.locator('#photo-camera-pose-result').text_content()
                assert 'Odhad spolehlivosti:' in page.locator('#photo-camera-pose-result').text_content()
                assert page.locator('#project').text_content()==project_revision_before_pose
                confirm_button=page.locator('#photo-camera-pose-confirm')
                assert confirm_button.is_visible() and confirm_button.is_enabled()
                confirm_button.click()
                wait_for_browser_condition(page, "document.querySelector('#photo-annotation-status').textContent.includes('Poloha kamery je potvrzena')")
                assert page.locator('#project').text_content()!=project_revision_before_pose
                project_revision_after_confirmation=page.locator('#project').text_content()
                wait_for_browser_condition(page, "document.querySelector('#photo-region-project').hidden===false")
                assert page.locator('#photo-region-project').is_visible()
                assert page.locator('#photo-region-project').is_enabled()
                reveal_studio_control(page, '#photo-region-project').click()
                wait_for_browser_condition(page, "document.querySelector('#photo-region-projection-result').hidden===false")
                projection_text=page.locator('#photo-region-projection-result').text_content()
                assert 'Neznámé oblasti fotografie:' in projection_text
                assert 'Neznámé oblasti zůstávají neznámé' in projection_text
                assert page.locator('#project').text_content()==project_revision_after_confirmation
                page.evaluate("""() => {
                    const viewer=window.scan2cadViewer;
                    viewer.setPreview({status:'PREVIEW_ONLY',source_kind:'SCAN_POINT_CLOUD',units:'mm',
                        display_points:[[0,0,0],[10,10,10]],total_sampled_surface_points:2,
                        bounds:{min:[0,0,0],max:[10,10,10],extents:[10,10,10]}});
                    viewer.setGeometryEvidence({schema_version:1,
                        observed_regions:[{point_count:24,triangle_count:0}],
                        inferred_regions:[{}],unknown_regions:[{}],completed_regions:[{}]});
                    viewer.setUnknownRegions([{min:[0,0,0],max:[10,10,10],
                        reason:'UNOBSERVED_SOURCE_SURFACE'}]);
                }""")
                coverage=page.locator('#viewer-geometry-details')
                assert coverage.is_visible()
                assert coverage.get_attribute('open') is None
                coverage.locator('summary').click()
                coverage_counts=coverage.locator('#viewer-geometry-counts').inner_text()
                assert 'Ze skenu máme 24 bodů' in coverage_counts
                assert 'odhadnuté 1, neznámé 1, doplněné 1' in coverage_counts
                assert 'Rozsah zakrytí neznáme' in coverage_counts
                assert 'Čárkovaný obrys' in coverage.locator('#viewer-geometry-note').inner_text()
                coverage.locator('summary').click()
                reveal_studio_control(page, '#analyze').click()
                wait_for_browser_condition(page, "!!document.querySelector('#value-hole_diameter')")
                assert abs(float(page.locator('#value-hole_diameter').input_value())-5)<.01
                reveal_studio_control(page, '#cad-confirm').check()
                reveal_studio_control(page, '#build').click()
                wait_for_browser_condition(page, "document.querySelector('#validation').textContent.includes('INSUFFICIENT_DATA')",timeout=85_000)
                assert page.locator('#downloads a').count()==6
                with page.expect_download() as download:
                    page.locator('#downloads a').filter(has_text='model.step').click()
                file_copy=tmp_path/'via_browser.step';download.value.save_as(file_copy)
                assert file_copy.stat().st_size>2000
                # Edit a locked parameter only with explicit unlock+review.
                reveal_studio_control(page, '#refresh-candidates').click()
                wait_for_browser_condition(page, "document.querySelector('#candidate-list').options.length===2")
                reveal_studio_control(page, '#candidate-list').select_option(index=1)
                candidate_id=page.locator('#candidate-list').input_value()
                with page.expect_response(lambda response:response.request.method=='GET' and response.url.endswith(f'/cad/candidates/{candidate_id}/validate')) as validation_response:
                    reveal_studio_control(page, '#load-candidate').click()
                wait_for_browser_condition(page, "!!document.querySelector('#edit-thickness')")
                assert float(page.locator('#edit-thickness').input_value())==pytest.approx(5.,abs=.001)
                assessment=validation_response.value.json()['result_assessment']
                geometry_label={
                    'VALID_BREP':'Uzavřené těleso','OPEN_SURFACE':'Otevřený povrch',
                    'INSUFFICIENT_DATA':'Nedostatek dat','AMBIGUOUS':'Nejednoznačný výsledek',
                    'FAILED':'Neplatná geometrie','REVIEW_REQUIRED':'Čeká na kontrolu',
                }[assessment['geometry_status']]
                validation_label={
                    'VALID':'Platná','INVALID':'Neplatná',
                    'INSUFFICIENT_DATA':'Nedostatek dat','REVIEW_REQUIRED':'Čeká na kontrolu',
                }[assessment['validation_status']]
                assert f'Geometrie: {geometry_label}. Kontrola: {validation_label}.' in page.locator('#lineage').text_content()
                assessment_case: dict[str, Any] = {}
                def assess_candidate(route: Any) -> None:
                    response=route.fetch()
                    document=response.json()
                    document['result_assessment']={
                        'geometry_status':assessment_case['geometry_status'],
                        'validation_status':assessment_case['validation_status'],
                        'transport_status':'STEP_ROUNDTRIP_VALID',
                        'user_confirmed':False,
                    }
                    route.fulfill(response=response,json=document)
                candidate_route=f'**/cad/candidates/{candidate_id}'
                validation_route=f'{candidate_route}/validate'
                page.route(candidate_route,assess_candidate)
                page.route(validation_route,assess_candidate)
                geometry_statuses=(
                    ('VALID_BREP','Uzavřené těleso'),
                    ('OPEN_SURFACE','Otevřený povrch'),
                    ('INSUFFICIENT_DATA','Nedostatek dat'),
                    ('AMBIGUOUS','Nejednoznačný výsledek'),
                    ('FAILED','Neplatná geometrie'),
                    ('REVIEW_REQUIRED','Čeká na kontrolu'),
                )
                for geometry_status,label in geometry_statuses:
                    assessment_case.update(geometry_status=geometry_status,validation_status='INVALID')
                    reveal_studio_control(page, '#load-candidate').click()
                    page.wait_for_function("labels => document.querySelector('#lineage').textContent.includes('Geometrie: '+labels[0]+'. Kontrola: '+labels[1]+'.')",arg=[label,'Neplatná'])
                    assert page.locator('#candidate-confirm').is_hidden()
                validation_statuses=(
                    ('VALID','Platná',True),
                    ('INVALID','Neplatná',False),
                    ('INSUFFICIENT_DATA','Nedostatek dat',False),
                    ('REVIEW_REQUIRED','Čeká na kontrolu',False),
                )
                for validation_status,label,confirmable in validation_statuses:
                    assessment_case.update(geometry_status='VALID_BREP',validation_status=validation_status)
                    reveal_studio_control(page, '#load-candidate').click()
                    page.wait_for_function("label => document.querySelector('#lineage').textContent.includes('Kontrola: '+label+'.')",arg=label)
                    assert page.locator('#candidate-confirm').is_visible()==confirmable
                page.unroute(candidate_route,assess_candidate)
                page.unroute(validation_route,assess_candidate)
                reveal_studio_control(page, '#cad-view-load').click()
                wait_for_browser_condition(page, "document.querySelector('#cad-feature-select-status').textContent.includes('jednoznačnou vazbou')")
                assert page.locator('#cad-feature-tree button').count()==1
                reveal_studio_control(page, '#cad-feature-select').click()
                assert 'Vyberte plochu modelu nebo odpovídající bod v zarovnaném skenu' in page.locator('#cad-feature-select-status').text_content()
                viewport=page.locator('#scan-viewport');viewport.scroll_into_view_if_needed()
                box=viewport.bounding_box();assert box is not None
                # Hole-wall faces occupy roughly 15–25 px after fitting this model;
                # the previous 11×11 grid left 60 px gaps and could miss every face.
                grid_size=31
                for row in range(grid_size):
                    for column in range(grid_size):
                        viewport.click(position={'x':box['width']*(column+.5)/grid_size,'y':box['height']*(row+.5)/grid_size})
                        if 'Vybráno: plocha' in page.locator('#cad-feature-select-status').text_content():
                            break
                    if 'Vybráno: plocha' in page.locator('#cad-feature-select-status').text_content():
                        break
                assert 'Vybráno: plocha' in page.locator('#cad-feature-select-status').text_content()
                assert page.evaluate("document.activeElement.id==='edit-hole_diameter'")
                assert float(page.locator('#edit-hole_diameter').input_value())==pytest.approx(5.,abs=.001)
                tree_feature=page.locator('#cad-feature-tree button').first
                assert tree_feature.get_attribute('aria-pressed')=='true'
                tree_feature.click()
                assert page.evaluate("document.activeElement.id==='edit-hole_diameter'")
                page.evaluate("""() => {
                    const viewer=window.scan2cadViewer;
                    const featureId=document.querySelector('#cad-feature-tree button').dataset.featureId;
                    viewer.setPreview({status:'PREVIEW_ONLY',units:'mm',frame_id:'SYNTHETIC_PART',sampling_resolution_mm:.1,
                        display_points:[[0,0,0]],total_sampled_surface_points:1,
                        bounds:{min:[-5,-5,-1],max:[5,5,1],extents:[10,10,2]}});
                    viewer.setCadPreview({status:'PREVIEW_ONLY',units:'mm',frame_id:'SYNTHETIC_PART',sampling_resolution_mm_estimate:.1,
                        display_vertices:[[-5,-5,0],[5,-5,0],[0,5,0]],display_faces:[[0,1,2]],
                        display_face_bindings:[{feature_id:featureId,parameter_key:'hole_diameter',label:'Ø6 otvor'}],
                        bounds:{min:[-5,-5,0],max:[5,5,0],extents:[10,10,0]}});
                }""")
                reveal_studio_control(page, '#cad-feature-select').click()
                viewport.click(position={'x':box['width']/2,'y':box['height']/2})
                assert 'oblast skenu odpovídající prvku' in page.locator('#cad-feature-select-status').text_content()
                assert page.evaluate("document.activeElement.id==='edit-hole_diameter' && window.scan2cadViewer.getFeatureScanSelectionCount()===1")
                reveal_studio_control(page, '#edit-hole_diameter').fill('6')
                reveal_studio_control(page, '#unlock-edited').check()
                reveal_studio_control(page, '#rebuild-confirm').check()
                reveal_studio_control(page, '#rebuild').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 8')",timeout=85_000)
                wait_for_browser_condition(page, "document.querySelector('#candidate-list').options.length===3")
                assert page.locator('#candidate-list option').count()==3
                wait_for_browser_condition(page, "document.querySelector('#lineage').textContent.includes('úpravou předchozího modelu')")
                assert 'Kontrola: Platná' in page.locator('#lineage').text_content()
                restored_step=page.locator('#wizard-downloads-grid button.is-primary')
                restored_step.wait_for(state='visible')
                with page.expect_download() as rebuilt_download:
                    restored_step.click()
                updated_file=tmp_path/'rebuilt_via_browser.step'
                rebuilt_download.value.save_as(updated_file)
                import cadquery as cq
                shape=cast(Any, cq.importers.importStep(str(updated_file)).val())
                assert shape.isValid() and len(shape.Solids())==1
                from math import pi
                assert shape.Volume()==pytest.approx(80*40*5-4*pi*3**2*5,abs=.001)
                create_project_in_browser(page, 'GUI E2E recovery')
                wait_for_browser_condition(page, "document.querySelectorAll('#project-list option').length >= 3")
                project_labels=page.locator('#project-list option').all_text_contents()
                assert len(project_labels[1:]) == len(set(project_labels[1:]))
                page.evaluate('window.jumpToWizardStep(1)')
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                reveal_studio_control(page, '#wizard-project-select')
                wait_for_browser_condition(page, "document.querySelectorAll('#wizard-project-select option').length >= 3")
                saved_labels=page.locator('#wizard-project-select option').all_text_contents()
                assert len(saved_labels[1:]) == len(set(saved_labels[1:]))
                page.close()
                # Completely new DOM + JS runtime: persistence must come from SQLite.
                page=ui_page()
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Projekty').click()
                page.locator(f'.projects-overview-card[data-project-id="{recovery_project_id}"]').get_by_role("button").click()
                page.locator('#editor-panel').wait_for(state='visible')
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 8')",timeout=85_000)
                wait_for_browser_condition(page, "document.querySelector('#candidate-list').options.length===3")
                assert page.locator('#candidate-list option').count()==3
                reveal_studio_control(page, '#candidate-list').select_option(index=2)
                reveal_studio_control(page, '#load-candidate').click()
                wait_for_browser_condition(page, "document.querySelector('#lineage').textContent.includes('úpravou předchozího modelu')")
                reveal_studio_control(page, '#load-exports').click()
                restored_step=page.locator('#wizard-downloads-grid button.is-primary')
                restored_step.wait_for(state='visible')
                assert 'Kontrola: Platná' in page.locator('#lineage').text_content()
                with page.expect_download() as rebuilt_download:
                    restored_step.click()
                updated_file=tmp_path/'rebuilt_via_browser.step'
                rebuilt_download.value.save_as(updated_file)
                import cadquery as cq
                shape=cast(Any, cq.importers.importStep(str(updated_file)).val())
                assert shape.isValid() and len(shape.Solids())==1
                from math import pi
                assert shape.Volume()==pytest.approx(80*40*5-4*pi*3**2*5,abs=.001)
                create_project_in_browser(page, 'GUI E2E recovery')
                wait_for_browser_condition(page, "document.querySelectorAll('#project-list option').length >= 3")
                project_labels=page.locator('#project-list option').all_text_contents()
                assert len(project_labels[1:]) == len(set(project_labels[1:]))
                page.evaluate('window.jumpToWizardStep(1)')
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                reveal_studio_control(page, '#wizard-project-select')
                wait_for_browser_condition(page, "document.querySelectorAll('#wizard-project-select option').length >= 3")
                saved_labels=page.locator('#wizard-project-select option').all_text_contents()
                assert len(saved_labels[1:]) == len(set(saved_labels[1:]))
                page.close()
                # Completely new DOM + JS runtime: persistence must come from SQLite.
                page=ui_page()
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Projekty').click()
                page.locator(f'.projects-overview-card[data-project-id="{recovery_project_id}"]').get_by_role("button").click()
                page.locator('#editor-panel').wait_for(state='visible')
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 8')")
                selected_asset = reveal_studio_control(page, '#asset-list').select_option(index=1)[0]
                page.wait_for_function("assetId => state.asset?.asset_id === assetId && document.querySelector('#step-node-3').getAttribute('aria-disabled') === 'false'", arg=selected_asset)
                reveal_studio_control(page, '#load-proposal').click()
                wait_for_browser_condition(page, "!!document.querySelector('#value-hole_diameter')")
                reveal_studio_control(page, '#refresh-candidates').click()
                wait_for_browser_condition(page, "document.querySelector('#candidate-list').options.length===3")
                reveal_studio_control(page, '#candidate-list').select_option(index=2)
                reveal_studio_control(page, '#load-exports').click()
                page.locator('#wizard-downloads-grid button.is-primary').wait_for(state='visible')
                page.wait_for_function("() => !document.querySelector('#viewer-mode-model').disabled", timeout=30_000)
                if os.environ.get('SCAN2CAD_GUI_SCREENSHOT'):
                    out=Path(os.environ['SCAN2CAD_GUI_SCREENSHOT']);out.parent.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(out),full_page=True)
                # A second real GUI project uses three independently confirmed
                # reference distances and verifies that multi-calibration also
                # reaches the authoritative STEP export path.
                create_project_in_browser(page, 'Multi-reference calibration demo')
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#file').set_input_files(str(PLY))
                reveal_studio_control(page, '#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")
                reveal_studio_control(page, '#reference').fill('independent-three-ruler-measures')
                reveal_studio_control(page, '#calibration-references').fill('ruler-A,10,10,0.05\nruler-B,20,20,0.05\nruler-C,30,30,0.05')
                reveal_studio_control(page, '#cal-multi-confirm').check()
                reveal_studio_control(page, '#calibrate-multi').click()
                wait_for_browser_condition(page, "document.querySelector('#calibration-report').textContent.includes('WEIGHTED_MULTI_DISTANCE_V1')")
                assert float(page.locator('#scale').input_value())==pytest.approx(1)
                reveal_studio_control(page, '#analyze').click()
                wait_for_browser_condition(page, "!!document.querySelector('#value-hole_diameter')")
                reveal_studio_control(page, '#cad-confirm').check()
                reveal_studio_control(page, '#build').click()
                wait_for_browser_condition(page, "document.querySelector('#validation').textContent.includes('INSUFFICIENT_DATA')",timeout=85_000)
                assert page.locator('#downloads a').count()==6
                surface_mesh=tmp_path/'multi_reference_surface.ply'
                trimesh.creation.box(extents=(80,40,5)).export(surface_mesh)
                page.locator('#file').set_input_files(str(surface_mesh))
                reveal_studio_control(page, '#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 5')")
                wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length>2")
                reveal_studio_control(page, '#asset-list').select_option(index=2)
                wait_for_browser_condition(page, f"document.querySelector('#asset').textContent.includes('{surface_mesh.name}')")
                reveal_studio_control(page, '#scale').fill('1')
                reveal_studio_control(page, '#reference').fill('synthetic closed surface in source units')
                reveal_studio_control(page, '#cal-confirm').check()
                reveal_studio_control(page, '#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 6')")
                before_candidates=page.locator('#candidate-list option').count()
                reveal_studio_control(page, '#analysis-family').select_option('GENERAL_ARBITRARY')
                reveal_studio_control(page, '#analyze').click()
                try:
                    wait_for_browser_condition(page,
                        "document.querySelector('#candidate-list').options.length > arguments[0]",
                        arg=before_candidates,
                        timeout=85_000,
                    )
                except AssertionError as error:
                    raise AssertionError(f"{error}; log={page.locator('#log').text_content()}") from error
                page.get_by_role('navigation',name='Hlavní navigace').get_by_role('link',name='Pracovní prostor').click()
                assert 'model uložen ke kontrole' in page.locator('#lineage').text_content().lower()
                step_download=page.locator('#wizard-downloads-grid button[aria-label$="(STEP)"]')
                assert step_download.count()==1
                with page.expect_download() as download:
                    step_download.click()
                file_copy=tmp_path/'reconstructed_surface.step'
                download.value.save_as(file_copy)
                assert file_copy.stat().st_size>2000
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_multiscan_partial_adjustment_refreshes_saved_preview(tmp_path: Path) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='multiscan-partial-adjust-'+'p'*32
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'multiscan-partial-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                uploads: list[dict[str, Any]] = []
                upload_responses: list[Any] = []
                adjustments: list[dict[str, Any]] = []
                persisted: dict[str, Any] = {}
                page.on('response',lambda response:upload_responses.append(response)
                    if response.request.method=='POST' and '/upload?' in response.url else None)

                def propose(route: Any) -> None:
                    import json
                    body=json.loads(route.request.post_data or '{}')
                    sources=[{'asset_id':item['asset_id'],'original_name':item['original_name'],
                              'sha256':item['sha256']} for item in uploads]
                    ids=[item['asset_id'] for item in uploads]
                    revision=body['expected_revision']+1
                    persisted.update({'status':'REVIEW_REQUIRED','project_id':body.get('project_id'),'revision':revision,
                        'workflow_id':'workflow-partial-adjust','sources':sources,'pairwise':[],
                        'confidence_estimate':0.3,'confidence_label':'Návrh je nejistý.',
                        'unknown_regions':'Zakryté plochy zůstávají neznámé.',
                        'surface_mesh':{'status':'POINTS_ONLY','source_scan_count':3,'source_face_count':0},
                        'candidate_created':False,'alignment_state':'NEEDS_USER_INPUT',
                        'needs_user_input':True,'unresolved_asset_ids':ids[1:],
                        'next_question':'Zkontrolujte polohu druhého a třetího skenu.',
                        'reason':'LOW_CONFIDENCE','transforms':[]})
                    persisted['project_id']=route.request.url.split('/projects/')[1].split('/')[0]
                    preview={'status':'PREVIEW_ONLY','display_points':[[0,0,0]],
                        'bounds':{'min':[0,0,0],'max':[1,1,1],'extents':[1,1,1]},
                        'units':'mm','total_sampled_surface_points':1}
                    persisted['preview']=preview
                    route.fulfill(status=200,content_type='application/json',body=json.dumps({
                        'status':'REVIEW_REQUIRED','revision':revision,'workflow_id':'workflow-partial-adjust',
                        'sources':sources,'pairwise':[],'confidence_estimate':0.3,
                        'confidence_label':persisted['confidence_label'],'unknown_regions':persisted['unknown_regions'],
                        'surface_mesh':persisted['surface_mesh'],'candidate_created':False,
                        'alignment_state':'NEEDS_USER_INPUT','needs_user_input':True,
                        'unresolved_asset_ids':ids[1:],'next_question':persisted['next_question'],
                        'preview':preview}))

                def adjustment(route: Any) -> None:
                    import json
                    body=json.loads(route.request.post_data or '{}') if route.request.method=='POST' else {}
                    if route.request.method=='POST':
                        adjustments.append(body)
                        if len(adjustments)==1:
                            persisted['revision']=body['expected_revision']+1
                            persisted['unresolved_asset_ids']=[uploads[2]['asset_id']]
                            persisted['next_question']='Druhý sken uložen; zkontrolujte poslední sken.'
                            persisted['preview']={**persisted['preview'],'display_points':[[42,0,0]]}
                            route.fulfill(status=200,content_type='application/json',body=json.dumps({
                                'status':'REVIEW_REQUIRED','workflow_id':'workflow-partial-adjust',
                                'revision':persisted['revision'],'needs_user_input':True,
                                'alignment_state':'NEEDS_USER_INPUT',
                                'unresolved_asset_ids':persisted['unresolved_asset_ids'],
                                'next_question':persisted['next_question'],'preview':persisted['preview']}))
                        else:
                            route.fulfill(status=503,content_type='application/json',body='{"error":"TEST_SECOND_ADJUSTMENT_FAILED"}')
                    elif route.request.url.endswith('/preview'):
                        route.fulfill(status=200,content_type='application/json',body=json.dumps({
                            'status':'REVIEW_REQUIRED','workflow_id':'workflow-partial-adjust',
                            'revision':persisted['revision'],'preview':persisted['preview']}))
                    else:
                        route.fulfill(status=200,content_type='application/json',body=json.dumps(persisted))

                page.route('**/api/v1/projects/*/multiscan/propose',propose)
                page.route('**/api/v1/projects/*/multiscan/workflow-partial-adjust**',adjustment)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                page.locator('#projects-overview-name').fill('Částečná úprava zarovnání')
                page.locator('#projects-overview-create button[type="submit"]').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes(name)", arg='revize 0')
                page.locator('#wizard-file-input').set_input_files([str(PLY),str(PLY),str(PLY)])
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes(name)", arg='revize 3')
                assert len(upload_responses)==3
                uploads.extend(response.json() for response in upload_responses)
                for upload in uploads:
                    playwright.expect(page.locator(f'#asset-list option[value="{upload["asset_id"]}"]')).to_have_count(1)
                for index in range(3):
                    # Revision updates before the next uncalibrated scan is selected.
                    asset_id=uploads[index]['asset_id']
                    playwright.expect(page.locator('#asset-list')).to_have_value(asset_id)
                    playwright.expect(page.locator('#wizard-build-progress')).to_be_hidden()
                    page.locator('.scale-preset-btn[data-unit="mm"]').click()
                    with page.expect_response(lambda response: response.request.method=='POST' and response.url.endswith('/calibrate')) as calibration:
                        page.locator('#wizard-prepare-btn').click()
                    assert calibration.value.status==200
                    expected_revision = 4 + index + (1 if index == 2 else 0)
                    wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes(name)", arg=f'revize {expected_revision}')
                page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=30_000)
                fields=page.locator('#wizard-multiscan-adjust-controls fieldset')
                assert fields.count()==2
                fields.nth(0).locator('input[data-kind="translation"][data-axis="x"]').fill('1')
                fields.nth(1).locator('input[data-kind="translation"][data-axis="x"]').fill('2')
                page.locator('#wizard-multiscan-adjust-apply').click()
                try:
                    page.locator('#wizard-multiscan-question').wait_for(state='visible')
                    reveal_studio_control(page, '#multiscan-backend-details pre').filter(has_text='poslední sken').wait_for(
                        state='visible', timeout=8000)
                except Exception as error:
                    question_node=page.locator('#wizard-multiscan-question')
                    question=question_node.inner_text()
                    question_visible=question_node.is_visible()
                    question_hidden=question_node.get_attribute('hidden')
                    log=page.locator('#log').text_content()
                    raise AssertionError(
                        f'question={question!r} visible={question_visible} hidden={question_hidden!r} '
                        f'log={log!r} adjustments={adjustments!r}') from error
                assert len(adjustments)==2
                assert page.locator('#wizard-multiscan-confirm').is_disabled()
                assert 'Část úprav' in page.locator('#log').text_content()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_first_multi_scan_upload_waits_for_scale_then_reviews_alignment(tmp_path: Path) -> None:
    import numpy as np
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    rng=np.random.default_rng(17)
    points=rng.normal(size=(900,3))*[13.,5.,2.]
    points[:120]+=[8.,-2.,1.]
    angle=.8
    rotation=np.array([[np.cos(angle),-np.sin(angle),0.],
                       [np.sin(angle),np.cos(angle),0.],[0.,0.,1.]])
    clouds=(points[:760],((points[100:850]-[24.,-11.,6.])@rotation)/10.)
    scans=[]
    for name,cloud in zip(('front.ply','back.ply'),clouds):
        path=tmp_path/name
        write_binary_ply(path,cloud.astype(np.float32))
        scans.append(str(path))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'multiscan-first-'+('m'*40),
         'PYTHONPATH':str(ROOT)+os.pathsep+os.environ.get('PYTHONPATH','')}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'multiscan-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page, 'Více pohledů')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, scans)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                page.locator('#workflow-feedback').filter(has_text='Nahraných skenů: 2').wait_for(state='visible')
                assert page.locator('#wizard-scale-entry').is_visible(), page.locator('#log').text_content()
                assert 'zarovnat skeny' in page.locator('#wizard-prepare-btn').inner_text().lower()
                for index in range(2):
                    unit='mm' if index==0 else 'cm'
                    page.locator(f'.scale-preset-btn[data-unit="{unit}"]').click()
                    page.locator('#wizard-prepare-btn').click()
                    if index == 0:
                        page.locator('#workflow-feedback').filter(has_text='Měřítko potvrzeno u 1 z 2 skenů').wait_for(state='visible')
                try:page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=45_000)
                except Exception as error:raise AssertionError(page.locator('#log').text_content()) from error
                assert 'neznám' in page.locator('#wizard-multiscan-unknown').inner_text().lower()
                pair_report=page.locator('#wizard-multiscan-pairs').inner_text()
                assert 'Odhad odchylky:' in pair_report and ' mm;' in pair_report
                assert 'překryv' in pair_report and 'mez: překryv' in pair_report, pair_report
                assert 'PCA + vzájemné nejbližší body + ICP' in pair_report, pair_report
                assert page.locator('#wizard-multiscan-confirm').is_disabled()
                assert page.locator('#wizard-multiscan-question').is_visible()
                assert 'Zarovnání je nejisté' in page.locator('#log').text_content()
                projects=client.get('/api/v1/projects',headers={'authorization':f'Bearer {env["SCAN2CAD_SESSION_TOKEN"]}'}).json()
                project=next(item for item in projects if item['name']=='Více pohledů')
                page.locator('#wizard-multiscan-close').click()
                page.locator('#wizard-multiscan-review').wait_for(state='hidden')
                assert 'zůstává uložený' in page.locator('#log').text_content()
                page.reload()
                select_saved_project_in_browser(page,project['id'])
                page.locator('#wizard-multiscan-select option').nth(1).wait_for(state='attached')
                assert page.locator('#wizard-saved-multiscan').is_visible(), {
                    'outer_open':page.locator('#wizard-saved-projects').get_attribute('open'),
                    'project':page.locator('#project').inner_text(),
                    'status':page.locator('#wizard-saved-status').inner_text(),
                    'options':page.locator('#wizard-multiscan-select').locator('option').all_text_contents(),
                    'hidden':page.locator('#wizard-saved-multiscan').get_attribute('hidden'),
                }
                page.locator('#wizard-multiscan-select').select_option(index=1)
                page.locator('#wizard-open-multiscan').click()
                page.locator('#wizard-multiscan-review').wait_for(state='visible')
                assert page.locator('#wizard-multiscan-question').is_visible()
                assert page.locator('#wizard-multiscan-confirm').is_disabled()
                assets=client.get(f"/api/v1/projects/{project['id']}/assets",
                    headers={'authorization':f'Bearer {env["SCAN2CAD_SESSION_TOKEN"]}'}).json()
                assert {item['original_name'] for item in assets}>={'front.ply','back.ply'}
                assert len(assets)==2
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_add_single_scan_in_later_browser_session_and_keep_originals(tmp_path: Path) -> None:
    import numpy as np
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    rng=np.random.default_rng(29)
    points=rng.normal(size=(900,3))*[13.,5.,2.]
    points[:120]+=[8.,-2.,1.]
    angle=.8
    rotation=np.array([[np.cos(angle),-np.sin(angle),0.],
                       [np.sin(angle),np.cos(angle),0.],[0.,0.,1.]])
    clouds=(points[:760],(points[100:850]-[24.,-11.,6.])@rotation)
    scans=[]
    for name,cloud in zip(('front.ply','side.ply'),clouds):
        path=tmp_path/name
        write_binary_ply(path,cloud.astype(np.float32))
        scans.append(str(path))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='multiscan-later-'+('r'*40)
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,
         'PYTHONPATH':str(ROOT)+os.pathsep+os.environ.get('PYTHONPATH','')}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'multiscan-later-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=45,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.set_default_timeout(30_000)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page, 'Postupné pohledy')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, scans[0])
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")
                page.locator('#wizard-stat-name').filter(has_text='front.ply').wait_for(state='visible')
                page.route('**/api/v1/projects/*/smart-gpu/reconstruction-jobs',lambda route:route.fulfill(
                    status=503,content_type='application/json',body='{"detail":"ENGINE_UNAVAILABLE"}'))
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                with page.expect_response('**/api/v1/projects/*/calibrate') as calibration:
                    page.locator('#wizard-prepare-btn').click()
                assert calibration.value.status==200
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                page.locator('#wizard-build-intro').wait_for(state='visible')
                page.locator('#step-node-2').click()
                project=next(item for item in client.get('/api/v1/projects',
                    headers={'authorization':f'Bearer {token}'}).json() if item['name']=='Postupné pohledy')
                calibrated=client.get(f"/api/v1/projects/{project['id']}/assets",
                    headers={'authorization':f'Bearer {token}'}).json()
                assert len(calibrated)==1 and calibrated[0]['calibrated']

                # A reload models a later session: only the project store can restore the first view.
                page.reload()
                select_saved_project_in_browser(page,project['id'])
                page.locator('#wizard-scan-select').select_option(index=1)
                page.locator('#wizard-open-scan').click()
                page.locator('#wizard-step-2').wait_for(state='visible')
                page.locator('#wizard-add-scans-input').set_input_files(scans[1])
                page.locator('#asset-list option').filter(has_text='side.ply').wait_for(state='attached')
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                page.locator('#wizard-prepare-btn').click()
                try:page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=60_000)
                except Exception as error:raise AssertionError(page.locator('#log').text_content()) from error
                assert page.locator('#wizard-multiscan-confirm').is_disabled(), page.locator('#log').text_content()
                assert page.locator('#wizard-multiscan-question').is_visible()
                assets=client.get(f"/api/v1/projects/{project['id']}/assets",
                    headers={'authorization':f'Bearer {token}'}).json()
                assert {asset['original_name'] for asset in assets}>={'front.ply','side.ply'}
                assert len(assets)==2
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_open_surface_mesh_is_reviewable_in_browser(tmp_path: Path) -> None:
    import trimesh
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    source=tmp_path/'open-surface.ply'
    surface=trimesh.creation.icosphere(subdivisions=2)
    surface.update_faces(surface.triangles_center[:,2]<0.5)
    surface.remove_unreferenced_vertices()
    assert not surface.is_watertight
    surface.export(source)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'point-cloud-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path/'store'),
        '--port',str(port)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        for _ in range(120):
            try:
                if httpx.get(base+'/health',timeout=1,trust_env=False).status_code==200:break
            except httpx.TransportError:pass
            time.sleep(.1)
        else:raise AssertionError('HTTP server did not start')
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page()
            api_failures=[]
            page.on('response',lambda response: api_failures.append(
                (response.status,response.url,response.request.post_data,response.text())
            ) if response.status>=400 and '/api/v1/' in response.url else None)
            page.goto(base+'/studio/')
            page.locator('#studio-language').select_option('cs')
            open_model_workflow_in_browser(page)
            upload_files_in_browser(page, str(source))
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
            assert 'Měřítko převádí jednotky skenu na skutečné milimetry' in page.locator('#wizard-scale-help').text_content()
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            build_model_in_browser(page)
            try:
                page.locator('#wizard-success-title').wait_for(state='visible',timeout=30000)
            except Exception as error:
                raise AssertionError(f"{error}; API failures={api_failures}") from error
            assert page.locator('#wizard-success-title').inner_text().startswith('Otevřený povrch')
            assert not page.locator('#wizard-open-surface-help').is_hidden()
            assert 'Co znamená otevřený povrch?' in page.locator('#wizard-open-surface-help').text_content()
            assert page.locator('#candidate-confirm').is_hidden()
            page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
            page.locator('#editor-panel').wait_for(state='visible')
            assert reveal_studio_control(page, '#candidate-cannot-confirm-reason').is_visible()
            assert 'přidejte skeny zakrytých stran' in page.locator('#candidate-cannot-confirm-reason').text_content()
            assert 'otevřený povrch' in page.locator('#candidate-cannot-confirm-reason').text_content().lower()
            page.locator('#pipeline-wizard').wait_for(state='visible')
            assert 'neznám' in page.locator('#wizard-success-desc').inner_text().lower()
            assert page.locator('#candidate-list option').count()==2
            assert page.locator('#wizard-downloads-grid button[aria-label="Stáhnout otevřený povrch (STEP)"]').count()==1
            assert page.locator('#cad-dxf-export').is_disabled()
            browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_chromium_guided_wizard_upload_scale_and_step_download(tmp_path: Path) -> None:
    import trimesh
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    source=tmp_path/'guided-mesh.ply'
    trimesh.creation.icosphere(subdivisions=2,radius=10).export(source)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='wizard-e2e-token-'+'c'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,
         'PYTHONPATH':str(ROOT)+os.pathsep+os.environ.get('PYTHONPATH','')}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'wizard-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=85,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            if client.get('/api/v1/version',headers={'Authorization': f'Bearer {token}'}).json().get('capabilities',{}).get('smart_gpu_reconstruction') is not True:
                pytest.skip('Smart reconstruction runtime is unavailable; first CAD draft requires its configured engine')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(accept_downloads=True,viewport={'width':1280,'height':960})
                reconstruct_responses=[]
                def capture_reconstruction_response(response: Any) -> None:
                    if '/smart-gpu/reconstruct' in response.url:
                        reconstruct_responses.append({'status':response.status,'body':response.text()})
                page.on('response',capture_reconstruction_response)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, str(source))
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                prepare_model_in_browser(page)
                page.wait_for_function("() => document.querySelector('#wizard-run-btn')?.disabled === false", timeout=15_000)
                assert page.locator('#wizard-run-btn').is_enabled()
                build_model_in_browser(page)
                try:
                    wait_for_browser_condition(page, "document.querySelector('#wizard-step-4').style.display!=='none'",timeout=85_000)
                except Exception as error:
                    raise AssertionError(
                        f"Wizard did not finish; status={page.locator('#log').text_content()} "
                        f"validation={page.locator('#validation').inner_text()} "
                        f"reconstruction={reconstruct_responses}"
                    ) from error
                step=page.get_by_role('button', name='Stáhnout model (STEP)')
                assert step.count()==1, (
                    f"downloads={page.locator('#wizard-downloads-grid').inner_text()} "
                    f"validation={page.locator('#wizard-success-desc').inner_text()}"
                )
                with page.expect_download() as download:
                    step.click()
                downloaded=tmp_path/'guided-model.step'
                download.value.save_as(downloaded)
                assert downloaded.stat().st_size>2000
                import cadquery as cq
                shape=cast(Any, cq.importers.importStep(str(downloaded)).val())
                assert shape.isValid() and len(shape.Solids())==1
                page.close()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_studio_explains_when_server_lacks_multiscan(tmp_path: Path) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='wizard-capability-token-'+'d'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'capability-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=10,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1280,'height':960})
            page.route('**/api/v1/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"engine_version":"0.5.0","capabilities":{}}'))
            page.goto(base+'/studio/')
            page.locator('#studio-language').select_option('cs')
            open_model_workflow_in_browser(page)
            notice=page.locator('#wizard-multiscan-capability')
            notice.wait_for(state='visible')
            assert 'Tento server neumí spojit více skenů' in notice.inner_text()
            assert 'Jeden sken můžete nahrát běžně' in notice.inner_text()
            page.close();browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_studio_disables_reconstruction_when_smart_engine_is_unavailable(tmp_path: Path) -> None:
    import trimesh
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    source=tmp_path/'preview-only.stl'
    trimesh.creation.box(extents=(20,10,5)).export(source)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='wizard-kernel-capability-token-'+'k'*32
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'kernel-capability-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=10,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1280,'height':960})
            page.route('**/api/v1/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"engine_version":"0.6.0","capabilities":{"multiscan_registration":true,"cad_reconstruction":false,"smart_gpu_reconstruction":false}}'))
            page.goto(base+'/studio/')
            page.locator('#studio-language').select_option('cs')
            open_model_workflow_in_browser(page)
            upload_files_in_browser(page, str(source))
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            assert page.locator('#wizard-run-btn').is_disabled()
            notice=page.locator('#wizard-cad-capability')
            notice.wait_for(state='visible')
            assert 'Tvorba modelu není dostupná' in notice.inner_text()
            assert page.locator('#wizard-stat-name').inner_text().startswith('Sken: preview-only.stl')
            page.close();browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



@pytest.mark.parametrize("failure", ["engine-unavailable", "simplification-refused"])
def test_chromium_guided_wizard_recovers_when_reconstruction_fails(
    tmp_path: Path, failure: str
) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='wizard-error-e2e-token-'+'e'*32
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'wizard-error-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.route('**/api/v1/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"engine_version":"0.6.0","capabilities":{"multiscan_registration":true,"cad_reconstruction":true,"smart_gpu_reconstruction":true}}'))
                def reconstruction_failure(route: Any) -> None:
                    request=route.request
                    path=urlsplit(request.url).path
                    if request.method=='POST' and path.endswith('/smart-gpu/reconstruction-jobs'):
                        if failure == 'engine-unavailable':
                            route.fulfill(status=503,json={'detail':'ENGINE_UNAVAILABLE'})
                            return
                        route.fulfill(status=202,json={'id':'wf-review-test','status':'RUNNING'})
                        return
                    if failure == 'simplification-refused' and path.endswith('/wf-review-test'):
                        route.fulfill(status=200,json={
                            'id':'wf-review-test','status':'FAILED_TERMINAL',
                            'error':{'code':'SIMPLIFICATION_DEVIATION_TOO_HIGH',
                                     'validation_reason':'BOUNDARY_GEOMETRY_CHANGED'},
                        })
                        return
                    route.continue_()
                page.route('**/smart-gpu/reconstruction-jobs**',reconstruction_failure)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, str(PLY))
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                with page.expect_response(lambda response:
                    response.request.method=='POST'
                    and urlsplit(response.url).path.endswith('/smart-gpu/reconstruction-jobs')) as response:
                    build_model_in_browser(page)
                assert response.value.status==(503 if failure == 'engine-unavailable' else 202)
                page.locator('#wizard-step-3').wait_for(state='visible')
                page.locator('#wizard-reconstruction-retry').wait_for(state='visible')
                assert page.locator('#wizard-reconstruction-retry').is_enabled()
                assert page.locator('#workflow-feedback').is_visible()
                if failure == 'simplification-refused':
                    status = page.locator('#wizard-reconstruction-status')
                    playwright.expect(status).to_contain_text('Zjednodušení změnilo hranici sítě.')
                    page.locator('#studio-language').select_option('en')
                    playwright.expect(status).to_contain_text('Simplification changed the mesh boundary.')
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_browser_multiscan_mesh_merge_reimports_and_preserves_inputs(tmp_path: Path) -> None:
    import hashlib
    import trimesh
    from scan2cad_recovery.store import Store

    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    mesh=trimesh.creation.icosphere(subdivisions=2,radius=10)
    mesh_path=tmp_path/'front.ply'
    mesh.export(mesh_path)
    second_path=tmp_path/'back.ply'
    mesh.export(second_path)
    inputs=[mesh_path,second_path]
    workspace=tmp_path/'browser-multiscan-mesh-workspace'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='browser-mesh-merge-'+('w'*40)
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,
         'PYTHONPATH':str(ROOT)+os.pathsep+os.environ.get('PYTHONPATH','')}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(workspace),'--port',str(port)],cwd=ROOT,env=env,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        headers={'authorization':f'Bearer {token}'}
        with httpx.Client(base_url=base,timeout=45,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.set_default_timeout(30_000)
                confirm_responses=[]
                def capture_confirm(response: Any) -> None:
                    if response.request.method=='POST' and '/multiscan/' in response.url and response.url.endswith('/confirm'):
                        confirm_responses.append(response.json())
                page.on('response',capture_confirm)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page, 'Povrchové skeny')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, [str(path) for path in inputs])
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                for index in range(2):
                    page.locator('.scale-preset-btn[data-unit="mm"]').click()
                    page.locator('#wizard-prepare-btn').click()
                    if index==0:
                        page.locator('#workflow-feedback').filter(has_text='Měřítko potvrzeno u 1 z 2 skenů').wait_for(state='visible')
                page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=60_000)
                assert 'povrchovou síť' in page.locator('#wizard-multiscan-unknown').inner_text().lower()
                project=next(item for item in client.get('/api/v1/projects',headers=headers).json()
                             if item['name']=='Povrchové skeny')
                originals=client.get(f"/api/v1/projects/{project['id']}/assets",headers=headers).json()
                assert {item['original_name'] for item in originals}=={'front.ply','back.ply'}
                original_hashes={item['asset_id']:item['sha256'] for item in originals}
                if page.locator('#wizard-multiscan-confirm').is_disabled():
                    fields=page.locator('#wizard-multiscan-adjust-controls fieldset')
                    assert fields.count()==1
                    labels=fields.nth(0).locator('label').all_inner_texts()
                    assert any('Posun X (mm)' in label for label in labels), labels
                    assert any('Otočení X (°)' in label for label in labels), labels
                    assert fields.nth(0).locator('[data-reset-multiscan-asset]').is_visible()
                    with page.expect_response(lambda response:response.url.endswith('/adjust'),timeout=30_000) as reset:
                        fields.nth(0).locator('[data-reset-multiscan-asset]').click()
                    reset_result=reset.value.json()
                    assert reset_result['status']=='REVIEW_REQUIRED'
                    assert reset_result['alignment_state']!='USER_ADJUSTED'
                    fields.nth(0).locator('input[data-kind="translation"][data-axis="x"]').fill('0.1')
                    with page.expect_response(lambda response:response.url.endswith('/adjust'),timeout=30_000) as adjusted:
                        page.locator('#wizard-multiscan-adjust-apply').click()
                    adjustment_result=adjusted.value.json()
                    assert adjustment_result['alignment_state']=='USER_ADJUSTED'
                    assert adjustment_result['needs_user_input'] is False
                    compare=page.locator('#wizard-multiscan-preview-toggle')
                    assert compare.is_visible()
                    compare.click()
                    assert compare.inner_text()=='Zobrazit polohu po úpravě'
                    compare.click()
                    assert compare.inner_text()=='Porovnat s polohou před úpravou'
                    page.locator('#workflow-feedback').filter(has_text='Potvrzení uloží sloučený sken pro vytvoření modelu').wait_for(state='visible')
                    assert not page.locator('#wizard-multiscan-confirm').is_disabled(), (
                        f"result={adjustment_result!r}; log={page.locator('#log').text_content()!r}")
                page.locator('#wizard-multiscan-confirm').click()
                page.locator('#wizard-multiscan-review').wait_for(state='hidden',timeout=60_000)
                assert confirm_responses and confirm_responses[-1]['status']=='CONFIRMED'
                derived_id=confirm_responses[-1]['derived_asset_id']
                assert page.locator('#asset-list').input_value() == derived_id
                assert derived_id
                after=client.get(f"/api/v1/projects/{project['id']}/assets",headers=headers).json()
                assert {item['asset_id']:item['sha256'] for item in after if item['asset_id'] in original_hashes}==original_hashes
                store=Store(workspace)
                with store.connect() as connection:
                    merged_asset=store.row(connection,'assets',derived_id,project['id'])
                    source_paths={asset_id:store.path(project['id'],store.row(connection,'assets',asset_id,project['id'])['relative_path'])
                                  for asset_id in original_hashes}
                assert {asset_id:hashlib.sha256(path.read_bytes()).hexdigest()
                        for asset_id,path in source_paths.items()}==original_hashes
                merged_path=store.path(project['id'],merged_asset['relative_path'])
                reimported=cast(Any, trimesh.load(merged_path,force='mesh',process=False))
                assert len(reimported.faces)>0
                assert reimported.is_watertight
                assert len(after)==3
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_browser_multiscan_mesh_import_limit_falls_back_to_reimportable_ply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import threading
    import numpy as np
    import trimesh
    import uvicorn
    from scan2cad_recovery import multiscan_workflow
    from scan2cad_recovery.api import create_app
    from scan2cad_recovery.importers import read_ply
    from scan2cad_recovery.store import Store

    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    monkeypatch.setattr(multiscan_workflow,'MAX_MULTISCAN_FACES',100)
    mesh=trimesh.creation.icosphere(subdivisions=1,radius=10)
    inputs=[]
    for name in ('front.ply','back.ply'):
        path=tmp_path/name
        mesh.export(path)
        inputs.append(path)
    workspace=tmp_path/'browser-multiscan-limit-workspace'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='browser-mesh-limit-'+('l'*40)
    app=create_app(workspace,token=token)
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='critical'))
    cast(Any, server).install_signal_handlers=lambda:None
    server_thread=threading.Thread(target=server.run,daemon=True)
    server_thread.start()
    try:
        base=f'http://127.0.0.1:{port}'
        headers={'authorization':f'Bearer {token}'}
        with httpx.Client(base_url=base,timeout=45,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.set_default_timeout(30_000)
                confirm_responses=[]
                page.on('response',lambda response:confirm_responses.append(response.json())
                        if response.request.method=='POST' and response.url.endswith('/confirm') else None)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page, 'Sítě nad limitem')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, [str(path) for path in inputs])
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                for index in range(2):
                    page.locator('.scale-preset-btn[data-unit="mm"]').click()
                    page.locator('#wizard-prepare-btn').click()
                    if index==0:
                        page.locator('#workflow-feedback').filter(has_text='Měřítko potvrzeno u 1 z 2 skenů').wait_for(state='visible')
                page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=60_000)
                project=next(item for item in client.get('/api/v1/projects',headers=headers).json()
                             if item['name']=='Sítě nad limitem')
                originals=client.get(f"/api/v1/projects/{project['id']}/assets",headers=headers).json()
                original_hashes={item['asset_id']:item['sha256'] for item in originals}
                if page.locator('#wizard-multiscan-confirm').is_disabled():
                    fields=page.locator('#wizard-multiscan-adjust-controls fieldset')
                    assert fields.count()==1
                    fields.nth(0).locator('input[data-kind="translation"][data-axis="x"]').fill('0.1')
                    with page.expect_response(lambda response:response.url.endswith('/adjust'),timeout=30_000):
                        page.locator('#wizard-multiscan-adjust-apply').click()
                    page.locator('#workflow-feedback').filter(has_text='Potvrzení uloží sloučený sken pro vytvoření modelu').wait_for(state='visible')
                    assert not page.locator('#wizard-multiscan-confirm').is_disabled()
                with page.expect_response(lambda response:response.url.endswith('/confirm'),timeout=30_000):
                    page.locator('#wizard-multiscan-confirm').click()
                page.locator('#wizard-multiscan-review').wait_for(state='hidden',timeout=60_000)
                assert confirm_responses and confirm_responses[-1]['status']=='CONFIRMED'
                result=confirm_responses[-1]
                assert result['mesh_representation']=='SAMPLED_POINT_CLOUD'
                assert result['mesh_fallback_reason']=='MULTISCAN_FACE_COUNT_LIMIT'
                store=Store(workspace)
                with store.connect() as connection:
                    merged_asset=store.row(connection,'assets',result['derived_asset_id'],project['id'])
                    source_paths={asset_id:store.path(project['id'],store.row(connection,'assets',asset_id,project['id'])['relative_path'])
                                  for asset_id in original_hashes}
                assert {asset_id:hashlib.sha256(path.read_bytes()).hexdigest()
                        for asset_id,path in source_paths.items()}==original_hashes
                points=read_ply(store.path(project['id'],merged_asset['relative_path']))
                assert points.ndim==2 and points.shape[1]==3 and len(points)>0
                assert np.isfinite(points).all()
                browser.close()
    finally:
        server.should_exit=True
        server_thread.join(timeout=10)


def test_chromium_additional_scans_include_saved_project_scans(tmp_path: Path) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='multiscan-add-e2e-token-'+'m'*32
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'multiscan-add-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                browser_errors=[]
                browser_requests=[]
                browser_responses=[]
                page.on('pageerror',lambda error:browser_errors.append(str(error)))
                page.on('console',lambda message:browser_errors.append(message.text) if message.type=='error' else None)
                page.on('request',lambda request:browser_requests.append(f'{request.method} {request.url}'))
                page.on('response',lambda response:browser_responses.append(f'{response.status} {response.request.method} {response.url}'))
                proposal_bodies=[]
                def capture_proposal(route: Any) -> None:
                    import json
                    proposal_bodies.append(json.loads(route.request.post_data))
                    route.fulfill(status=200,content_type='application/json',body='''{
                        "status":"REVIEW_REQUIRED","workflow_id":"workflow-test-review","revision":2,
                        "confidence_estimate":0.9,"unknown_regions":0,"pairwise":[],"sources":[],
                        "surface_mesh":{"status":"POINTS_ONLY","source_scan_count":2,"source_face_count":0},
                            "preview":{"status":"PREVIEW_ONLY","display_points":[[0,0,0]],
                                "bounds":{"min":[0,0,0],"max":[1,1,1],"extents":[1,1,1]},
                                "units":"mm","total_sampled_surface_points":1}}
                    ''')
                page.route('**/api/v1/projects/*/multiscan/propose',capture_proposal)
                uploads: list[dict[str, Any]] = []
                shared_scale_responses=[]
                asset_responses=[]
                page.on('response',lambda response: uploads.append(response.json())
                        if response.request.method=='POST' and '/upload?' in response.url else None)
                page.on('response',lambda response: shared_scale_responses.append(response.json())
                        if response.request.method=='POST' and '/calibrate/shared' in response.url else None)
                page.on('response',lambda response: asset_responses.append(response.json())
                        if response.request.method=='GET' and response.url.endswith('/assets') else None)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, str(PLY))
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                project_id=client.get('/api/v1/projects',headers={'Authorization':f'Bearer {token}'}).json()[0]['id']
                calibrated=client.post(f'/api/v1/projects/{project_id}/calibrate',
                    headers={'Authorization':f'Bearer {token}'},json={
                        'expected_revision':1,'asset_id':uploads[0]['asset_id'],
                        'scale_mm_per_source_unit':1.,'reference_id':'confirmed test units',
                        'user_confirmed':True,
                    })
                assert calibrated.status_code==200
                page.reload()
                select_saved_project_in_browser(page,project_id)
                page.locator('#wizard-scan-select').select_option(uploads[0]['asset_id'])
                page.locator('#wizard-open-scan').click()
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
                wait_for_browser_condition(page, "document.querySelector('#log').textContent.includes('Sken a podklady načteny.')")
                page.locator('#wizard-source-options > summary').click()
                page.locator('#wizard-multiscan-scale-confirm').check()
                page.locator('#wizard-add-scans-input').set_input_files(str(PLY))
                try:
                    wait_for_browser_condition(page, "document.querySelector('#log').textContent.includes('Přidaných skenů: 1.')")
                except Exception as error:
                    input_state=page.locator('#wizard-add-scans-input').evaluate(
                        "input=>({handler:typeof input.onchange,files:input.files.length})")
                    raise AssertionError(
                        f"status={page.locator('#log').text_content()} input={input_state} "
                        f"browser_errors={browser_errors} requests={browser_requests[-12:]} "
                        f"responses={browser_responses[-12:]}"
                    ) from error
                try:
                    page.locator('#wizard-prepare-btn').click()
                    wait_for_browser_condition(page, "document.querySelector('#wizard-multiscan-review').hidden===false",timeout=8000)
                except Exception as error:
                    current_assets=client.get(f'/api/v1/projects/{project_id}/assets',headers={'Authorization':f'Bearer {token}'}).json()
                    raise AssertionError(f"status={page.locator('#log').text_content()} calibration={calibrated.json()} assets={current_assets} browser_assets={asset_responses} shared_scale={shared_scale_responses} uploads={uploads} proposals={proposal_bodies}") from error
                assert len(uploads)==2
                assert proposal_bodies[0]['asset_ids']==[uploads[0]['asset_id'],uploads[1]['asset_id']]
                assert shared_scale_responses[0]['method']=='USER_CONFIRMED_SAME_SCALE_AS'
                assets_after={item['asset_id']:item for item in client.get(
                    f'/api/v1/projects/{project_id}/assets',headers={'Authorization':f'Bearer {token}'}).json()}
                assert set((uploads[0]['asset_id'],uploads[1]['asset_id']))<=set(assets_after)
                assert all(assets_after[asset_id]['calibrated'] for asset_id in
                           (uploads[0]['asset_id'],uploads[1]['asset_id']))
                assert all(assets_after[asset_id]['scale_mm_per_source_unit']==1.0 for asset_id in
                           (uploads[0]['asset_id'],uploads[1]['asset_id']))
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_chromium_multiscan_review_reopens_after_page_reload(tmp_path: Path) -> None:
    import json

    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    token='multiscan-reopen-e2e-'+'r'*32
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    workspace=tmp_path/'multiscan-reopen-workspace'
    server_log=tmp_path/'multiscan-api.log'
    with server_log.open('w', encoding='utf-8') as output:
        server = subprocess.Popen(
            [sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(workspace), '--port', '0'],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
        )
    try:
        startup_deadline=time.monotonic()+30
        port=None
        while time.monotonic()<startup_deadline:
            if server.poll() is not None:
                raise AssertionError(
                    f'HTTP server exited before binding (code={server.returncode}):\n'
                    f'{server_log.read_text(encoding="utf-8")[-4000:]}'
                )
            with server_log.open('r', encoding='utf-8', errors='replace') as log:
                for line in log.read(8192).splitlines(keepends=True):
                    if not line.endswith(('\n','\r')):
                        continue
                    try:
                        handshake = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(handshake,dict) and handshake.get('status')=='LISTEN_SOCKET_BOUND':
                        assert handshake.get('listening_host')=='127.0.0.1',handshake
                        port=handshake.get('port')
                        assert type(port) is int and 0 < port < 65536, handshake
                        break
            if port is not None:
                break
            time.sleep(.1)
        if port is None:
            raise AssertionError(
                'HTTP server did not bind within 30s; '
                f'exit={server.poll()}, log={server_log.read_text(encoding="utf-8")[-4000:]}'
            )
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            while time.monotonic()<startup_deadline:
                if server.poll() is not None:
                    raise AssertionError(
                        f'HTTP server exited before readiness (code={server.returncode}):\n'
                        f'{server_log.read_text(encoding="utf-8")[-4000:]}'
                    )
                try:
                    if client.get('/health',timeout=httpx.Timeout(0.5,connect=0.2)).status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:
                raise AssertionError(
                    'HTTP server did not start within 30s; '
                    f'log={server_log.read_text(encoding="utf-8")[-4000:]}'
                )
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                uploads: list[dict[str, Any]] = []
                proposals: list[dict[str, Any]] = []
                project_list_responses: list[dict[str, Any]] = []
                project_create_responses: list[dict[str, Any]] = []
                page_errors: list[str] = []
                request_failures: list[dict[str, str]] = []
                def capture_project_list_response(response: Any) -> None:
                    if response.request.method!='GET' or urlsplit(response.url).path!='/api/v1/projects':return
                    event={'status':response.status}
                    try: payload=response.json()
                    except Exception as error:event['json_error']=type(error).__name__
                    else:
                        if isinstance(payload,list):
                            event['project_ids']=[item.get('id') for item in payload if isinstance(item,dict) and isinstance(item.get('id'),str)]
                        else:event['json_type']=type(payload).__name__
                    project_list_responses.append(event)
                page.on('response',capture_project_list_response)
                page.on('response',lambda response:project_create_responses.append({
                    'status':response.status,'path':urlsplit(response.url).path
                }) if response.request.method=='POST' and urlsplit(response.url).path=='/api/v1/projects' else None)
                page.on('pageerror',lambda error:page_errors.append(str(error)[:500]) if len(page_errors)<20 else None)
                page.on('requestfailed',lambda request:request_failures.append({
                    'method':request.method,'path':urlsplit(request.url).path,'failure':str(request.failure or '')[:300]
                }) if len(request_failures)<20 else None)
                page.on('response',lambda response:uploads.append(response.json())
                    if response.request.method=='POST' and '/upload?' in response.url else None)
                page.on('response',lambda response:proposals.append(response.json())
                    if response.request.method=='POST' and '/multiscan/propose' in response.url else None)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                try:open_model_workflow_in_browser(page)
                except Exception as error:
                    diagnostics=page.evaluate("""() => ({
                        view:document.body.dataset.studioView,
                        overviewVisible:!document.querySelector('#projects-overview').hidden,
                        editorVisible:!document.querySelector('#editor-panel').hidden,
                        projectName:document.querySelector('#projects-overview-name').value,
                        createFeedback:document.querySelector('#projects-overview-feedback').textContent,
                        overviewStatus:document.querySelector('#projects-overview-status').textContent,
                        projects:[...document.querySelector('#project-list').options].map(option=>option.value)
                    })""")
                    raise AssertionError(f'{error}\nInitial project diagnostics: {diagnostics}; creates={project_create_responses}; page_errors={page_errors}; request_failures={request_failures}') from error
                upload_files_in_browser(page, str(PLY))
                wait_for_browser_condition(page,"document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                project_id=client.get('/api/v1/projects',headers={'Authorization':f'Bearer {token}'}).json()[0]['id']
                calibrated=client.post(f'/api/v1/projects/{project_id}/calibrate',
                    headers={'Authorization':f'Bearer {token}'},json={
                        'expected_revision':1,'asset_id':uploads[0]['asset_id'],
                        'scale_mm_per_source_unit':1.,'reference_id':'confirmed test units',
                        'user_confirmed':True,
                    })
                assert calibrated.status_code==200,calibrated.text
                def reload_with_project_library():
                    with page.expect_response(
                        lambda response: response.request.method=='GET'
                        and urlsplit(response.url).path=='/api/v1/projects',
                        timeout=30_000,
                    ) as project_list_info:
                        page.reload()
                    project_list=project_list_info.value
                    assert project_list.status==200,project_list.text()
                    project_ids=[item.get('id') for item in project_list.json() if isinstance(item,dict)]
                    assert project_id in project_ids,project_ids

                reload_with_project_library()
                try:select_saved_project_in_browser(page,project_id)
                except Exception as error:
                    diagnostics={
                        'project_list_responses':project_list_responses,
                        'page_errors':page_errors,
                        'request_failures':request_failures,
                        'overview_status':page.locator('#projects-overview-status').text_content(),
                        'overview_feedback':page.locator('#projects-overview-feedback').text_content(),
                    }
                    raise AssertionError(f'{error}\nReload diagnostics: {diagnostics}') from error
                page.locator('#wizard-scan-select').select_option(uploads[0]['asset_id'])
                page.locator('#wizard-open-scan').click()
                wait_for_browser_condition(page,"document.querySelector('#wizard-step-2').style.display!=='none'")
                wait_for_browser_condition(page,"document.querySelector('#log').textContent.includes('Sken a podklady načteny.')")
                page.locator('#wizard-source-options > summary').click()
                page.locator('#wizard-multiscan-scale-confirm').check()
                page.locator('#wizard-add-scans-input').set_input_files(str(PLY))
                wait_for_browser_condition(page,"document.querySelector('#log').textContent.includes('Přidaných skenů: 1.')")
                with page.expect_response(lambda response: '/multiscan/propose' in response.url, timeout=30_000) as propose_info:
                    page.locator('#wizard-prepare-btn').click()
                wait_for_browser_condition(page,"document.querySelector('#wizard-multiscan-review').hidden===false",timeout=30_000)
                proposal_doc = propose_info.value.json()
                assert proposal_doc['status']=='REVIEW_REQUIRED',proposal_doc
                workflow_id=proposal_doc['workflow_id']
                page.locator('#wizard-multiscan-close').click()
                assert page.locator('#wizard-multiscan-review').is_hidden()

                reload_with_project_library()
                select_saved_project_in_browser(page,project_id)
                wait_for_browser_condition(page,"document.querySelector('#wizard-saved-multiscan').hidden===false")
                page.locator('#wizard-saved-multiscan').wait_for(state='visible')
                page.locator('#wizard-multiscan-select').select_option(workflow_id)
                page.locator('#wizard-open-multiscan').click()
                wait_for_browser_condition(page,"document.querySelector('#wizard-multiscan-review').hidden===false")
                persisted=client.get(
                    f'/api/v1/projects/{project_id}/multiscan/{workflow_id}',
                    headers={'Authorization':f'Bearer {token}'},
                )
                assert persisted.status_code==200,persisted.text
                assert persisted.json()['status']=='REVIEW_REQUIRED'
                assert len(persisted.json()['sources'])==2
                page.locator('#wizard-multiscan-cancel').click()
                page.locator('#wizard-multiscan-review').wait_for(state='hidden')
                cancelled=client.get(
                    f'/api/v1/projects/{project_id}/multiscan/{workflow_id}',
                    headers={'Authorization':f'Bearer {token}'},
                )
                assert cancelled.status_code==200,cancelled.text
                assert cancelled.json()['status']=='CANCELLED'
                page.reload()
                select_saved_project_in_browser(page,project_id)
                page.locator('#wizard-saved-multiscan').wait_for(state='hidden')
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_fixture_cut_review_asks_specific_question_and_requires_preview_acknowledgement(
    tmp_path: Path,
) -> None:
    import trimesh
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='fixture-cut-review-ui-'+'f'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'fixture-cut-review-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            project=client.post('/api/v1/projects',headers={'Authorization':f'Bearer {token}'},
                                json={'name':'Fixture cut review'}).json()
            source=tmp_path/'fixture.stl'
            trimesh.creation.box(extents=(10,10,10)).export(source)
            asset=client.post(f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=fixture.stl",
                headers={'Authorization':f'Bearer {token}','Content-Type':'application/octet-stream'},
                content=source.read_bytes()).json()
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                select_saved_project_in_browser(page,project['id'])
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('Fixture cut review')")
                initial_preview = []
                preview_url = f"/assets/{asset['asset_id']}/preview?max_points=3000"

                def hold_initial_preview(route: Any) -> None:
                    if route.request.url.endswith(preview_url):
                        initial_preview.append(route)
                    else:
                        route.continue_()

                page.route("**/assets/*/preview?*", hold_initial_preview)
                page.locator('#wizard-scan-select').select_option(asset['asset_id'])
                page.locator('#wizard-open-scan').click()
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
                reveal_studio_control(page, '#cleaning-kind')
                result={
                    'status':'REVIEW_REQUIRED','kind':'MANUAL_FIXTURE_CUT','revision':2,
                    'workflow_id':'workflow-fixture-cut-ui','coordinate_space':'MM','confidence':None,
                    'plane_point':[0,0,0],'plane_normal':[0,0,1],'removed_side':-1,'margin':0,
                    'unknown_regions':[{'min':[0,0,0],'max':[10,10,10],
                        'reason':'REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN'}],
                    'mesh_review':{
                        'status':'REVIEW_REQUIRED','mask_sha256':'a'*64,
                        'removed_face_count':120,'uncertain_face_count':17,
                        'removed_preview':[[1,1,1]],'uncertain_preview':[[2,2,2]],
                        'after_preview':{'status':'PREVIEW_ONLY','display_points':[[0,0,0]],
                            'new_boundary_preview':[[0,0,1]],
                            'bounds':{'min':[0,0,0],'max':[10,10,10],'extents':[10,10,10]},
                            'units':'mm','total_sampled_surface_points':1,
                            'deviation':{'kind':'SAMPLED_ESTIMATE','max_mm':0.05,
                                'sample_count':100,'certified':False}}
                    }
                }
                import json
                page.route('**/scan-cleaning/manual-cut/propose',lambda route:route.fulfill(
                    status=200,content_type='application/json',body=json.dumps(result)))
                reveal_studio_control(page, '#cleaning-kind').select_option('manual')
                for key,value in {'px':'0','py':'0','pz':'0','nx':'0','ny':'0','nz':'1'}.items():
                    page.locator(f'#clean-cut-{key}').fill(value)
                reveal_studio_control(page, '#clean-propose').click()
                wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('Patří oranžové plochy jen spodnímu přípravku')")
                review=page.locator('#clean-review').inner_text()
                assert 'Patří oranžové plochy jen spodnímu přípravku, bez části svislého dílu?' in review
                assert '120' in review and '17' in review and 'zakrytý povrch je neznámý' in review
                assert page.locator('#clean-face-label').inner_text()==\
                    'Potvrzuji: oranžově označené plochy jsou pouze přípravek, nikoli svislý díl.'
                assert not page.locator('#clean-comparison').is_hidden()
                assert not page.locator('#clean-confirm-wrap').is_hidden()
                assert not page.locator('#clean-confirm-faces').is_checked()
                assert not page.locator('#clean-confirm').is_checked()
                assert page.locator('#clean-accept').is_disabled()
                reveal_studio_control(page, '#clean-show-after').click()
                wait_for_browser_condition(
                    page, "document.querySelector('#scan-viewport-status').textContent.includes('Možný výsledek:')"
                )
                assert len(initial_preview) == 1
                with page.expect_response(lambda response: response.url.endswith(preview_url)) as response:
                    initial_preview[0].continue_()
                response.value.finished()
                page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                assert "Možný výsledek:" in page.locator("#scan-viewport-status").inner_text()
                reveal_studio_control(page, '#clean-show-before').click()
                wait_for_browser_condition(
                    page, "document.querySelector('#scan-viewport-status').textContent.includes('Před úpravou:')"
                )
                reveal_studio_control(page, '#clean-confirm-faces').check()
                assert page.locator('#clean-accept').is_disabled()
                reveal_studio_control(page, '#clean-confirm').check()
                assert page.locator('#clean-accept').is_enabled()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_statistical_outlier_cleaning_shows_before_after_and_keeps_raw_source(
    tmp_path: Path,
) -> None:
    import hashlib
    import numpy as np
    import trimesh

    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='outlier-cleaning-ui-'+'o'*40
    workspace=tmp_path/'outlier-cleaning-ui-workspace'
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(workspace),'--port',str(port)],cwd=ROOT,env=env,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}';headers={'Authorization':f'Bearer {token}'}
        rng=np.random.default_rng(906)
        points=np.vstack((rng.normal(0.0,0.25,(160,3)),[[30.0,30.0,30.0]]))
        source=tmp_path/'outliers.ply';write_binary_ply(source,points)
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            project=client.post('/api/v1/projects',headers=headers,json={'name':'Outlier review'}).json()
            uploaded=client.post(
                f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=outliers.ply",
                headers={**headers,'Content-Type':'application/octet-stream'},content=source.read_bytes(),
            )
            assert uploaded.status_code==201,uploaded.text
            asset=uploaded.json()
            raw_digest=hashlib.sha256(source.read_bytes()).hexdigest()
            assert asset['sha256']==raw_digest

        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1280,'height':960})
            page.goto(base+'/studio/')
            page.locator('#studio-language').select_option('cs')
            select_saved_project_in_browser(page,project['id'])
            page.locator('#wizard-scan-select').select_option(asset['asset_id'])
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page,"document.querySelector('#log').textContent.includes('Sken a podklady načteny.')")
            page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
            reveal_studio_control(page, '#cleaning-kind')
            reveal_studio_control(page, '#cleaning-kind').select_option('outlier')
            reveal_studio_control(page, '#clean-outlier-neighbors').fill('12')
            reveal_studio_control(page, '#clean-outlier-ratio').fill('1.5')
            reveal_studio_control(page, '#clean-propose').click()
            wait_for_browser_condition(page,"document.querySelector('#clean-review').textContent.includes('Po: náhled bez 1')")
            assert page.locator('#clean-comparison').is_visible()
            assert 'Před: původní sken.' in page.locator('#clean-review').inner_text()
            assert 'Oranžově: 1 bodů navržených k odebrání' in page.locator('#clean-review').inner_text()
            assert page.locator('#clean-face-label').inner_text().startswith('Potvrzuji')
            assert page.locator('#clean-accept').is_disabled()
            reveal_studio_control(page, '#clean-show-before').click()
            assert 'Před úpravou:' in page.locator('#scan-viewport-status').inner_text()
            assert page.evaluate('window.scan2cadViewer.proposalCount')==1
            reveal_studio_control(page, '#clean-show-after').click()
            assert 'Možný výsledek:' in page.locator('#scan-viewport-status').inner_text()
            assert page.evaluate('window.scan2cadViewer.proposalCount')==0
            reveal_studio_control(page, '#clean-confirm').check()
            assert page.locator('#clean-accept').is_enabled()
            reveal_studio_control(page, '#clean-accept').click()
            wait_for_browser_condition(page,"document.querySelector('#clean-review').textContent.includes('Vyčištěný sken')")
            assert page.locator('#asset-list option').count()==3
            browser.close()

        from scan2cad_recovery.store import Store
        store=Store(workspace)
        with store.connect() as connection:
            source_row=store.row(connection,'assets',asset['asset_id'],project['id'])
        source_bytes=store.read_checked(project['id'],source_row['relative_path'],raw_digest)
        assert hashlib.sha256(source_bytes).hexdigest()==raw_digest
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_cleaning_area_selection_and_undo_are_asset_scoped_in_chromium(
    tmp_path: Path,
) -> None:
    import numpy as np
    import trimesh
    from scan2cad_recovery.store import Store
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='clean-region-asset-ui-'+'r'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'clean-region-asset-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        headers={'Authorization':f'Bearer {token}'}
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            project=client.post('/api/v1/projects',headers=headers,
                                json={'name':'Asset-scoped cleaning'}).json()
            points=np.asarray(trimesh.creation.icosphere(subdivisions=2,radius=10).vertices,dtype=np.float64)
            assets=[]
            revision=project['revision']
            for name,offset in (('asset-a.ply',0),('asset-b.ply',40)):
                source=tmp_path/name
                write_binary_ply(source,points+np.array([offset,0,0]))
                uploaded=client.post(
                    f"/api/v1/projects/{project['id']}/upload?expected_revision={revision}&filename={name}",
                    headers={**headers,'Content-Type':'application/octet-stream'},content=source.read_bytes(),
                ).json()
                revision=uploaded['revision'];assets.append(uploaded)
            mesh_path=tmp_path/'manual-region.stl'
            trimesh.creation.icosphere(subdivisions=2,radius=10).export(mesh_path)
            manual_asset=client.post(
                f"/api/v1/projects/{project['id']}/upload?expected_revision={revision}&filename=manual-region.stl",
                headers={**headers,'Content-Type':'application/octet-stream'},content=mesh_path.read_bytes(),
            ).json()
            revision=manual_asset['revision'];assets.append(manual_asset)
            for asset in assets:
                calibrated=client.post(f"/api/v1/projects/{project['id']}/calibrate",headers=headers,json={
                    'expected_revision':revision,'asset_id':asset['asset_id'],
                    'scale_mm_per_source_unit':1,'reference_id':'measured synthetic test length',
                    'user_confirmed':True,
                }).json()
                revision=calibrated['revision']
            preview=client.get(
                f"/api/v1/projects/{project['id']}/assets/{assets[0]['asset_id']}/preview?max_points=3000&scan_frame=true",
                headers=headers,
            )
            assert preview.status_code==200 and preview.json()['display_points']
            preview_doc=preview.json()
            store=Store(tmp_path/'clean-region-asset-workspace')
            with store.connect() as connection:
                stored_asset=store.row(connection,'assets',manual_asset['asset_id'],project['id'])
            raw_sha256=stored_asset['sha256']
            raw_before=store.read_checked(project['id'],stored_asset['relative_path'],raw_sha256)

        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1280,'height':960})
            page.set_default_timeout(30_000)
            page.goto(base+'/studio/')
            page.locator('#studio-language').select_option('cs')
            select_saved_project_in_browser(page,project['id'])
            page.locator('#wizard-scan-select').select_option(assets[0]['asset_id'])
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            page.locator('#studio-primary-nav a[href="#editor-panel"]').click()
            reveal_studio_control(page, '#cleaning-kind')
            reveal_studio_control(page, '#cleaning-kind').select_option('region')
            reveal_studio_control(page, '#clean-region-pick').click()
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Klikáním označte místa na povrchu')")
            canvas_element=page.locator('#scan-viewport')
            brush=page.evaluate("""({points,bounds})=>{
                const canvas=document.querySelector('#scan-viewport');
                canvas.scrollIntoView({behavior:'instant',block:'center'});
                const rect=canvas.getBoundingClientRect(),min=bounds.min,max=bounds.max;
                const camera={center:min.map((v,i)=>(v+max[i])/2),extent:Math.max(...max.map((v,i)=>v-min[i])),yaw:.65,pitch:.38,zoom:1,nearClip:.1,farClip:100};
                camera.zoom=window.Scan2CADCameraProjection.fitZoomForPointSets([points],camera,canvas.clientWidth,canvas.clientHeight);
                for(const point of points){
                    const [x,y]=window.Scan2CADCameraProjection.projectPointToScreen(point,camera,canvas.clientWidth,canvas.clientHeight);
                    if(Number.isFinite(x)&&Number.isFinite(y)&&x>12&&y>12&&x<rect.width-12&&y<rect.height-12)return {x,y};
                }
                return null;
            }""",{"points":preview_doc['display_points'],"bounds":preview_doc['bounds']})
            assert brush
            canvas_element.click(position=brush)
            wait_for_browser_condition(page,"document.querySelectorAll('#clean-region-strokes li').length===1")
            reveal_studio_control(page, '#clean-region-role').select_option('keep')
            canvas_element.click(position=brush)
            wait_for_browser_condition(page,"document.querySelectorAll('#clean-region-strokes li').length===2")
            assert 'Odebrat' in page.locator('#clean-region-strokes').text_content()
            assert 'Zachovat' in page.locator('#clean-region-strokes').text_content()
            reveal_studio_control(page, '#clean-region-role').select_option('remove')
            reveal_studio_control(page, '#clean-region-rectangle').click()
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Tažením nakreslete obdélník')")
            canvas_element=page.locator('#scan-viewport')
            canvas_element.evaluate("canvas => canvas.scrollIntoView({behavior:'instant', block:'center'})")
            canvas=canvas_element.bounding_box()
            assert canvas
            x1=canvas['x']+10;y1=canvas['y']+10
            x2=canvas['x']+canvas['width']-10;y2=canvas['y']+canvas['height']-10
            page.mouse.move(x1,y1);page.mouse.down();page.mouse.move(x2,y2,steps=8);page.mouse.up()
            wait_for_browser_condition(page,"document.querySelectorAll('#clean-region-strokes li').length > 2")
            asset_a_remove_count=page.locator('#clean-region-strokes li').evaluate_all(
                "nodes=>nodes.filter(node=>node.firstChild?.textContent?.startsWith('Odebrat ·')).length")
            asset_a_keep_count=page.locator('#clean-region-strokes li').evaluate_all(
                "nodes=>nodes.filter(node=>node.firstChild?.textContent?.startsWith('Zachovat ·')).length")
            assert 1<=asset_a_remove_count<=32 and asset_a_keep_count==1
            asset_a_count=asset_a_remove_count+asset_a_keep_count

            reveal_studio_control(page, '#asset-list').select_option(assets[1]['asset_id'])
            wait_for_browser_condition(page,"document.querySelector('#wizard-stat-name').textContent.includes('asset-b.ply')")
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            assert page.locator('#clean-region-strokes li').count()==0
            assert page.locator('#clean-region-undo').is_disabled()

            reveal_studio_control(page, '#asset-list').select_option(assets[0]['asset_id'])
            wait_for_browser_condition(page,"document.querySelector('#wizard-stat-name').textContent.includes('asset-a.ply')")
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            assert page.locator('#clean-region-strokes li').count()==asset_a_count
            assert page.locator('#clean-region-undo').is_enabled()
            reveal_studio_control(page, '#clean-region-undo').click()
            assert page.locator('#clean-region-strokes li').count()==2
            reveal_studio_control(page, '#clean-region-undo').click()
            assert page.locator('#clean-region-strokes li').count()==1
            reveal_studio_control(page, '#clean-region-undo').click()
            assert page.locator('#clean-region-strokes li').count()==0

            reveal_studio_control(page, '#clean-region-lasso').click()
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Tažením obkreslete viditelné body skenu')")
            canvas_element=page.locator('#scan-viewport')
            canvas_element.evaluate("canvas => canvas.scrollIntoView({behavior:'instant', block:'center'})")
            canvas=canvas_element.bounding_box();assert canvas
            left=canvas['x']+2;right=canvas['x']+canvas['width']-2
            top=canvas['y']+2;bottom=canvas['y']+canvas['height']-2
            page.mouse.move(left,canvas['y']+canvas['height']*.5);page.mouse.down()
            for x,y in ((canvas['x']+canvas['width']*.5,top),(right,canvas['y']+canvas['height']*.5),
                        (canvas['x']+canvas['width']*.5,bottom),(left,canvas['y']+canvas['height']*.5)):
                page.mouse.move(x,y,steps=5)
            page.mouse.up()
            assert 0<page.locator('#clean-region-strokes li').count()<=32,page.locator('#clean-region-status').text_content()

            reveal_studio_control(page, '#asset-list').select_option(manual_asset['asset_id'])
            wait_for_browser_condition(page,"document.querySelector('#wizard-stat-name').textContent.includes('manual-region.stl')")
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            reveal_studio_control(page, '#clean-region-rectangle').click()
            wait_for_browser_condition(page,"document.querySelector('#workflow-feedback').textContent.includes('Tažením nakreslete obdélník')")
            canvas_element=page.locator('#scan-viewport')
            canvas_element.evaluate("canvas => canvas.scrollIntoView({behavior:'instant', block:'center'})")
            canvas=canvas_element.bounding_box();assert canvas
            # Start on the canvas surface, inside its rounded corners.
            page.mouse.move(canvas['x']+12,canvas['y']+12);page.mouse.down()
            page.mouse.move(canvas['x']+canvas['width']-12,canvas['y']+canvas['height']-12,steps=8)
            page.mouse.up()
            assert 0<page.locator('#clean-region-strokes li').count()<=32
            reveal_studio_control(page, '#clean-propose').click()
            try:
                page.locator('#clean-adjust').wait_for(state='visible',timeout=8_000)
            except Exception as error:
                raise AssertionError({'log':page.locator('#log').text_content(),
                    'region_status':page.locator('#clean-region-status').inner_text(),
                    'region_count':page.locator('#clean-region-strokes li').count(),
                    'review':page.locator('#clean-review').inner_text()}) from error
            assert page.locator('#clean-comparison').is_visible()
            reveal_studio_control(page, '#clean-show-after').click()
            wait_for_browser_condition(page,"document.querySelector('#scan-viewport-status').textContent.includes('Možný výsledek:')")
            reveal_studio_control(page, '#clean-show-before').click()
            wait_for_browser_condition(page,"document.querySelector('#scan-viewport-status').textContent.includes('Před úpravou:')")
            revision_match = re.search(
                r'revize (\d+)', page.locator('#project').text_content() or ""
            )
            assert revision_match is not None
            proposal_revision=int(revision_match.group(1))
            page.locator('#clean-region-strokes li button').first.click()
            reveal_studio_control(page, '#clean-adjust').click()
            wait_for_browser_condition(page,f"document.querySelector('#project').textContent.includes('revize {proposal_revision+1}')")
            assert store.read_checked(project['id'],stored_asset['relative_path'],raw_sha256)==raw_before
            browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)



def test_reopening_saved_symmetry_review_uses_current_project_revision(
    tmp_path: Path,
) -> None:
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='symmetry-reopen-ui-'+'s'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
        '--data-dir',str(tmp_path/'symmetry-reopen-workspace'),'--port',str(port)],
        cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base,timeout=30,trust_env=False) as client:
            headers={'Authorization':f'Bearer {token}'}
            for _ in range(120):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('HTTP server did not start')
            project=client.post('/api/v1/projects',headers=headers,
                                json={'name':'Symmetry reopen'}).json()
            upload=client.post(f"/api/v1/projects/{project['id']}/upload?expected_revision=0&filename=scan.ply",
                headers={**headers,'Content-Type':'application/octet-stream'},content=PLY.read_bytes()).json()
            proposal=client.post(f"/api/v1/projects/{project['id']}/scan-cleaning/symmetry/propose",
                headers=headers,json={'asset_id':upload['asset_id'],'mode':'MIRROR_PLANE',
                    'expected_revision':upload['revision'],'plane_point':[0,0,0],
                    'plane_normal':[1,0,0]}).json()
            assert proposal.get('workflow_id')
            resume_requests=[]
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':960})
                page.on('request',lambda request:resume_requests.append(request.post_data_json)
                    if request.url.endswith(f"/scan-cleaning/{proposal['workflow_id']}/resume")
                    and request.method=='POST' else None)
                page.goto(base+'/studio/')
                page.locator('#studio-language').select_option('cs')
                select_saved_project_in_browser(page,project['id'])
                wait_for_browser_condition(page, "document.querySelector('#wizard-cleaning-select').options.length>1")
                loaded_revision=int(page.locator('#project').text_content().strip().rsplit(' ',1)[-1])
                page.locator('#wizard-cleaning-select').select_option(proposal['workflow_id'])
                page.locator('#wizard-open-cleaning').click()
                wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('Návrh') || document.querySelector('#project').textContent.includes('revize')")
                wait_for_browser_condition(page, f"document.querySelector('#project').textContent.endsWith('revize {loaded_revision+1}')")
                assert resume_requests and resume_requests[-1]['expected_revision']==loaded_revision
                assert 'Projekt se mezitím změnil' not in page.locator('#log').text_content()
                assert len(client.get(f"/api/v1/projects/{project['id']}/cad/candidates",headers=headers).json())==0
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def set_chromium_page_zoom(
    context: Any, page: Any, zoom: float
) -> dict[str, float | int]:
    """Set real Chrome page zoom through a temporary extension service worker."""
    workers = context.service_workers
    if not workers:
        workers = [context.wait_for_event('serviceworker', timeout=10_000)]
    assert workers, 'Chromium zoom extension service worker did not start'
    result = workers[0].evaluate("""async zoom => {
        const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
        if (!tab) throw new Error('No active tab for page zoom');
        await chrome.tabs.setZoom(tab.id, zoom);
        return chrome.tabs.getZoom(tab.id);
    }""", zoom)
    assert result == zoom
    expected_width = page.viewport_size['width'] / zoom
    expected_height = page.viewport_size['height'] / zoom
    page.wait_for_function(
        'expected => innerWidth === expected.width && innerHeight === expected.height && devicePixelRatio === expected.dpr',
        arg={'width': expected_width, 'height': expected_height, 'dpr': zoom},
        timeout=5_000,
    )
    return cast(
        dict[str, float | int],
        page.evaluate('({width: innerWidth, height: innerHeight, dpr: devicePixelRatio})'),
    )


def test_chromium_200_percent_zoom_and_responsive_accessibility(tmp_path: Path) -> None:
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if chrome is None:
        pytest.skip('Chromium unavailable')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    token = 'zoom-e2e-token-' + 'z' * 40
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen(
        [sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path / 'workspace'), '--port', str(port)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        base = f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base, timeout=30, trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError('HTTP server did not start')
            with playwright.sync_playwright() as pw:
                extension = tmp_path / 'zoom-extension'
                extension.mkdir()
                (extension / 'manifest.json').write_text(
                    '{"manifest_version":3,"name":"Test page zoom","version":"1.0",'
                    '"permissions":["tabs"],"background":{"service_worker":"worker.js"}}',
                    encoding='utf-8'
                )
                (extension / 'worker.js').write_text('', encoding='utf-8')
                ctx_200 = pw.chromium.launch_persistent_context(
                    str(tmp_path / 'browser-profile'), executable_path=chrome, headless=True,
                    viewport={'width': 1280, 'height': 720},
                    args=['--no-sandbox', '--disable-dev-shm-usage',
                          f'--disable-extensions-except={extension}', f'--load-extension={extension}']
                )
                page = ctx_200.new_page()
                page.goto(base + '/studio/')
                zoom_metrics = set_chromium_page_zoom(ctx_200, page, 2.0)
                assert zoom_metrics['width'] == 640 and zoom_metrics['dpr'] == 2
                page.locator('#studio-language').select_option('cs')

                nav = page.get_by_role('navigation', name='Hlavní navigace')
                assert nav.is_visible()
                links = nav.get_by_role('link')
                assert links.count() == 3
                for i in range(3):
                    box = links.nth(i).bounding_box()
                    assert box and box['width'] > 0 and box['height'] > 0

                assert page.locator('#projects-overview').is_visible()
                nav.get_by_role('link', name='Pracovní prostor').click()
                dropzone = page.locator('#wizard-dropzone')
                assert page.locator('#projects-overview').is_visible()

                # 2. Keyboard Tab navigation and visible focus check
                page.keyboard.press('Tab')
                focused_tag = page.evaluate("document.activeElement.tagName")
                assert focused_tag in ('A', 'BUTTON', 'INPUT', 'SUMMARY', 'SELECT')
                outline = page.evaluate("""() => {
                    const el = document.activeElement;
                    const style = getComputedStyle(el);
                    return {
                        outlineStyle: style.outlineStyle,
                        outlineWidth: style.outlineWidth
                    };
                }""")
                assert outline['outlineStyle'] != 'none' or outline['outlineWidth'] != '0px'

                # 3. 4K resolution (3840x2160) at 100% browser zoom
                set_chromium_page_zoom(ctx_200, page, 1.0)
                page.set_viewport_size({'width': 3840, 'height': 2160})
                assert nav.is_visible()
                nav.get_by_role('link', name='Projekty').click()
                page.locator('#projects-overview-name').fill('Responsive workspace')
                page.locator('#projects-overview-create button[type="submit"]').click()
                page.locator('#editor-panel').wait_for(state='visible')
                nav.get_by_role('link', name='Pracovní prostor').click()
                assert page.locator('#editor-panel').is_visible()
                assert dropzone.is_visible()
                dz_box = dropzone.bounding_box()
                assert dz_box and dz_box['width'] > 200 and dz_box['height'] > 50
                cols_4k = page.evaluate("getComputedStyle(document.querySelector('#editor-workspace')).gridTemplateColumns.trim().split(' ').length")
                assert cols_4k == 3
                assert page.locator('#editor-sidebar').is_hidden()

                # 4. Return to 1280x720 at actual 200% page zoom and perform Basic upload and scale
                page.set_viewport_size({'width': 1280, 'height': 720})
                zoom_metrics = set_chromium_page_zoom(ctx_200, page, 2.0)
                assert zoom_metrics['width'] == 640 and zoom_metrics['dpr'] == 2, zoom_metrics
                nav.get_by_role('link', name='Pracovní prostor').click()
                assert page.locator('#pipeline-wizard').is_visible()
                upload_files_in_browser(page, str(PLY))
                wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display !== 'none'")
                mm_preset = page.locator('.wizard-scale-preset[data-unit="mm"]')
                assert mm_preset.is_visible()
                mm_preset.click()
                run_btn = page.locator('#wizard-prepare-btn')
                page.wait_for_function("() => document.querySelector('#wizard-prepare-btn')?.disabled === false", timeout=15_000)
                assert run_btn.is_enabled()
                btn_box = run_btn.bounding_box()
                assert btn_box and btn_box['width'] > 80 and btn_box['height'] > 30
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                run_btn.click()
                page.locator('#wizard-step-3').wait_for(state='visible')

                ctx_200.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)


def test_chromium_discards_copilot_results_after_project_switch(tmp_path: Path) -> None:
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if chrome is None:
        pytest.skip('Chromium unavailable')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    token = 'browser-copilot-token-' + 'c' * 40
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([sys.executable, '-m', 'scan2cad_recovery.server',
        '--data-dir', str(tmp_path / 'workspace'), '--port', str(port)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base, timeout=85, trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.1)
            else:
                raise AssertionError('HTTP server did not start')
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True,
                args=['--no-sandbox', '--disable-dev-shm-usage'])
            page = browser.new_page(viewport={'width': 1280, 'height': 960})
            page.goto(base + '/studio/')
            page.locator('#studio-language').select_option('cs')
            create_project_in_browser(page, 'Copilot A')
            project_a = page.evaluate('window.state.project.id')
            page.locator('#studio-primary-nav a[href="#projects-overview"]').click()
            page.locator('#projects-overview-name').fill('Copilot B')
            page.locator('#projects-overview-create button[type="submit"]').click()
            page.locator('#editor-panel').wait_for(state='visible')
            project_b = page.evaluate('window.state.project.id')
            assert project_a != project_b
            open_model_workflow_in_browser(page)
            page.locator(f'#project-list option[value="{project_a}"]').wait_for(state='attached')
            project_select = reveal_studio_control(page, '#project-list')
            project_select.select_option(project_a)
            for _ in range(100):
                if page.evaluate('window.state.project.id') == project_a:
                    break
                page.wait_for_timeout(50)
            else:
                raise AssertionError('Project A did not load')
            for _ in range(100):
                if 'Projekt obnoven.' in page.locator('#log').text_content():
                    break
                page.wait_for_timeout(50)
            page.evaluate("window.state.candidate={candidate_id:'candidate-a'}; window.jumpToWizardStep(4)")

            held_copilot_routes = []
            project_b_preview_requests = []
            page.route('**/api/v1/projects/*/ai/copilot-tune', lambda route: held_copilot_routes.append(route))
            page.on('request', lambda request: project_b_preview_requests.append(request.url)
                    if f'/projects/{project_b}/cad/candidates/' in request.url else None)
            page.locator('#wizard-copilot-panel > summary').click()
            reveal_studio_control(page, '#copilot-input').fill('uprav model')
            reveal_studio_control(page, '#copilot-send-btn').click()
            for _ in range(100):
                if held_copilot_routes:
                    break
                page.wait_for_timeout(50)
            else:
                raise AssertionError('Copilot request did not start')
            project_select.select_option(project_b)
            for _ in range(100):
                if page.evaluate('window.state.project.id') == project_b:
                    break
                page.wait_for_timeout(50)
            else:
                raise AssertionError('Project B did not load')
            page.wait_for_timeout(500)
            held_copilot_routes[0].fulfill(status=200, json={
                'action': 'MODEL_UPDATED', 'revision': 1, 'candidate_id': 'candidate-a-updated',
                'artifacts': {}, 'validation': {},
            })
            page.wait_for_timeout(300)
            assert page.evaluate('window.state.project.id') == project_b
            assert page.evaluate('window.state.candidate') is None
            assert project_b_preview_requests == []

            project_select.select_option(project_a)
            for _ in range(100):
                if page.evaluate('window.state.project.id') == project_a:
                    break
                page.wait_for_timeout(50)
            page.wait_for_timeout(500)
            page.unroute('**/api/v1/projects/*/ai/copilot-tune')
            page.evaluate("""() => {
                window.state.candidate = {candidate_id: 'candidate-a'};
                window.jumpToWizardStep(4);
                document.querySelector('#wizard-copilot-panel').open = true;
            }""")
            page.route('**/api/v1/projects/*/ai/copilot-tune', lambda route: route.fulfill(
                status=200, json={
                    'action': 'CONSULTATION',
                    'reply': '```python\\nimport cadquery as cq\\n```',
                }))
            reveal_studio_control(page, '#copilot-input').fill('ukaž kód')
            reveal_studio_control(page, '#copilot-send-btn').click()
            page.locator('.btn-apply-to-editor').wait_for(state='visible')
            page.evaluate("""() => {
                const list = document.querySelector('#candidate-list');
                list.add(new Option('Jiný návrh', 'candidate-other'));
                list.value = 'candidate-other';
                list.dispatchEvent(new Event('change', {bubbles: true}));
            }""")
            page.locator('.btn-apply-to-editor').click()
            assert page.locator('#hub-code-editor').input_value() == ''
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)
@pytest.mark.parametrize('smart_available', [True, False], ids=['smart-engine', 'cpu-fallback'])
def test_chromium_reconstruction_job_pause_resume_cancel_controls(
    tmp_path: Path, smart_available: bool
) -> None:
    import json

    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if chrome is None:
        pytest.skip('Chromium unavailable')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    token = 'browser-resume-token-' + 'c' * 40
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([
        sys.executable, '-m', 'scan2cad_recovery.server',
        '--data-dir', str(tmp_path / 'workspace'), '--port', str(port),
    ], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=base, timeout=85, trust_env=False) as client:
            for _ in range(120):
                try:
                    if client.get('/health').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.1)
            else:
                raise AssertionError('HTTP server did not start')

            with playwright.sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=chrome, headless=True,
                    args=['--no-sandbox', '--disable-dev-shm-usage'],
                )
                page = browser.new_page(viewport={'width': 1280, 'height': 960})
                state: dict[str, Any] = {
                    'status': 'RUNNING', 'resume_reads': None,
                    'status_history': [], 'actions': [],
                }

                def version(route: Any) -> None:
                    response = route.fetch()
                    payload = response.json()
                    payload.setdefault('capabilities', {})['smart_reconstruction'] = smart_available
                    payload['capabilities']['cad_reconstruction'] = True
                    route.fulfill(response=response, json=payload)

                def job_api(route: Any) -> None:
                    request = route.request
                    if request.method == 'POST' and urlsplit(request.url).path.endswith('/reconstruction-jobs'):
                        state['actions'].append('create')
                        route.fulfill(status=202, json={
                            'id': 'workflow-browser-e2e', 'status': 'RUNNING',
                            'current_step': 'scan_loaded',
                            'progress': {'type': 'QUEUED', 'stage': 'scan_loaded',
                                         'completed_stages': 0,
                                         'total_stages': 7 if smart_available else 1},
                            'events_url': '/unused',
                        })
                        return
                    if request.method == 'GET':
                        if state['resume_reads'] is not None:
                            if state['resume_reads'] == 0:
                                state['status'] = 'RUNNING'
                                state['resume_reads'] = 1
                            elif state['resume_reads'] <= 4:
                                state['status'] = 'RUNNING'
                                state['resume_reads'] += 1
                            else:
                                state['status'] = 'PAUSED'
                                state['resume_reads'] = None
                        state['status_history'].append(state['status'])
                        route.fulfill(json={
                            'id': 'workflow-browser-e2e', 'status': state['status'],
                            'current_step': 'scan_loaded',
                            'last_saved_stage': 'scan_loaded' if state['status'] == 'PAUSED' else None,
                            'progress': {'type': 'STAGE_STARTED',
                                         'stage': ('point_cloud_analyzed' if smart_available
                                                   else 'cpu_general_reconstruction'),
                                         'completed_stages': 1,
                                         'total_stages': 7 if smart_available else 1},
                            'resume_available': state['status'] == 'PAUSED',
                        })
                        return
                    route.continue_()

                def workflow_api(route: Any) -> None:
                    action = route.request.url.rsplit('/', 1)[-1]
                    state['actions'].append(action)
                    if action == 'pause':
                        state['status'] = 'PAUSED'
                    elif action == 'resume':
                        state['status'] = 'RUNNING'
                        state['resume_reads'] = 0
                    elif action == 'cancel':
                        state['status'] = 'CANCELLED'
                    route.fulfill(json={'status': state['status']})

                page.route('**/api/v1/version', version)
                page.route('**/api/v1/projects/*/smart-gpu/reconstruction-jobs**', job_api)
                page.route('**/api/v1/workflows/workflow-browser-e2e/*', workflow_api)
                page.goto(base + '/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page, 'Job controls')
                open_model_workflow_in_browser(page)
                upload_files_in_browser(page, str(PLY))
                wait_for_browser_condition(
                    page, "document.querySelector('#asset').textContent.includes(name)",
                    arg=Path(PLY).name,
                )
                page.locator('.wizard-scale-preset[data-unit="mm"]').click()
                prepare_model_in_browser(page)
                run_button = page.locator('#wizard-run-btn')
                deadline = time.monotonic() + 15
                while not run_button.is_enabled():
                    if time.monotonic() >= deadline:
                        raise AssertionError('reconstruction button did not become enabled')
                    page.wait_for_timeout(100)
                run_button.click()
                page.locator('#wizard-reconstruction-pause').wait_for(state='visible')
                page.locator('#wizard-reconstruction-pause').click()
                page.locator('#wizard-reconstruction-resume').wait_for(state='visible')
                assert 'Úloha je přerušena' in page.locator('#wizard-reconstruction-status').inner_text()

                page.locator('#wizard-reconstruction-resume').click()
                wait_for_browser_condition(
                    page,
                    "document.querySelector('#wizard-reconstruction-status').textContent.includes('"
                    + ('Analýza povrchu' if smart_available else 'CPU rekonstrukce povrchu')
                    + "')",
                    timeout=5_000,
                )
                page.locator('#wizard-reconstruction-resume').wait_for(state='visible', timeout=5_000)
                page.locator('#wizard-reconstruction-cancel').click()
                page.locator('#wizard-reconstruction-cancel').wait_for(state='hidden')
                wait_for_browser_condition(
                    page,
                    "document.querySelector('#wizard-reconstruction-status').textContent.includes('Úloha byla zrušena.')",
                    timeout=2_000,
                )
                page.wait_for_timeout(600)
                assert page.locator('#wizard-reconstruction-status').inner_text() == 'Úloha byla zrušena.'
                assert state['actions'] == ['create', 'pause', 'resume', 'cancel']
                assert state['status_history'][0] == 'RUNNING'
                assert 'PAUSED' in state['status_history']
                first_paused = state['status_history'].index('PAUSED')
                assert first_paused >= 1
                assert set(state['status_history'][:first_paused]) == {'RUNNING'}
                assert 'RUNNING' in state['status_history'][first_paused:]
                assert 'PAUSED' in state['status_history'][first_paused + 1:-1]
                assert state['status_history'][-1] == 'CANCELLED'
                browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)


def test_chromium_first_user_and_advanced_e2e_scale_risk_export_and_return_to_project(
    tmp_path: Path,
) -> None:
    import trimesh
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if chrome is None:
        pytest.skip('Chromium unavailable')
    source = tmp_path / 'e2e-scan.ply'
    surface = trimesh.creation.icosphere(subdivisions=2)
    surface.update_faces(surface.triangles_center[:, 2] < 0.5)
    surface.remove_unreferenced_vertices()
    assert not surface.is_watertight
    surface.export(source)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        'SCAN2CAD_SESSION_TOKEN': 'e2e-user-token-' + 'u' * 40,
        'PYTHONPATH': str(ROOT) + os.pathsep + os.environ.get('PYTHONPATH', ''),
    }
    server = subprocess.Popen(
        [sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path / 'store'), '--port', str(port)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        base = f'http://127.0.0.1:{port}'
        for _ in range(120):
            try:
                if httpx.get(base + '/health', timeout=1, trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        else:
            raise AssertionError('HTTP server did not start')

        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
            page = browser.new_page(accept_downloads=True, viewport={'width': 1280, 'height': 960})

            # 1. First-user workflow: start with guided actions and closed optional tools
            page.goto(base + '/studio/')
            page.locator('#studio-language').select_option('cs')
            open_model_workflow_in_browser(page)
            assert page.locator('#wizard-step-1').is_visible()
            assert not page.locator('#advanced-tools-section').evaluate('(node) => node.open')

            # 2. File drop / upload
            upload_files_in_browser(page, str(source))
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display !== 'none'")

            # 3. Step 2: Contextual scale help
            assert page.locator('#wizard-scale-help').is_visible()
            assert 'Měřítko převádí jednotky skenu na skutečné milimetry' in page.locator('#wizard-scale-help').text_content()
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            prepare_model_in_browser(page)
            run_btn = page.locator('#wizard-run-btn')
            page.wait_for_function("() => typeof window.state?.cadReconstructionAvailable === 'boolean'", timeout=15_000)
            assert run_btn.is_enabled()
            run_btn.click()

            # 4. Step 4: Result, open surface explanation, and dominant download action
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-4').style.display !== 'none'", timeout=30_000)
            assert page.locator('#wizard-success-title').inner_text().startswith('Otevřený povrch')
            assert not page.locator('#wizard-open-surface-help').is_hidden()
            assert 'Co znamená otevřený povrch?' in page.locator('#wizard-open-surface-help').text_content()

            # Primary download action check
            step_btn = page.locator('#wizard-downloads-grid button.is-primary')
            assert step_btn.count() == 1
            assert 'STEP' in step_btn.get_attribute('aria-label')

            with page.expect_download() as download_info:
                step_btn.click()
            downloaded_path = tmp_path / 'first_user_result.step'
            download_info.value.save_as(downloaded_path)
            assert downloaded_path.stat().st_size > 100

            # 5. Advanced inspector / Candidate history: explain which scans are missing.
            show_sources_in_browser(page)
            nav = page.get_by_role('navigation', name='Hlavní navigace')
            nav.get_by_role('link', name='Pracovní prostor').click()
            reveal_studio_control(page, '#refresh-candidates').click()
            wait_for_browser_condition(page, "document.querySelector('#candidate-list').options.length >= 2")
            reveal_studio_control(page, '#candidate-list').select_option(index=1)
            reveal_studio_control(page, '#load-candidate').click()

            assert page.locator('#candidate-confirm').is_hidden()
            assert reveal_studio_control(page, '#candidate-cannot-confirm-reason').is_visible()
            assert 'přidejte skeny zakrytých stran' in page.locator('#candidate-cannot-confirm-reason').text_content()
            assert 'otevřený povrch' in page.locator('#candidate-cannot-confirm-reason').text_content().lower()

            # 6. Return to saved project
            nav.get_by_role('link', name='Pracovní prostor').click()
            page.locator('#pipeline-wizard').wait_for(state='visible')
            page.locator('#wizard-new-scan-btn').click()
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-1').style.display !== 'none'")
            reveal_studio_control(page, '#wizard-project-select')
            wait_for_browser_condition(page, "document.querySelectorAll('#wizard-project-select option').length >= 2")
            wait_for_browser_condition(page, "document.querySelector('#wizard-saved-scans').hidden===false", timeout=10_000)
            page.locator('#wizard-scan-select').select_option(index=1)
            assert page.locator('#wizard-open-scan').is_enabled()
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').hidden===false")

            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)
