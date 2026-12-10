"""E2E Playwright test for General Arbitrary Scan-to-CAD in Web Studio UI."""
from __future__ import annotations
import base64, os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome, wait_for_browser_condition, create_project_in_browser, reveal_studio_control
import pytest
pytestmark = pytest.mark.browser

FANDISK = ROOT / "fixtures" / "real_scans" / "fandisk.ply"


def test_general_arbitrary_browser_gui_flow(tmp_path: Path) -> None:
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
            resumable_reconstruction = client.get('/api/v1/version', headers={'Authorization': f'Bearer {token}'}).json()['capabilities']['smart_reconstruction']

            with sync.sync_playwright() as play:
                browser = play.chromium.launch(executable_path=chrome, headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
                page = browser.new_page(accept_downloads=True)
                page.set_default_timeout(50_000)
                page.goto(f'{address}/studio/')
                page.locator('#studio-language').select_option('cs')

                create_project_in_browser(page)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")

                reveal_studio_control(page, '#file')
                page.locator('#file').set_input_files(str(FANDISK))
                page.locator('#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")

                reveal_studio_control(page, '#cal-confirm')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")

                # Select GENERAL_ARBITRARY family and run reconstruction
                reveal_studio_control(page, '#analysis-family')
                page.locator('#analysis-family').select_option('GENERAL_ARBITRARY')
                reveal_studio_control(page, '#analyze')
                page.locator('#analyze').click()
                wait_for_browser_condition(page, "document.querySelector('#downloads').children.length > 0", timeout=60000)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 3')")
                assert page.locator('#wizard-reconstruction-progress').get_attribute('max') == '7'
                progress = page.locator('#wizard-reconstruction-progress').evaluate('(element) => element.value')
                if resumable_reconstruction:
                    assert progress == 7, page.locator('#wizard-reconstruction-status').inner_text()
                else:
                    assert progress == 0
                    assert 'Model se vytváří na CPU. Výsledek se zobrazí po dokončení. Při tomto postupu se rozpracovaný výpočet mezi fázemi neukládá.' in page.locator('#wizard-reconstruction-status').inner_text()
                jobs = client.get('/api/v1/projects/' + page.locator('#project-list').input_value() + '/workflows', headers={'Authorization': 'Bearer ' + token}).json()
                assert any(job['type'] == 'SMART_GPU_RECONSTRUCTION' and job['status'] == 'COMPLETED' for job in jobs)

                downloads = page.locator('#downloads').text_content()
                assert 'model.step' in downloads, page.locator('#downloads').evaluate('(element) => element.innerHTML')
                assert 'model.stl' in downloads, page.locator('#downloads').evaluate('(element) => element.innerHTML')
                page.locator('#viewer-layer-options').evaluate('(element) => { element.open = true; }')
                assert not page.locator('#viewer-heatmap-mode option[value="deviation"]').is_disabled()
                reveal_studio_control(page, '#viewer-heatmap-mode')
                page.locator('#viewer-heatmap-mode').select_option('deviation')
                wait_for_browser_condition(page, "document.querySelector('#viewer-heatmap-legend').textContent.includes('CAD–sken [mm]')")
                assert 'orientační mapa' in page.locator('#viewer-heatmap-legend').inner_text()
                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
