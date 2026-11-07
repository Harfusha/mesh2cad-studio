"""Real Chromium clicks via explicitly bridged HTTP to real Uvicorn server.

Browser networking is restricted in this environment; bridge ensures DOM and
API/server interactions, not direct Windows/Tauri browser certification.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
from pathlib import Path
import httpx,pytest
from conftest import ROOT,PLY,find_chrome


def test_design_around_gui_click_through(tmp_path):
    sync=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if not chrome:pytest.skip('CHROMIUM_NOT_AVAILABLE')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='design-browser-'+'d'*40
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server',
            '--data-dir',str(tmp_path/'workspace'),'--port',str(port)],cwd=ROOT,
            env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=100,trust_env=False) as c:
            for _ in range(130):
                try:
                    if c.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.1)
            else:raise AssertionError('SERVER_FAILED_TO_START')
            html=(ROOT/'web/index.html').read_text().replace('<script src="/studio/app.js"></script>','')
            js=(ROOT/'web/app.js').read_text()
            def bridge(req):
                payload=base64.b64decode(req['data']) if req.get('data') else None
                r=c.request(req.get('method','GET'),req['url'],headers=req.get('headers',{}),content=payload)
                headers={'content-type':r.headers.get('content-type','application/json')}
                if 'content-disposition' in r.headers:headers['content-disposition']=r.headers['content-disposition']
                return {'status':r.status_code,'headers':headers,'data':base64.b64encode(r.content).decode()}
            shim='''window.fetch=async (path,options={})=>{
              const input=options.body;let binary='';
              if(input){const bytes=input instanceof ArrayBuffer?new Uint8Array(input):
                  new TextEncoder().encode(typeof input==='string'?input:String(input));
                for(let i=0;i<bytes.length;i+=16000)binary+=String.fromCharCode(...bytes.subarray(i,i+16000));}
              const data=await window.pythonFetch({url:path,method:options.method||'GET',headers:options.headers||{},data:binary?btoa(binary):''});
              return new Response(Uint8Array.from(atob(data.data),c=>c.charCodeAt(0)),
                 {status:data.status,headers:data.headers});};'''
            with sync.sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=chrome,headless=True,
                        args=['--no-sandbox','--disable-dev-shm-usage'])
                context=browser.new_context(accept_downloads=True,viewport={'width':1280,'height':920})
                def page_new():
                    page=context.new_page();page.expose_function('pythonFetch',bridge)
                    page.set_content(html);page.add_script_tag(content=shim);page.add_script_tag(content=js)
                    page.set_default_timeout(30_000);return page
                page=page_new();page.locator('#token').fill(token)
                page.locator('#name').fill('DA-001 browser smoke');page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#file').set_input_files(str(PLY));page.locator('#upload').click()
                page.wait_for_function("document.querySelector('#asset').textContent.includes('SHA-256')")
                page.locator('#reference').fill('physical-synthetic-reference')
                page.locator('#cal-confirm').check();page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")
                page.locator('#da-frame-confirm').check();page.locator('#da-propose').click()
                page.wait_for_function("document.querySelector('#da-report').textContent.includes('UNKNOWN_DUE_TO_INCOMPLETE_SCAN')")
                assert len(page.locator('#da-mounts').input_value().splitlines())==4
                page.locator('#da-unknown-ack').check();page.locator('#da-build-confirm').check()
                page.locator('#da-build').click()
                page.wait_for_function("document.querySelector('#da-validation').textContent.includes('step_reimport')",timeout=100_000)
                assert page.locator('#da-downloads a').count()==6
                with page.expect_download() as downloaded:
                    page.locator('#da-downloads a').filter(has_text='guard.step').click()
                step=tmp_path/'design-via-browser.step';downloaded.value.save_as(step)
                import cadquery as cq
                shape=cq.importers.importStep(str(step)).val()
                assert shape.isValid() and len(shape.Solids())==1
                assert shape.Volume()==pytest.approx(8168.269035,abs=.002)
                page.close();page=page_new();page.locator('#token').fill(token)
                page.locator('#refresh-projects').click()
                page.wait_for_function("document.querySelector('#project-list').options.length===2")
                page.locator('#project-list').select_option(index=1)
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 4')")
                page.locator('#asset-list').select_option(index=1)
                page.locator('#da-load-proposal').click()
                page.wait_for_function("document.querySelector('#da-report').textContent.includes('REVIEW_REQUIRED')")
                page.locator('#da-load-exports').click()
                page.wait_for_function("document.querySelectorAll('#da-downloads a').length===6")
                if os.environ.get('SCAN2CAD_DA_SCREENSHOT'):
                    dest=Path(os.environ['SCAN2CAD_DA_SCREENSHOT']);dest.parent.mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(dest),full_page=True)
                browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=5)
