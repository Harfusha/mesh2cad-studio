"""Reference photographs remain usable while inspecting a model."""
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
import trimesh
from PIL import Image

from conftest import ROOT, find_chrome, wait_for_browser_condition
pytestmark = pytest.mark.browser


def test_reference_comparison_in_browser(tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if not chrome:
        pytest.skip('Chromium unavailable')
    mesh = tmp_path / 'part.stl'
    trimesh.creation.box().export(mesh)
    photos = [tmp_path / 'front.jpg', tmp_path / 'rear.jpg']
    for index, path in enumerate(photos):
        Image.new('RGB', (80, 120), (40 + index * 100, 20, 30)).save(path)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': 'photo-ui-' + 'x' * 40, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir',
                               str(tmp_path / 'store'), '--port', str(port)], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(base + '/health', timeout=1, trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        else:
            pytest.fail('server did not start')
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True)
            page = browser.new_page()
            page.goto(base + '/studio/')
            assert page.locator('#reference-compare').is_hidden()
            page.locator('#wizard-file-input').set_input_files(str(mesh))
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
            page.locator('#wizard-reference-photo-input').set_input_files([str(p) for p in photos])
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            buttons = page.locator('#reference-compare-choices button')
            assert buttons.count() == 2
            buttons.nth(1).click()
            selected = page.locator('#reference-compare-image')
            assert selected.get_attribute('alt') == 'Referenční fotka: rear.jpg'
            wait_for_browser_condition(page, "document.querySelector('#reference-compare-image').naturalWidth === 80")
            canvas = page.locator('#photo-annotation-canvas')
            wait_for_browser_condition(page, "document.querySelector('#photo-annotation-canvas').width > 0")
            bounds = canvas.bounding_box()
            for x, y in ((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)):
                canvas.click(position={'x': bounds['width'] * x, 'y': bounds['height'] * y})
            page.locator('#photo-annotation-type').select_option('target_part')
            page.locator('#photo-annotation-note').fill('Svislý díl')
            page.locator('#photo-annotation-save').click()
            wait_for_browser_condition(page, "document.querySelector('#photo-annotation-status').textContent.includes('geometrie se nezměnila')")
            assert 'Díl k zachování: Svislý díl' in page.locator('#photo-annotation-list').text_content()
            assert page.locator('#scan-viewport').is_visible()
            page.reload()
            page.locator('#wizard-saved-projects > summary').click()
            page.locator('#wizard-project-select').select_option(index=1)
            wait_for_browser_condition(page, "document.querySelector('#wizard-scan-select').options.length > 1")
            page.locator('#wizard-scan-select').select_option(index=1)
            page.locator('#wizard-open-scan').click()
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            assert page.locator('#reference-compare-choices button').count() == 2
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
