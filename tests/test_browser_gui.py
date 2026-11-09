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
                assert 'Jednotky nelze bezpečně odhadnout' in page.locator('#wizard-step-2').text_content()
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
    playwright=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if chrome is None:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='wizard-e2e-token-'+'c'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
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
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(accept_downloads=True,viewport={'width':1280,'height':960})
                page.goto(base+'/studio/')
                page.locator('#wizard-file-input').set_input_files(str(PLY))
                page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
                page.locator('.scale-preset-btn[data-unit="mm"]').click()
                assert page.locator('#wizard-run-btn').is_enabled()
                page.locator('#wizard-run-btn').click()
                page.wait_for_function("document.querySelector('#wizard-step-4').style.display!=='none'",timeout=85_000)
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
