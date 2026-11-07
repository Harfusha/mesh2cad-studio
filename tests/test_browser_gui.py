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
from conftest import ROOT,PLY,find_chrome


def test_chromium_gui_with_explicit_network_bridge(tmp_path):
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
            html=(ROOT/'web/index.html').read_text().replace('<script src="/studio/app.js"></script>','')
            javascript=(ROOT/'web/app.js').read_text()
            def bridge_request(body):
                raw=base64.b64decode(body['data']) if body.get('data') else None
                result=client.request(body.get('method','GET'),body['url'],headers=body.get('headers') or {},content=raw)
                headers={'content-type':result.headers.get('content-type','application/json')}
                if 'content-disposition' in result.headers:
                    headers['content-disposition']=result.headers['content-disposition']
                return {'status':result.status_code,'headers':headers,'data':base64.b64encode(result.content).decode()}
            fetch_code='''
             window.fetch=async function(url,options={}) {
               const input=options.body;
               let binary='';
               if(input){const bytes=input instanceof ArrayBuffer ? new Uint8Array(input) :
                new TextEncoder().encode(typeof input==='string'?input:String(input));
                for(let i=0;i<bytes.length;i+=16000)binary+=String.fromCharCode(...bytes.subarray(i,i+16000));}
               const result=await window.pythonFetch({url,method:options.method||'GET',headers:options.headers||{},
                 data:binary?btoa(binary):''});
               const payload=Uint8Array.from(atob(result.data),c=>c.charCodeAt(0));
               return new Response(payload,{status:result.status,headers:result.headers});
             }
            '''
            with playwright.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                context=browser.new_context(accept_downloads=True,viewport={'width':1280,'height':960})
                def ui_page():
                    page=context.new_page()
                    page.expose_function('pythonFetch',bridge_request)
                    page.set_content(html)
                    page.add_script_tag(content=fetch_code)
                    page.add_script_tag(content=javascript)
                    page.set_default_timeout(30_000)
                    return page
                page=ui_page()
                page.locator('#token').fill(token)
                page.locator('#name').fill('GUI E2E recovery')
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#file').set_input_files(str(PLY))
                page.locator('#upload').click()
                page.wait_for_function("document.querySelector('#asset').textContent.includes('SHA-256')")
                page.locator('#reference').fill('synthetic-fixture')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")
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
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 5')",timeout=85_000)
                assert page.locator('#candidate-list option').count()==3
                assert 'parent_candidate_id' in page.locator('#lineage').text_content()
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
                page=ui_page();page.locator('#token').fill(token)
                page.locator('#refresh-projects').click()
                page.wait_for_function("document.querySelector('#project-list').options.length>1")
                page.locator('#project-list').select_option(index=1)
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 5')")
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
