"""Real Chromium DOM click-through; HTTP is bridged outside browser sandbox.

This environment prohibits Chromium loopback navigation. We deliberately use a
Playwright exposed binding to send the browser UI's fetch requests to an actual
Uvicorn server. This exercises UI actions and API/worker/database integration,
but does NOT qualify as direct network/browser or native Windows acceptance.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
from pathlib import Path
import httpx
import pytest
from PIL import Image
from conftest import ROOT,PLY,find_chrome
from scan2cad_recovery.importers import write_binary_ply


def test_chromium_gui_with_same_origin_session(tmp_path):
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
                def ui_page():
                    page=context.new_page()
                    page.goto(base+'/studio/')
                    page.locator('#advanced-tools-section > summary').click()
                    page.set_default_timeout(30_000)
                    return page
                page=ui_page()
                page.locator('#name').fill('GUI E2E recovery')
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#wizard-file-input').set_input_files(str(PLY))
                page.wait_for_function("name => document.querySelector('#asset').textContent.includes(name)",arg=Path(PLY).name)
                assert 'SHA-256' not in page.locator('#asset').text_content()
                assert page.locator('#wizard-reference-photo-input').get_attribute('multiple') is not None
                reference_photo=tmp_path/'front-reference.jpg'
                Image.new('RGB',(24,16),(18,42,63)).save(reference_photo,format='JPEG')
                page.locator('#wizard-reference-photo-input').set_input_files(str(reference_photo))
                page.wait_for_function("document.querySelector('#wizard-reference-photos img')?.alt.includes('front-reference.jpg')")
                assert 'Fotky se uloží jako vizuální podklad projektu' in page.locator('#wizard-step-2').text_content()
                assert 'ani neurčují měřítko' in page.locator('#wizard-step-2').text_content()
                page.locator('#wizard-custom-scale-toggle').click()
                page.locator('#wizard-custom-scale-input').fill('1')
                page.locator('#wizard-custom-scale-reference').fill('Přibližný celkový rozměr 138 × 58 × 11 mm')
                assert page.locator('#wizard-run-btn').is_disabled()
                assert page.locator('#wizard-scale-estimate-warning').is_visible()
                page.locator('#wizard-custom-scale-toggle').click()
                saved_project=page.locator('#project-list').input_value()
                page.reload()
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#refresh-projects').click()
                page.locator('#project-list').select_option(saved_project)
                page.wait_for_function("document.querySelector('#asset-list').options.length > 1")
                page.locator('#asset-list').select_option(index=1)
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display !== 'none'",timeout=5_000)
                page.wait_for_function("document.querySelector('#wizard-reference-photos img')?.alt.includes('front-reference.jpg')",timeout=5_000)
                page.locator('#reference').fill('synthetic-fixture')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 3')")
                page.locator('#analyze').click()
                page.wait_for_function("document.querySelector('#proposal').textContent.includes('REVIEW_REQUIRED')")
                assert abs(float(page.locator('#value-hole_diameter').input_value())-5)<.01
                page.locator('#cad-confirm').check()
                page.locator('#build').click()
                page.wait_for_function("document.querySelector('#validation').textContent.includes('INSUFFICIENT_DATA')",timeout=85_000)
                assert page.locator('#downloads a').count()==6
                with page.expect_download() as download:
                    page.locator('#downloads a').filter(has_text='model.step').click()
                file_copy=tmp_path/'via_browser.step';download.value.save_as(file_copy)
                assert file_copy.stat().st_size>2000
                # Edit a locked parameter only with explicit unlock+review.
                page.locator('#refresh-candidates').click()
                page.wait_for_function("document.querySelector('#candidate-list').options.length===2")
                page.locator('#candidate-list').select_option(index=1)
                page.locator('#load-candidate').click()
                page.wait_for_function("!!document.querySelector('#edit-thickness')")
                assert float(page.locator('#edit-thickness').input_value())==pytest.approx(5.,abs=.001)
                page.locator('#edit-thickness').fill('5.5')
                page.locator('#unlock-edited').check()
                page.locator('#rebuild-confirm').check()
                page.locator('#rebuild').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 6')",timeout=85_000)
                page.wait_for_function("document.querySelector('#candidate-list').options.length===3")
                assert page.locator('#candidate-list option').count()==3
                page.wait_for_function("document.querySelector('#lineage').textContent.includes('úpravou předchozího modelu')")
                assert 'INSUFFICIENT_DATA' in page.locator('#validation').text_content()
                with page.expect_download() as rebuilt_download:
                    page.locator('#downloads a').filter(has_text='model.step').click()
                updated_file=tmp_path/'rebuilt_via_browser.step'
                rebuilt_download.value.save_as(updated_file)
                import cadquery as cq
                shape=cq.importers.importStep(str(updated_file)).val()
                assert shape.isValid() and len(shape.Solids())==1
                from math import pi
                assert shape.Volume()==pytest.approx(80*40*5.5-4*pi*2.5**2*5.5,abs=.001)
                page.locator('#name').fill('GUI E2E recovery')
                page.locator('#create').click()
                page.wait_for_function("document.querySelectorAll('#project-list option').length >= 3")
                project_labels=page.locator('#project-list option').all_text_contents()
                assert len(project_labels[1:]) == len(set(project_labels[1:]))
                page.evaluate('window.jumpToWizardStep(1)')
                page.locator('#wizard-saved-projects > summary').click()
                page.wait_for_function("document.querySelectorAll('#wizard-project-select option').length >= 3")
                saved_labels=page.locator('#wizard-project-select option').all_text_contents()
                assert len(saved_labels[1:]) == len(set(saved_labels[1:]))
                page.close()
                # Completely new DOM + JS runtime: persistence must come from SQLite.
                page=ui_page()
                page.locator('#refresh-projects').click()
                page.wait_for_function("document.querySelector('#project-list').options.length>1")
                page.locator('#project-list').select_option(index=1)
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 6')")
                page.locator('#asset-list').select_option(index=1)
                page.locator('#load-proposal').click()
                page.wait_for_function("document.querySelector('#proposal').textContent.includes('REVIEW_REQUIRED')")
                page.locator('#load-exports').click()
                page.wait_for_function("document.querySelectorAll('#downloads a').length===6")
                page.locator('#refresh-candidates').click()
                page.wait_for_function("document.querySelector('#candidate-list').options.length===3")
                if os.environ.get('SCAN2CAD_GUI_SCREENSHOT'):
                    out=Path(os.environ['SCAN2CAD_GUI_SCREENSHOT']);out.parent.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(out),full_page=True)
                # A second real GUI project uses three independently confirmed
                # reference distances and verifies that multi-calibration also
                # reaches the authoritative STEP export path.
                page.locator('#name').fill('Multi-reference calibration demo')
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#file').set_input_files(str(PLY))
                page.locator('#upload').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 1')")
                page.locator('#reference').fill('independent-three-ruler-measures')
                page.locator('#calibration-references').fill('ruler-A,10,10,0.05\nruler-B,20,20,0.05\nruler-C,30,30,0.05')
                page.locator('#cal-multi-confirm').check()
                page.locator('#calibrate-multi').click()
                page.wait_for_function("document.querySelector('#calibration-report').textContent.includes('WEIGHTED_MULTI_DISTANCE_V1')")
                assert float(page.locator('#scale').input_value())==pytest.approx(1)
                page.locator('#analyze').click()
                page.wait_for_function("document.querySelector('#proposal').textContent.includes('REVIEW_REQUIRED')")
                page.locator('#cad-confirm').check()
                page.locator('#build').click()
                page.wait_for_function("document.querySelector('#validation').textContent.includes('INSUFFICIENT_DATA')",timeout=85_000)
                assert page.locator('#downloads a').count()==6
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_multiscan_partial_adjustment_refreshes_saved_preview(tmp_path):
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
                uploads=[];adjustments=[];persisted={}
                page.on('response',lambda response:uploads.append(response.json())
                    if response.request.method=='POST' and '/upload?' in response.url else None)

                def propose(route):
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

                def adjustment(route):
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
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#name').fill('Částečná úprava zarovnání')
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#wizard-file-input').set_input_files([str(PLY),str(PLY),str(PLY)])
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 3')")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                page.locator('#wizard-run-btn').click()
                page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=30_000)
                fields=page.locator('#wizard-multiscan-adjust-controls fieldset')
                assert fields.count()==2
                fields.nth(0).locator('input[data-kind="translation"][data-axis="x"]').fill('1')
                fields.nth(1).locator('input[data-kind="translation"][data-axis="x"]').fill('2')
                page.locator('#wizard-multiscan-adjust-apply').click()
                try:
                    page.wait_for_function("document.querySelector('#wizard-multiscan-question').textContent.includes('poslední sken')",timeout=8000)
                except Exception as error:
                    question=page.locator('#wizard-multiscan-question').inner_text()
                    log=page.locator('#log').inner_text()
                    raise AssertionError(f'question={question!r} log={log!r} adjustments={adjustments!r}') from error
                assert len(adjustments)==2
                assert page.locator('#wizard-multiscan-confirm').is_disabled()
                assert 'Část úprav' in page.locator('#log').inner_text()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_first_multi_scan_upload_waits_for_scale_then_reviews_alignment(tmp_path):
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
    clouds=(points[:760],(points[100:850]-[24.,-11.,6.])@rotation)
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
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#name').fill('Více pohledů')
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#wizard-file-input').set_input_files(scans)
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")
                page.wait_for_function("document.querySelector('#log').textContent.includes('Nahrány 2 skeny')")
                assert page.locator('#wizard-scale-entry').is_visible(), page.locator('#log').inner_text()
                assert 'Zarovnat skeny' in page.locator('#wizard-run-btn').inner_text()
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                page.locator('#wizard-run-btn').click()
                page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=45_000)
                assert 'neznám' in page.locator('#wizard-multiscan-unknown').inner_text().lower()
                assert not page.locator('#wizard-multiscan-confirm').is_disabled()
                page.locator('#wizard-multiscan-confirm').click()
                page.wait_for_function("document.querySelector('#wizard-multiscan-review').hidden")
                assert 'Zarovnání je potvrzené' in page.locator('#log').inner_text()
                projects=client.get('/api/v1/projects',headers={'authorization':f'Bearer {env["SCAN2CAD_SESSION_TOKEN"]}'}).json()
                project=next(item for item in projects if item['name']=='Více pohledů')
                assets=client.get(f"/api/v1/projects/{project['id']}/assets",
                    headers={'authorization':f'Bearer {env["SCAN2CAD_SESSION_TOKEN"]}'}).json()
                assert {item['original_name'] for item in assets}>={'front.ply','back.ply'}
                assert len(assets)==3
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_add_single_scan_in_later_browser_session_and_keep_originals(tmp_path):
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
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#name').fill('Postupné pohledy')
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#wizard-file-input').set_input_files(scans[0])
                page.wait_for_function("document.querySelector('#asset').textContent.includes('front.ply')")
                page.locator('#reference').fill('Creality Ferret; uživatel potvrdil 1 mm na jednotku')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")
                project=next(item for item in client.get('/api/v1/projects',
                    headers={'authorization':f'Bearer {token}'}).json() if item['name']=='Postupné pohledy')
                calibrated=client.get(f"/api/v1/projects/{project['id']}/assets",
                    headers={'authorization':f'Bearer {token}'}).json()
                assert len(calibrated)==1 and calibrated[0]['calibrated']

                # A reload models a later session: only the project store can restore the first view.
                page.reload()
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#wizard-saved-projects > summary').click()
                page.locator('#wizard-project-select').select_option(project['id'])
                page.wait_for_function("document.querySelector('#wizard-scan-select').options.length > 1")
                page.locator('#wizard-scan-select').select_option(index=1)
                page.locator('#wizard-open-scan').click()
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display !== 'none'")
                page.locator('#wizard-multiscan-scale-confirm').check()
                page.locator('#wizard-add-scans-input').set_input_files(scans[1])
                page.wait_for_function("document.querySelector('#wizard-upload-progress').style.display === 'block'",timeout=5_000)
                try:page.locator('#wizard-multiscan-review').wait_for(state='visible',timeout=60_000)
                except Exception as error:raise AssertionError(page.locator('#log').inner_text()) from error
                assert not page.locator('#wizard-multiscan-confirm').is_disabled(), page.locator('#log').inner_text()
                page.locator('#wizard-multiscan-confirm').click()
                page.wait_for_function("document.querySelector('#wizard-multiscan-review').hidden")
                assets=client.get(f"/api/v1/projects/{project['id']}/assets",
                    headers={'authorization':f'Bearer {token}'}).json()
                assert {asset['original_name'] for asset in assets}>={'front.ply','side.ply'}
                assert len(assets)==3
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_point_cloud_without_surface_explained_in_browser(tmp_path):
    import trimesh
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    source=tmp_path/'points.ply'
    trimesh.points.PointCloud(trimesh.creation.icosphere(subdivisions=2).vertices).export(source)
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
            page.route('**/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"version":"0.6.0","capabilities":{"multiscan_registration":true,"cad_reconstruction":true,"smart_gpu_reconstruction":true}}'))
            page.goto(base+'/studio/')
            page.locator('#wizard-file-input').set_input_files(str(source))
            page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            page.locator('#wizard-run-btn').click()
            page.wait_for_function("document.querySelector('#log').textContent.includes('pouze body')", timeout=30000)
            assert 'STL, OBJ nebo PLY' in page.locator('#log').inner_text()
            assert page.locator('#wizard-step-4').is_hidden()
            browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_chromium_guided_wizard_upload_scale_and_step_download(tmp_path):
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
            if client.get('/version').json().get('capabilities',{}).get('smart_gpu_reconstruction') is not True:
                pytest.skip('Smart reconstruction runtime is unavailable; first CAD draft requires its configured engine')
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(accept_downloads=True,viewport={'width':1280,'height':960})
                reconstruct_responses=[]
                def capture_reconstruction_response(response):
                    if '/smart-gpu/reconstruct' in response.url:
                        reconstruct_responses.append({'status':response.status,'body':response.text()})
                page.on('response',capture_reconstruction_response)
                page.goto(base+'/studio/')
                page.locator('#wizard-file-input').set_input_files(str(source))
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                assert page.locator('#wizard-run-btn').is_enabled()
                page.locator('#wizard-run-btn').click()
                try:
                    page.wait_for_function("document.querySelector('#wizard-step-4').style.display!=='none'",timeout=85_000)
                except Exception as error:
                    raise AssertionError(
                        f"Wizard did not finish; status={page.locator('#log').inner_text()} "
                        f"validation={page.locator('#validation').inner_text()} "
                        f"reconstruction={reconstruct_responses}"
                    ) from error
                step=page.locator('#wizard-downloads-grid button[aria-label="CAD model (STEP)"]')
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
                shape=cq.importers.importStep(str(downloaded)).val()
                assert shape.isValid() and len(shape.Solids())==1
                page.close()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_studio_explains_when_server_lacks_multiscan(tmp_path):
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
            page.route('**/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"version":"0.5.0","capabilities":{}}'))
            page.goto(base+'/studio/')
            notice=page.locator('#wizard-multiscan-capability')
            notice.wait_for(state='visible')
            assert 'Tento server neumí spojit více skenů' in notice.inner_text()
            assert 'Jeden sken můžete nahrát běžně' in notice.inner_text()
            page.close();browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_studio_disables_reconstruction_when_smart_engine_is_unavailable(tmp_path):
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
            page.route('**/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"version":"0.6.0","capabilities":{"multiscan_registration":true,"cad_reconstruction":false,"smart_gpu_reconstruction":false}}'))
            page.goto(base+'/studio/')
            page.locator('#wizard-file-input').set_input_files(str(source))
            page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            assert page.locator('#wizard-run-btn').is_disabled()
            notice=page.locator('#wizard-cad-capability')
            notice.wait_for(state='visible')
            assert 'Tvorba modelu teď není dostupná' in notice.inner_text()
            assert page.locator('#wizard-stat-name').inner_text().startswith('Sken: preview-only.stl')
            page.close();browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_chromium_guided_wizard_recovers_when_reconstruction_fails(tmp_path):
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
                page.route('**/version',lambda route:route.fulfill(status=200,content_type='application/json',
                body='{"version":"0.6.0","capabilities":{"multiscan_registration":true,"cad_reconstruction":true,"smart_gpu_reconstruction":true}}'))
                page.route('**/smart-gpu/reconstruct',lambda route:route.fulfill(
                    status=503,content_type='application/json',body='{"detail":"ENGINE_UNAVAILABLE"}'))
                page.goto(base+'/studio/')
                page.locator('#wizard-file-input').set_input_files(str(PLY))
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                with page.expect_response('**/smart-gpu/reconstruct') as response:
                    page.locator('#wizard-run-btn').click()
                assert response.value.status==503
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
                assert page.locator('#wizard-step-3').is_hidden()
                assert page.locator('#wizard-run-btn').is_enabled()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_chromium_additional_scans_include_saved_project_scans(tmp_path):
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
                proposal_bodies=[]
                def capture_proposal(route):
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
                uploads=[]
                page.on('response',lambda response: uploads.append(response.json())
                        if response.request.method=='POST' and '/upload?' in response.url else None)
                page.goto(base+'/studio/')
                page.locator('#wizard-file-input').set_input_files(str(PLY))
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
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
                page.locator('#wizard-saved-projects > summary').click()
                page.wait_for_function("document.querySelectorAll('#wizard-project-select option').length>1")
                page.locator('#wizard-project-select').select_option(project_id)
                page.locator('#wizard-scan-select').select_option(uploads[0]['asset_id'])
                page.locator('#wizard-open-scan').click()
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('#wizard-multiscan-scale-confirm').check()
                page.locator('#wizard-add-scans-input').set_input_files(str(PLY))
                try:
                    page.wait_for_function("document.querySelector('#wizard-multiscan-review').hidden===false",timeout=8000)
                except Exception as error:
                    raise AssertionError(f"status={page.locator('#log').inner_text()} uploads={uploads} proposals={proposal_bodies}") from error
                assert len(uploads)==2
                assert proposal_bodies[0]['asset_ids']==[uploads[0]['asset_id'],uploads[1]['asset_id']]
                assert 'původní skeny zůstávají uložené.' in page.locator('#log').inner_text().lower()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_fixture_cut_review_asks_specific_question_and_requires_preview_acknowledgement(tmp_path):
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
                page.locator('#wizard-saved-projects > summary').click()
                page.locator('#wizard-project-select').select_option(project['id'])
                page.wait_for_function("document.querySelector('#project').textContent.includes('Fixture cut review')")
                page.locator('#wizard-scan-select').select_option(asset['asset_id'])
                page.locator('#wizard-open-scan').click()
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#scan-cleaning-panel > summary').click()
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
                page.locator('#cleaning-kind').select_option('manual')
                for key,value in {'px':'0','py':'0','pz':'0','nx':'0','ny':'0','nz':'1'}.items():
                    page.locator(f'#clean-cut-{key}').fill(value)
                page.locator('#clean-propose').click()
                page.wait_for_function("document.querySelector('#clean-review').textContent.includes('Otázka: Jsou oranžové plochy')")
                review=page.locator('#clean-review').inner_text()
                assert 'Otázka: Jsou oranžové plochy pouze spodní přípravek, bez části svislého dílu?' in review
                assert '120' in review and '17' in review and 'zakrytý povrch je neznámý' in review
                assert page.locator('#clean-face-label').inner_text()==\
                    'Potvrzuji: oranžově označené plochy jsou pouze přípravek, nikoli svislý díl.'
                assert not page.locator('#clean-comparison').is_hidden()
                assert not page.locator('#clean-confirm-wrap').is_hidden()
                assert not page.locator('#clean-confirm-faces').is_checked()
                assert not page.locator('#clean-confirm').is_checked()
                assert page.locator('#clean-accept').is_disabled()
                page.locator('#clean-confirm-faces').check()
                assert page.locator('#clean-accept').is_disabled()
                page.locator('#clean-confirm').check()
                assert page.locator('#clean-accept').is_enabled()
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)


def test_reopening_saved_symmetry_review_uses_current_project_revision(tmp_path):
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
                page.locator('#wizard-saved-projects > summary').click()
                page.locator('#wizard-project-select').select_option(project['id'])
                page.wait_for_function("document.querySelector('#wizard-cleaning-select').options.length>1")
                loaded_revision=int(page.locator('#project').text_content().strip().rsplit(' ',1)[-1])
                page.locator('#wizard-cleaning-select').select_option(proposal['workflow_id'])
                page.locator('#wizard-open-cleaning').click()
                page.wait_for_function("document.querySelector('#clean-review').textContent.includes('Návrh') || document.querySelector('#project').textContent.includes('revize')")
                page.wait_for_function(f"document.querySelector('#project').textContent.endsWith('revize {loaded_revision+1}')")
                assert resume_requests and resume_requests[-1]['expected_revision']==loaded_revision
                assert 'Projekt se mezitím změnil' not in page.locator('#log').inner_text()
                assert len(client.get(f"/api/v1/projects/{project['id']}/cad/candidates",headers=headers).json())==0
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)
