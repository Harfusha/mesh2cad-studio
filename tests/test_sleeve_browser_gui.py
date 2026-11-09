"""Actual Chromium DOM clicks, bridged HTTP to a real loopback Uvicorn process.

This is NOT direct native Windows/Tauri connectivity or human confirmation.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
from pathlib import Path
import httpx,pytest
from conftest import ROOT,find_chrome


def test_sleeve_gui_project_registration_analysis_step_rebuild(tmp_path):
    sync=pytest.importorskip('playwright.sync_api')
    browser_exe=find_chrome()
    if not browser_exe:pytest.skip('CHROMIUM_NOT_INSTALLED')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='sleeve-ui-'+('X'*45)
    proc=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path/'workspace'),
                           '--port',str(port)],env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,
                           'PYTHONPATH':str(ROOT)},cwd=ROOT,stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=100,trust_env=False) as client:
            for _ in range(90):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.12)
            else:raise AssertionError('Uvicorn did not start')
            html=client.get('/studio/').text.replace('<script src="/studio/app.js"></script>','').replace('<script src="/studio/viewer.js"></script>','')
            js=(ROOT/'web/app.js').read_text();viewer=(ROOT/'web/viewer.js').read_text()
            def bridge(req):
                raw=base64.b64decode(req['data']) if req.get('data') else None
                result=client.request(req.get('method','GET'),req['url'],content=raw,
                                      headers=req.get('headers') or {})
                return {'status':result.status_code,'headers':{'content-type':result.headers.get('content-type','application/json')},
                        'data':base64.b64encode(result.content).decode()}
            shim='''window.fetch=async (path,opts={})=>{
              const body=opts.body;let raw='';if(body){const bytes=body instanceof ArrayBuffer?new Uint8Array(body):
              new TextEncoder().encode(typeof body==='string'?body:String(body));
              for(let i=0;i<bytes.length;i+=10000)raw+=String.fromCharCode(...bytes.subarray(i,i+10000));}
              const d=await window.bridgeFetch({url:path,method:opts.method||'GET',headers:opts.headers||{},data:raw?btoa(raw):''});
              return new Response(Uint8Array.from(atob(d.data),c=>c.charCodeAt(0)),
               {status:d.status,headers:d.headers});};'''
            with sync.sync_playwright() as p:
                browser=p.chromium.launch(executable_path=browser_exe,headless=True,
                        args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(accept_downloads=True,viewport={'width':1250,'height':950})
                page.set_default_timeout(50_000)
                page.expose_function('bridgeFetch',bridge)
                page.set_content(html);page.add_script_tag(content=viewer)
                page.add_script_tag(content=shim);page.add_script_tag(content=js)
                page.locator('#advanced-tools-section > summary').click()
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                file=ROOT/'fixtures/synthetic_annular_sleeve.ply'
                page.locator('#file').set_input_files(str(file));page.locator('#upload').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 1')")
                page.locator('#cal-confirm').check();page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")
                page.locator('#frame-confirm').check();page.locator('#frame-register').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 3')")
                page.locator('#analysis-family').select_option('COAXIAL_THROUGH_BORE_SLEEVE')
                page.locator('#analyze').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 4')")
                assert page.locator('#value-outer_radius').input_value().startswith('14.999')
                assert page.locator('#value-bore_radius').input_value().startswith('5.999')
                assert page.locator('#value-height').input_value()=='16'
                assert page.locator('#value-length').count()==0
                assert 'souosé pouzdro' in page.locator('#cad-confirm-label').inner_text()
                page.locator('#cad-confirm').check();page.locator('#build').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 5')",timeout=90_000)
                assert 'INSUFFICIENT_DATA' in page.locator('#validation').text_content()
                page.locator('#refresh-candidates').click()
                page.locator('#candidate-list').select_option(index=1)
                page.locator('#load-candidate').click()
                page.wait_for_function("document.querySelector('#edit-outer_radius')!==null")
                assert page.locator('#edit-length').count()==0
                page.locator('#edit-outer_radius').fill('15.5')
                page.locator('#unlock-edited').check();page.locator('#rebuild-confirm').check()
                page.locator('#rebuild').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 6')",timeout=90_000)
                assert page.locator('#edit-outer_radius').input_value()=='15.5'
                if os.environ.get('SCAN2CAD_SLEEVE_SCREENSHOT'):
                    page.screenshot(path=os.environ['SCAN2CAD_SLEEVE_SCREENSHOT'],full_page=True)
                browser.close()
    finally:
        proc.terminate()
        try:proc.wait(timeout=7)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=7)
