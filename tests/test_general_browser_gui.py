"""E2E Playwright test for General Arbitrary Scan-to-CAD in Web Studio UI."""
from __future__ import annotations
import base64, os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome

FANDISK = ROOT / "fixtures" / "real_scans" / "fandisk.ply"


def test_general_arbitrary_browser_gui_flow(tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    chrome = find_chrome()
    if not chrome:
        pytest.skip("CHROMIUM_NOT_INSTALLED")
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    token = 'general-gui-' + ('g' * 40)
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    proc = subprocess.Popen(
        [sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path / 'workspace'), '--port', str(port)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        address = f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=address, trust_env=False, timeout=95) as client:
            for _ in range(80):
                try:
                    if client.get('/health').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.15)
            else:
                raise AssertionError('local server did not start')

            html = (ROOT / 'web/index.html').read_text(encoding='utf-8').replace('<script src="/studio/app.js"></script>', '').replace('<script src="/studio/viewer.js"></script>', '')
            js = (ROOT / 'web/app.js').read_text(encoding='utf-8')
            viewer = (ROOT / 'web/viewer.js').read_text(encoding='utf-8')

            def bridge(req):
                raw = base64.b64decode(req['data']) if req.get('data') else None
                r = client.request(req.get('method', 'GET'), req['url'], headers=req.get('headers') or {}, content=raw)
                return {
                    'status': r.status_code,
                    'headers': {'content-type': r.headers.get('content-type', 'application/json')},
                    'data': base64.b64encode(r.content).decode()
                }

            shim = '''window.fetch=async (url,opts={})=>{
             let str='';if(opts.body){let bytes=opts.body instanceof ArrayBuffer?new Uint8Array(opts.body):new TextEncoder().encode(typeof opts.body==='string'?opts.body:String(opts.body));
             for(let i=0;i<bytes.length;i+=10000)str+=String.fromCharCode(...bytes.subarray(i,i+10000));}
             let r=await window.pythonFetch({url,method:opts.method||'GET',headers:opts.headers||{},data:str?btoa(str):''});
             return new Response(Uint8Array.from(atob(r.data),c=>c.charCodeAt(0)),{status:r.status,headers:r.headers});};'''

            with sync.sync_playwright() as play:
                browser = play.chromium.launch(executable_path=chrome, headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
                page = browser.new_page(accept_downloads=True)
                page.expose_function('pythonFetch', bridge)
                page.set_content(html)
                page.add_script_tag(content=viewer)
                page.add_script_tag(content=shim)
                page.add_script_tag(content=js)

                page.locator('#token').fill(token)
                page.locator('#create').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 0')")

                page.locator('#file').set_input_files(str(FANDISK))
                page.locator('#upload').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 1')")

                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 2')")

                # Select GENERAL_ARBITRARY family
                page.locator('#analysis-family').select_option('GENERAL_ARBITRARY')
                page.locator('#analyze').click()
                page.wait_for_function("document.querySelector('#proposal').textContent.includes('GENERAL_ARBITRARY')")
                page.wait_for_function("document.querySelector('#params').children.length >= 4")

                # Confirm and build
                page.locator('#cad-confirm').check()
                page.locator('#build').click()
                page.wait_for_function("document.querySelector('#downloads').children.length > 0", timeout=45000)
                page.wait_for_function("document.querySelector('#project').textContent.includes('revize 4')")

                downloads = page.locator('#downloads a').all_inner_texts()
                assert 'model.step' in downloads
                assert 'model.stl' in downloads
                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
