"""E2E Playwright test for General Arbitrary Scan-to-CAD in Web Studio UI."""
from __future__ import annotations
import base64, os, socket, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from conftest import ROOT, find_chrome, wait_for_browser_condition
import pytest
pytestmark = pytest.mark.browser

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

            with sync.sync_playwright() as play:
                browser = play.chromium.launch(executable_path=chrome, headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
                page = browser.new_page(accept_downloads=True)
                page.set_default_timeout(50_000)
                page.goto(f'{address}/studio/')
                page.locator('#studio-mode-toggle').click()

                page.locator('#create').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")

                page.locator('#file').set_input_files(str(FANDISK))
                page.locator('#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")

                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")

                # Select GENERAL_ARBITRARY family and run reconstruction
                page.locator('#analysis-family').select_option('GENERAL_ARBITRARY')
                page.locator('#analyze').click()
                wait_for_browser_condition(page, "document.querySelector('#downloads').children.length > 0", timeout=60000)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 3')")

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
