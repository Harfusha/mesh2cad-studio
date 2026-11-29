"""Real Chromium clicks via explicitly bridged HTTP to real Uvicorn server.

Browser networking is restricted in this environment; bridge ensures DOM and
API/server interactions, not direct Windows/Tauri browser certification.
"""
from __future__ import annotations
import base64, os, shutil, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, PLY, find_chrome, wait_for_browser_condition, create_project_in_browser, reveal_studio_control, select_saved_project_in_browser
import pytest
pytestmark = pytest.mark.browser


def test_design_around_same_origin_gui_click_through(tmp_path):
    sync = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if not chrome:
        pytest.skip('CHROMIUM_NOT_AVAILABLE')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    token = 'design-browser-' + 'd' * 40
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([
        sys.executable, '-m', 'scan2cad_recovery.server',
        '--data-dir', str(tmp_path / 'workspace'), '--port', str(port)
    ], cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=100, trust_env=False) as c:
            for _ in range(130):
                try:
                    if c.get('/health').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError('SERVER_FAILED_TO_START')
            with sync.sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=chrome,
                    headless=True,
                    args=['--no-sandbox', '--disable-dev-shm-usage'],
                )
                context = browser.new_context(accept_downloads=True, viewport={'width': 1280, 'height': 920})

                def page_new():
                    page = context.new_page()
                    page.goto(f'http://127.0.0.1:{port}/studio/')
                    page.locator('#studio-language').select_option('cs')
                    page.set_default_timeout(30_000)
                    return page

                page = page_new()
                create_project_in_browser(page, 'DA-001 browser smoke')
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")
                reveal_studio_control(page, '#file')
                page.locator('#file').set_input_files(str(PLY))
                page.locator('#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#asset').textContent.includes('.ply')")
                assert 'SHA-256' not in page.locator('#asset').inner_text()
                reveal_studio_control(page, '#reference')
                page.locator('#reference').fill('physical-synthetic-reference')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                reveal_studio_control(page, '#da-frame-confirm')
                page.locator('#da-frame-confirm').check()
                page.locator('#da-propose').click()
                wait_for_browser_condition(page, "document.querySelector('#da-report').textContent.includes('Neúplný sken')")
                proposal_text = page.locator('#da-report').inner_text()
                assert 'neumožňuje ověřit' in proposal_text and 'montážní body' in proposal_text
                assert 'UNKNOWN_DUE_TO_INCOMPLETE_SCAN' not in proposal_text and 'sha256' not in proposal_text
                assert len(page.locator('#da-mounts').input_value().splitlines()) == 4
                page.locator('#da-unknown-ack').check()
                page.locator('#da-build-confirm').check()
                mounts = page.locator('#da-mounts').input_value()
                page.locator('#da-mounts').fill(mounts + '\n')
                assert not page.locator('#da-build-confirm').is_checked()
                page.locator('#da-build-confirm').check()
                page.locator('#da-build').click()
                wait_for_browser_condition(page, "document.querySelector('#da-validation').textContent.includes('STEP')", timeout=100.0)
                validation_text = page.locator('#da-validation').inner_text()
                assert 'nelze ověřit' in validation_text and 'step_reimport' not in validation_text
                assert page.locator('#da-downloads a').count() == 6
                with page.expect_download() as downloaded:
                    page.locator('#da-downloads a').filter(has_text='guard.step').click()
                step = tmp_path / 'design-via-browser.step'
                downloaded.value.save_as(step)
                import cadquery as cq
                shape = cq.importers.importStep(str(step)).val()
                assert shape.isValid() and len(shape.Solids()) == 1
                assert shape.Volume() == pytest.approx(8168.269035, abs=0.002)
                page.locator('#da-wall').fill('5')
                assert page.locator('#da-build').is_disabled()
                assert page.locator('#da-downloads a').count() == 0
                assert 'znovu' in page.locator('#da-report').inner_text()
                page.locator('#da-forbidden').fill('[{"name":"překážka","min_xyz_mm":[-100,-100,-100],"max_xyz_mm":[100,100,100]}]')
                reveal_studio_control(page, '#da-frame-confirm')
                page.locator('#da-frame-confirm').check()
                page.locator('#da-propose').click()
                wait_for_browser_condition(page, "document.querySelector('#da-report').textContent.includes('kolizi')")
                assert page.locator('#da-build').is_disabled()
                assert 'neumožňuje ověřit' in page.locator('#da-report').inner_text()
                page.close()
                page = page_new()
                page.locator('#projects-overview-refresh').click()
                wait_for_browser_condition(page, "document.querySelector('#project-list').options.length===2")
                project_id = page.locator('#project-list option').nth(1).get_attribute('value')
                select_saved_project_in_browser(page, project_id)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 5')")
                reveal_studio_control(page, '#asset-list')
                page.locator('#asset-list').select_option(index=1)
                wait_for_browser_condition(page, "document.querySelector('#log').textContent.includes('Sken a podklady načteny.')")
                reveal_studio_control(page, '#da-load-proposal')
                page.locator('#da-load-proposal').click()
                wait_for_browser_condition(page, "document.querySelector('#da-report').textContent.includes('Neúplný sken')")
                assert page.locator('#da-wall').input_value() == '5'
                assert page.locator('#da-build').is_disabled()
                page.locator('#da-load-exports').click()
                wait_for_browser_condition(page, "document.querySelectorAll('#da-downloads a').length===6")
                pending = []
                page.route('**/design-around/propose', lambda route: pending.append(route))
                page.locator('#da-wall').fill('6')
                reveal_studio_control(page, '#da-frame-confirm')
                page.locator('#da-frame-confirm').check()
                page.locator('#da-propose').click()
                for _ in range(50):
                    if pending:
                        break
                    page.wait_for_timeout(50)
                assert pending, 'proposal request was not intercepted'
                page.locator('#da-wall').fill('7')
                pending[0].continue_()
                wait_for_browser_condition(page, "document.querySelector('#log').textContent.includes('během výpočtu')")
                assert page.locator('#da-build').is_disabled()
                assert page.locator('#da-downloads a').count() == 0
                if os.environ.get('SCAN2CAD_DA_SCREENSHOT'):
                    dest = Path(os.environ['SCAN2CAD_DA_SCREENSHOT'])
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(dest), full_page=True)
                browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
