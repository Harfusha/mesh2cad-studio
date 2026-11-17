import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from conftest import ROOT, find_chrome
from test_manual_fixture_flow import setup_project
from test_browser_gui import wait_for_browser_condition
pytestmark = pytest.mark.browser


def test_manual_cut_preview_change_and_candidate_in_browser(tmp_path, monkeypatch):
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if not chrome:
        pytest.skip('Chromium unavailable')
    store, project, asset, _ = setup_project(tmp_path, monkeypatch)
    from scan2cad_recovery.store import ident, utc
    other = ident('project')
    with store.transaction() as c:
        c.execute('INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)', (other, 'jiný test', 0, utc()))
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': 'manual-ui-' + 'x'*40, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path), '--port', str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(base + '/health', timeout=1, trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(.1)
        else:
            pytest.fail('server did not start')
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True)
            page = browser.new_page(); page.goto(base + '/studio/')
            page.locator('#advanced-tools-section > summary').click()
            page.locator('#refresh-projects').click(); page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#asset-list').select_option(asset)
            page.locator('#scan-cleaning-panel > summary').click()
            page.locator('#cleaning-kind').select_option('manual')
            for key, value in {'px':'0', 'py':'0', 'pz':'2', 'nx':'0', 'ny':'0', 'nz':'1'}.items():
                page.locator('#clean-cut-'+key).fill(value)
            page.locator('#clean-propose').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('může obsahovat')")
            assert page.locator('#clean-comparison').is_visible()
            assert page.evaluate('window.scan2cadViewer.proposalCount') > 0
            assert page.evaluate('window.scan2cadViewer.uncertaintyCount') > 0
            assert page.locator('#clean-accept').is_disabled()
            page.reload()
            page.locator('#wizard-saved-projects > summary').click()
            wait_for_browser_condition(page, "document.querySelector('#wizard-project-select').options.length > 1")
            page.locator('#wizard-project-select').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#wizard-cleaning-select').options.length > 1")
            page.locator('#wizard-cleaning-select').select_option(index=1)
            page.locator('#wizard-open-cleaning').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('může obsahovat')")
            assert page.locator('#clean-comparison').is_visible()
            assert page.locator('#clean-accept').is_disabled()
            handle = page.locator('#scan-axis-overlay [data-axis-drag-handle]')
            handle.scroll_into_view_if_needed()
            box = handle.bounding_box(); assert box is not None
            before = [page.locator('#clean-cut-'+key).input_value() for key in ('px', 'py', 'pz')]
            page.mouse.move(box['x'] + box['width']/2, box['y'] + box['height']/2)
            page.mouse.down(); page.mouse.move(box['x'] + box['width']/2 + 25, box['y'] + box['height']/2 + 10, steps=5); page.mouse.up()
            after = [page.locator('#clean-cut-'+key).input_value() for key in ('px', 'py', 'pz')]
            assert before != after
            assert [float(after[0]), float(after[1])] == pytest.approx([float(before[0]), float(before[1])])
            assert float(after[2]) != pytest.approx(float(before[2]))
            assert not page.locator('#clean-comparison').is_visible()
            page.locator('#clean-cut-pz').fill('2.1')
            assert not page.locator('#clean-comparison').is_visible()
            assert page.evaluate('window.scan2cadViewer.proposalCount') == 0
            assert page.evaluate('window.scan2cadViewer.uncertaintyCount') == 0
            page.locator('#clean-adjust').click()
            page.locator('#clean-comparison').wait_for(state='visible',timeout=30000)
            page.reload()
            page.locator('#advanced-tools-section > summary').click()
            page.locator('#refresh-projects').click(); page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#scan-cleaning-panel > summary').click()
            page.get_by_text('Pokračovat v rozpracovaném návrhu', exact=True).click()
            page.locator('#clean-history-refresh').click(timeout=1000)
            wait_for_browser_condition(page, "document.querySelector('#clean-history').options.length > 1")
            assert 'workflow-' not in page.locator('#clean-history').inner_text()
            page.locator('#project-list').select_option(other)
            wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('jiný test')")
            assert page.locator('#clean-history option').count() == 1
            page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#clean-history-refresh').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-history').options.length > 1")
            page.locator('#clean-history').select_option(index=1)
            page.locator('#clean-history-load').click()
            page.locator('#clean-comparison').wait_for(state='visible', timeout=10000)
            assert page.locator('#cleaning-kind').input_value() == 'manual'
            assert page.locator('#asset-list').input_value() == asset
            assert page.locator('#clean-cut-pz').input_value() in ('2.1', '2.100')
            assert page.locator('#clean-comparison').is_visible()
            assert page.locator('#clean-accept').is_disabled()
            page.locator('#clean-show-after').click()
            assert page.evaluate('window.scan2cadViewer.uncertaintyCount') == 0
            assert 'Možný výsledek' in page.locator('#scan-viewport-status').inner_text()
            page.locator('#clean-show-before').click()
            assert page.evaluate('window.scan2cadViewer.uncertaintyCount') > 0
            page.locator('#clean-confirm-faces').check(); page.locator('#clean-confirm').check()
            page.locator('#clean-accept').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-download').textContent.includes('STEP')", timeout=30000)
            assert page.locator('#clean-download').get_by_text('STEP', exact=False).count() > 0
            page.get_by_role('button', name='Pokračovat v úpravě tohoto modelu').click()
            wait_for_browser_condition(page, "document.querySelector('#wizard-stat-details').textContent.includes('nejde o nový sken')", timeout=30000)
            assert page.locator('#asset-list').input_value() != asset
            derived_id = page.locator('#asset-list').input_value()
            assert page.locator('#cleaning-kind').input_value() == 'manual'
            assert page.locator('#wizard-run-btn').is_disabled()
            assert page.locator('#analyze').is_disabled()
            assert page.locator('#da-propose').is_disabled()
            assert page.locator('#scan-cleaning-panel').evaluate('(panel) => panel.open')
            wait_for_browser_condition(page, 'window.scan2cadViewer.displayedCount > 0', timeout=10000)
            assert 'hranici' in page.locator('#clean-review').inner_text()
            assert page.locator('#asset-list option').count() == 3
            page.reload(); page.locator('#advanced-tools-section > summary').click()
            page.locator('#refresh-projects').click(); page.locator('#project-list').select_option(project)
            wait_for_browser_condition(page, "document.querySelector('#asset-list').options.length > 1")
            page.locator('#scan-cleaning-panel > summary').click()
            page.get_by_text('Pokračovat v rozpracovaném návrhu', exact=True).click()
            page.locator('#clean-history-refresh').click()
            wait_for_browser_condition(page, "document.querySelector('#log').textContent.includes('nejsou rozpracované')")
            assert page.locator('#clean-history option').count() == 1
            page.locator('#refresh-candidates').click()
            wait_for_browser_condition(page, "document.querySelector('#candidate-list').options.length > 2")
            page.locator('#candidate-list').select_option(index=2)
            assert page.get_by_role('button', name='Pokračovat v úpravě vybraného modelu').count() == 1
            page.get_by_role('button', name='Pokračovat v úpravě vybraného modelu').click()
            wait_for_browser_condition(page, "document.querySelector('#wizard-stat-details').textContent.includes('nejde o nový sken')", timeout=30000)
            assert page.locator('#asset-list').input_value() == derived_id
            assert page.locator('#asset-list option').count() == 3
            page.locator('#asset-list').select_option(asset)
            page.locator('#cleaning-kind').select_option('manual')
            for key, value in {'px': '0', 'py': '0', 'pz': '2.1', 'nx': '0', 'ny': '0', 'nz': '1'}.items():
                page.locator('#clean-cut-' + key).fill(value)
            page.locator('#clean-propose').click()
            page.locator('#clean-comparison').wait_for(state='visible', timeout=30000)
            assert page.locator('#asset-list').input_value() == asset
            assert page.locator('#clean-accept').is_disabled()
            assert page.locator('#asset-list option').count() == 3
            browser.close()
    finally:
        server.terminate(); server.wait(timeout=10)
