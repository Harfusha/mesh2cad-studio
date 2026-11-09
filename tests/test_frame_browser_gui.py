"""Chromium GUI click-through with real Uvicorn server via test HTTP bridge.

Bridge is needed because this environment restricts Chromium->loopback. This
is not proof of native Windows or Tauri browser networking.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
from pathlib import Path
import httpx
import pytest
from conftest import ROOT,find_chrome
from test_frame_registration import rotated_ply


def test_frame_gui_click_and_registered_preview(tmp_path):
    pw=pytest.importorskip('playwright.sync_api')
    chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    token='frame-gui-'+('t'*40)
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':token,'PYTHONPATH':str(ROOT)}
    proc=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path/'workspace'),
                           '--port',str(port)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        address=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=address,trust_env=False,timeout=95) as client:
            for _ in range(80):
                try:
                    if client.get('/health').status_code==200:break
                except httpx.TransportError:pass
                time.sleep(.15)
            else:raise AssertionError('local server did not start')
            html=client.get('/studio/').text.replace('<script src="/studio/app.js"></script>','').replace('<script src="/studio/viewer.js"></script>','').replace('<script src="/studio/error-copy.js"></script>','')
            js=(ROOT/'web/app.js').read_text();viewer=(ROOT/'web/viewer.js').read_text();error_copy=(ROOT/'web/error-copy.js').read_text()
            def bridge(req):
                raw=base64.b64decode(req['data']) if req.get('data') else None
                r=client.request(req.get('method','GET'),req['url'],headers=req.get('headers') or {},content=raw)
                return {'status':r.status_code,'headers':{'content-type':r.headers.get('content-type','application/json')},
                        'data':base64.b64encode(r.content).decode()}
            shim='''window.fetch=async (url,opts={})=>{
             let str='';if(opts.body){let bytes=opts.body instanceof ArrayBuffer?new Uint8Array(opts.body):new TextEncoder().encode(typeof opts.body==='string'?opts.body:String(opts.body));
             for(let i=0;i<bytes.length;i+=10000)str+=String.fromCharCode(...bytes.subarray(i,i+10000));}
             let r=await window.pythonFetch({url,method:opts.method||'GET',headers:opts.headers||{},data:str?btoa(str):''});
             return new Response(Uint8Array.from(atob(r.data),c=>c.charCodeAt(0)),{status:r.status,headers:r.headers});};'''
            file=tmp_path/'rotated.ply';file.write_bytes(rotated_ply())
            with pw.sync_playwright() as play:
                browser=play.chromium.launch(executable_path=chrome,headless=True,
                    args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(accept_downloads=True)
                page.expose_function('pythonFetch',bridge)
                page.set_content(html)
                page.locator('#advanced-tools-section > summary').click()
                page.add_script_tag(content=error_copy)
                page.add_script_tag(content=viewer)
                page.add_script_tag(content=shim)
                page.add_script_tag(content=js)
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")
                page.locator('#file').set_input_files(str(file))
                page.locator('#upload').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 1')")
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")
                page.locator('#frame-rz').fill('-30')
                import numpy as np
                from scan2cad_recovery.frame_registration import rigid_matrix
                inverse=np.asarray(rigid_matrix([0,0,-30],[0,0,0]))[:3,:3]
                t=-(inverse@np.asarray([11,-7,3]))
                for axis,value in zip('xyz',t):page.locator('#frame-t'+axis).fill(str(value))
                page.locator('#frame-register').click()
                page.wait_for_function("document.querySelector('#log').textContent.includes('výslovné potvrzení orientace')")
                page.locator('#frame-confirm').check()
                page.locator('#frame-register').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 3')")
                assert 'USER_CONFIRMED' in page.locator('#frame-report').inner_text()
                page.locator('#scan-view-load').click()
                page.wait_for_function("document.querySelector('#scan-viewport-status').textContent.includes('PART_LOCAL')")
                page.locator('#analyze').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 4')")
                page.wait_for_function("document.querySelector('#proposal').textContent.includes('REVIEW_REQUIRED')")
                assert 'REVIEW_REQUIRED' in page.locator('#proposal').text_content()
                page.locator('#cad-confirm').check()
                page.locator('#build').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 5')",timeout=90_000)
                assert 'INSUFFICIENT_DATA' in page.locator('#validation').text_content()
                if os.environ.get('SCAN2CAD_FRAME_SCREENSHOT'):
                    page.screenshot(path=os.environ['SCAN2CAD_FRAME_SCREENSHOT'],full_page=True)
                browser.close()
    finally:
        proc.terminate()
        try:proc.wait(timeout=7)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=7)
