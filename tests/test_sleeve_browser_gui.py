"""Actual Chromium DOM clicks, bridged HTTP to a real loopback Uvicorn process.

This is NOT direct native Windows/Tauri connectivity or human confirmation.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
from pathlib import Path
import httpx,pytest
from conftest import ROOT, find_chrome, wait_for_browser_condition, create_project_in_browser, reveal_studio_control
import pytest
pytestmark = pytest.mark.browser


def test_sleeve_gui_project_registration_analysis_step_rebuild(tmp_path: Path) -> None:
    sync = pytest.importorskip('playwright.sync_api')
    browser_exe = find_chrome()
    if not browser_exe:
        pytest.skip('CHROMIUM_NOT_INSTALLED')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    token = 'sleeve-ui-' + ('X' * 45)
    proc = subprocess.Popen(
        [sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path / 'workspace'),
         '--port', str(port)],
        env={**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)},
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=100, trust_env=False) as client:
            for _ in range(90):
                try:
                    if client.get('/health').status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.12)
            else:
                raise AssertionError('Uvicorn did not start')

            with sync.sync_playwright() as p:
                browser = p.chromium.launch(
                    executable_path=browser_exe, headless=True,
                    args=['--no-sandbox', '--disable-dev-shm-usage'],
                )
                page = browser.new_page(accept_downloads=True, viewport={'width': 1250, 'height': 950})
                page.set_default_timeout(50_000)
                page.goto(f'http://127.0.0.1:{port}/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")
                file = ROOT / 'fixtures/synthetic_annular_sleeve.ply'
                reveal_studio_control(page, '#file')
                page.locator('#file').set_input_files(str(file))
                page.locator('#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")
                reveal_studio_control(page, '#cal-confirm')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                reveal_studio_control(page, '#frame-confirm')
                page.locator('#frame-confirm').check()
                page.locator('#frame-register').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 3')")
                reveal_studio_control(page, '#analysis-family')
                page.locator('#analysis-family').select_option('COAXIAL_THROUGH_BORE_SLEEVE')
                reveal_studio_control(page, '#analyze')
                page.locator('#analyze').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 4')")
                assert abs(float(page.locator('#value-outer_radius').input_value()) - 15.0) < 0.01
                assert abs(float(page.locator('#value-bore_radius').input_value()) - 6.0) < 0.01
                assert page.locator('#value-height').input_value() == '16'
                assert page.locator('#value-length').count() == 0
                reveal_studio_control(page, '#cad-confirm')
                assert 'souosé pouzdro' in page.locator('#cad-confirm-label').inner_text()
                page.locator('#cad-confirm').check()
                page.locator('#build').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 5')", timeout=90_000)
                assert 'INSUFFICIENT_DATA' in page.locator('#validation').text_content()
                reveal_studio_control(page, '#refresh-candidates')
                page.locator('#refresh-candidates').click()
                page.locator('#candidate-list').select_option(index=1)
                page.locator('#load-candidate').click()
                wait_for_browser_condition(page, "document.querySelector('#edit-outer_radius')!==null")
                assert page.locator('#edit-length').count() == 0
                reveal_studio_control(page, '#edit-outer_radius')
                page.locator('#edit-outer_radius').fill('15.5')
                page.locator('#unlock-edited').check()
                page.locator('#rebuild-confirm').check()
                page.locator('#rebuild').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 6')", timeout=90_000)
                assert page.locator('#edit-outer_radius').input_value() == '15.5'
                if os.environ.get('SCAN2CAD_SLEEVE_SCREENSHOT'):
                    page.screenshot(path=os.environ['SCAN2CAD_SLEEVE_SCREENSHOT'], full_page=True)
                browser.close()
    finally:
        proc.terminate()
        try:proc.wait(timeout=7)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=7)
