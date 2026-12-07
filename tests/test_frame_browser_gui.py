"""Chromium GUI click-through with real Uvicorn server via test HTTP bridge.

Bridge is needed because this environment restricts Chromium->loopback. This
is not proof of native Windows or Tauri browser networking.
"""
from __future__ import annotations
import base64,os,shutil,socket,subprocess,sys,time
from pathlib import Path
import httpx
import pytest
from conftest import ROOT, find_chrome, wait_for_browser_condition, create_project_in_browser, reveal_studio_control
from test_frame_registration import rotated_ply
pytestmark = pytest.mark.browser


def test_frame_gui_click_and_registered_preview(tmp_path):
    pw = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if not chrome:
        pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    token = 'frame-gui-' + ('t' * 40)
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': token, 'PYTHONPATH': str(ROOT)}
    proc = subprocess.Popen(
        [sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path / 'workspace'),
         '--port', str(port)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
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

            file = tmp_path / 'rotated.ply'
            file.write_bytes(rotated_ply())
            with pw.sync_playwright() as play:
                browser = play.chromium.launch(
                    executable_path=chrome, headless=True,
                    args=['--no-sandbox', '--disable-dev-shm-usage'],
                )
                page = browser.new_page(accept_downloads=True)
                page.set_default_timeout(50_000)
                page.goto(f'{address}/studio/')
                page.locator('#studio-language').select_option('cs')
                create_project_in_browser(page)
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")
                reveal_studio_control(page, '#file')
                page.locator('#file').set_input_files(str(file))
                page.locator('#upload').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 1')")
                reveal_studio_control(page, '#cal-confirm')
                page.locator('#cal-confirm').check()
                page.locator('#calibrate').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 2')")
                reveal_studio_control(page, '#frame-rz')
                page.locator('#frame-rz').fill('-30')
                import numpy as np
                from scan2cad_recovery.frame_registration import rigid_matrix
                inverse = np.asarray(rigid_matrix([0, 0, -30], [0, 0, 0]))[:3, :3]
                t = -(inverse @ np.asarray([11, -7, 3]))
                for axis, value in zip('xyz', t):
                    page.locator('#frame-t' + axis).fill(str(value))
                page.locator('#frame-register').click()
                wait_for_browser_condition(page, "document.querySelector('#log').textContent.includes('výslovné potvrzení orientace')")
                reveal_studio_control(page, '#frame-confirm')
                page.locator('#frame-confirm').check()
                page.locator('#frame-register').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 3')")
                assert 'USER_CONFIRMED' in page.locator('#frame-report').inner_text()
                assert 'PART_LOCAL' in page.locator('#frame-report').inner_text()
                reveal_studio_control(page, '#scan-view-load').click()
                wait_for_browser_condition(page, "document.querySelector('#scan-viewport-status').textContent.includes('3000 z 3986 bodů')")
                reveal_studio_control(page, '#analyze')
                page.locator('#analyze').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 4')")
                wait_for_browser_condition(page, "document.querySelector('#proposal').textContent.includes('PLATE_FOUR_HOLES')")
                wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Návrh tvaru je připraven ke kontrole')")
                assert 'PLATE_FOUR_HOLES' in page.locator('#proposal').text_content()
                reveal_studio_control(page, '#cad-confirm')
                page.locator('#cad-confirm').check()
                page.locator('#build').click()
                wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 5')", timeout=90_000)
                assert 'INSUFFICIENT_DATA' in page.locator('#validation').text_content()
                if os.environ.get('SCAN2CAD_FRAME_SCREENSHOT'):
                    page.screenshot(path=os.environ['SCAN2CAD_FRAME_SCREENSHOT'], full_page=True)
                browser.close()
    finally:
        proc.terminate()
        try:proc.wait(timeout=7)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=7)
