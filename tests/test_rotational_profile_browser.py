"""A user can protect a deliberate asymmetry and revisit the same proposal."""
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from conftest import ROOT, find_chrome, wait_for_browser_condition, select_saved_project_in_browser, reveal_studio_control
from scan2cad_recovery import mcp_server
from scan2cad_recovery.importers import write_binary_ply
from test_rotational_profile_mcp import asymmetry_points
from test_scan_cleaning_mcp import _project_with_scans
pytestmark = pytest.mark.browser


def test_browser_protects_deliberate_asymmetry(tmp_path, monkeypatch):
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if not chrome:
        pytest.skip('Chromium unavailable')
    _, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', None)
    path = tmp_path / 'asymmetry.ply'
    write_binary_ply(path, asymmetry_points())
    scan = mcp_server.project_add_scan(project, str(path), 3)
    proposal = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'ROTATIONAL_AXIS', scan['revision'],
        gizmo='line', axis_origin=[0, 0, 0], axis_direction=[0, 0, 1])
    assert proposal['status'] == 'NEEDS_CLARIFICATION'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': 'profile-ui-' + 'x' * 40, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path),
        '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
            page.locator('#studio-language').select_option('cs')
            select_saved_project_in_browser(page, project)
            wait_for_browser_condition(page, "document.querySelector('#wizard-cleaning-select').options.length > 1")
            page.locator('#wizard-cleaning-select').select_option(proposal['workflow_id'])
            page.locator('#wizard-open-cleaning').click()
            wait_for_browser_condition(page, "document.querySelector('#clean-review').textContent.includes('záměrně nesouměrný')")
            reveal_studio_control(page, '#clean-review')
            assert 'chráněnou oblast' in page.locator('#clean-review').inner_text()
            assert page.locator('#clean-accept').is_disabled()
            page.get_by_text('Chránit oblast dílu před úpravou', exact=True).click()
            for field, value in [('x', '2.83'), ('y', '-2.83'), ('z', '1.5'), ('radius', '3')]:
                page.locator('#clean-ex-' + field).fill(value)
            page.locator('#clean-add-exclusion').click()
            assert '1' in page.locator('#clean-exclusions').inner_text()
            assert page.locator('#scan-protected-regions polyline').count() == 3
            page.locator('#clean-ex-x').fill('9')
            page.locator('#clean-ex-y').fill('9')
            page.locator('#clean-ex-z').fill('9')
            page.locator('#clean-ex-radius').fill('1')
            page.locator('#clean-add-exclusion').click()
            assert page.locator('#scan-protected-regions polyline').count() == 6
            page.get_by_role('button', name='Odebrat chráněnou oblast 2').click()
            assert '1' in page.locator('#clean-exclusions').inner_text()
            assert page.locator('#scan-protected-regions polyline').count() == 3
            outline = page.locator('#scan-protected-regions polyline').first.get_attribute('points')
            page.locator('#scan-viewport').press('ArrowLeft')
            assert page.locator('#scan-protected-regions polyline').first.get_attribute('points') != outline
            page.locator('#clean-adjust').click()
            wait_for_browser_condition(page, "!document.querySelector('#clean-review').textContent.includes('Oblast se změnila')", timeout=15000)
            assert 'Osa navržena' in page.locator('#clean-review').inner_text()
            assert page.locator('#clean-accept').is_disabled()  # Point cloud has no reviewable mesh.
            page.locator('#clean-clear-exclusions').click()
            assert page.locator('#scan-protected-regions polyline').count() == 0
            page.evaluate("""() => {
              window.scan2cadViewer.setPreview({status:'PREVIEW_ONLY',display_points:[[0,1,0],[0,-1,0]],
                bounds:{min:[0,-1,0],max:[0,1,0],extents:[0,2,0]},units:'source_units',total_sampled_surface_points:2});
              window.scan2cadViewer.setAxisGizmo({origin:[0,1,0],direction:[0,0,1],gizmo:'line'});
            }""")
            canvas = page.locator('#scan-viewport')
            canvas_size = canvas.evaluate('(el) => ({width: el.clientWidth, height: el.clientHeight})')
            marker_y = float(page.locator('[data-axis-drag-handle]').get_attribute('cy'))
            expected_y = page.evaluate('''({width, height}) => {
              const projection = window.Scan2CADCameraProjection;
              const camera = projection.createCamera({center: [0, 0, 0], extent: 2, yaw: .65, pitch: .38});
              camera.zoom = projection.fitZoomForPointSets([[[0, 1, 0], [0, -1, 0]]], camera, width, height);
              return projection.projectPointToScreen([0, 1, 0], camera, width, height)[1];
            }''', canvas_size)
            assert marker_y == pytest.approx(expected_y, abs=0.1)
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
