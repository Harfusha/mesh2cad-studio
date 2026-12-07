"""Browser checks for the fixture review's actual controls."""
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from conftest import ROOT, PLY, find_chrome, create_project_in_browser, reveal_studio_control
from test_browser_gui import wait_for_browser_condition
pytestmark = pytest.mark.browser


def test_fixture_review_only_offers_controls_that_affect_the_mesh(tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if chrome is None:
        pytest.skip('Chromium unavailable')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = {**os.environ, 'SCAN2CAD_SESSION_TOKEN': 'fixture-ui-' + 'x' * 40, 'PYTHONPATH': str(ROOT)}
    server = subprocess.Popen([sys.executable, '-m', 'scan2cad_recovery.server', '--data-dir', str(tmp_path), '--port', str(port)], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(url + '/health', timeout=1, trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(.1)
        else:
            pytest.fail('server did not start')
        with playwright.sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chrome, headless=True)
            page = browser.new_page()
            page.goto(url + '/studio/')
            page.locator('#studio-language').select_option('cs')
            page.evaluate("""async () => { window.__scan2cadTestModule = await import('/studio/dist/app.js') }""")
            create_project_in_browser(page, 'fixture review')
            wait_for_browser_condition(page, "document.querySelector('#project').textContent.includes('revize 0')")
            page.locator('#wizard-file-input').set_input_files(str(PLY))
            wait_for_browser_condition(page, "name => document.querySelector('#asset').textContent.includes(name)", arg=PLY.name)
            reveal_studio_control(page, '#scan-cleaning-panel > summary')
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
                kind:'FIXTURE_REMOVAL', status:'REVIEW_REQUIRED', workflow_id:'test', revision:window.__scan2cadTestModule.state.project.revision,
                coordinate_space:'MM', confidence:.9, removed_count:2,
                removed_preview:[{index:0,point:[1,2,3]},{index:1,point:[4,5,6]}],
                mesh_review:{status:'REVIEW_ONLY',mask_sha256:'a'.repeat(64),after_preview:{display_points:[[0,0,0]],new_boundary_preview:[]}},
                unknown_regions:[]
            })""")
            assert page.locator('#clean-comparison').is_visible()
            assert page.locator('#clean-mask-controls input').count() == 0
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_disabled()
            page.locator('#clean-confirm-faces').check()
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_enabled()
            page.locator('#clean-confirm-faces').uncheck()
            assert page.locator('#clean-accept').is_disabled()
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
                kind:'FIXTURE_REMOVAL', status:'REVIEW_REQUIRED', workflow_id:'test', revision:window.__scan2cadTestModule.state.project.revision,
                coordinate_space:'MM', confidence:.9, removed_count:2,
                removed_preview:[{index:0,point:[1,2,3]}], unknown_regions:[]
            })""")
            assert not page.locator('#clean-comparison').is_visible()
            assert 'nelze vytvořit CAD model' in page.locator('#clean-review').inner_text()
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_disabled()
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
                kind:'ROTATIONAL_AXIS', status:'NEEDS_REVIEW', reason:'CALIBRATION_CHANGED',
                question:'Měřítko se změnilo. Vytvořte nový návrh.', workflow_id:'test', revision:window.__scan2cadTestModule.state.project.revision
            })""")
            assert 'Vytvořte nový návrh' in page.locator('#clean-review').inner_text()
            assert not page.locator('#clean-adjust').is_visible()
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
                kind:'MIRROR_PLANE', status:'REVIEW_REQUIRED', workflow_id:'test', revision:window.__scan2cadTestModule.state.project.revision,
                asset_id:window.__scan2cadTestModule.state.asset.asset_id, coordinate_space:'SOURCE_UNITS', plane:{point:[0,0,0],normal:[1,0,0]},
                added_count:1, added_preview:[[1,0,0]], unknown_regions:[],
                mesh_review:{status:'PREVIEW_ONLY',added_face_count:2,added_preview:[[1,0,0]],symmetry_evidence:'NOT_EVALUATED'}
            })""")
            assert page.locator('#clean-adjust').is_visible()
            assert '2 ploch' in page.locator('#clean-review').inner_text()
            assert 'zatím nelze vytvořit CAD' in page.locator('#clean-review').inner_text()
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_disabled()
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
                kind:'MIRROR_PLANE', status:'REVIEW_REQUIRED', workflow_id:'test', revision:window.__scan2cadTestModule.state.project.revision,
                asset_id:window.__scan2cadTestModule.state.asset.asset_id, coordinate_space:'SOURCE_UNITS', plane:{point:[0,0,0],normal:[1,0,0]},
                added_count:1, added_preview:[[1,0,0]], unknown_regions:[], mesh_review:{status:'REVIEW_REQUIRED',
                  added_face_count:2, added_preview:[[-1,0,0]],support_ratio:.9,mask_sha256:'b'.repeat(64),
                  original_face_count:50000, original_support_ratio:.8,
                  original_overlap_face_count:3,
                  simplification_deviation:{kind:'SAMPLED_ESTIMATE',max_source_units:.05,certified:false},
                  after_preview:{display_points:[[0,0,0]],new_boundary_preview:[],added_preview:[[-1,0,0]]}}
            })""")
            assert page.locator('#clean-comparison').is_visible()
            assert '2 ploch' in page.locator('#clean-review').inner_text()
            assert '1 bodů' not in page.locator('#clean-review').inner_text()
            assert 'neurčeno' not in page.locator('#clean-review').inner_text()
            assert '0,05' in page.locator('#clean-review').inner_text()
            assert 'odhad' in page.locator('#clean-review').inner_text().lower()
            assert '3 ploch' in page.locator('#clean-review').inner_text()
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_disabled()
            page.locator('#clean-confirm-faces').check()
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_enabled()
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            with page.expect_response(lambda response: response.request.method == 'POST' and '/calibrate' in response.url) as calibration:
                page.locator('#wizard-prepare-btn').click()
            assert calibration.value.ok, calibration.value.text()
            page.wait_for_function("() => window.__scan2cadTestModule.state.asset?.calibrated === true")
            assert not page.locator('#clean-adjust').is_visible()
            assert 'nový návrh' in page.locator('#clean-review').inner_text()
            reveal_studio_control(page, '#scan-cleaning-panel > summary')
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
              kind:'MANUAL_FIXTURE_CUT', status:'REVIEW_REQUIRED', reason:'UNIQUE_TERMINAL_PROFILE_CHANGE',
              message:'Zjednodušení překročilo bezpečný limit, proto zůstaly zachovány všechny zbývající naskenované plochy.',
              question:'Jsou oranžové plochy pouze spodní přípravek, bez části svislého dílu?',
              next_step:'Původní sken zůstává zachovaný; kandidát vznikne až po potvrzení.',
              workflow_id:'over-budget-preview', revision:window.__scan2cadTestModule.state.project.revision,
              removed_preview:[[1,2,3]], uncertain_preview:[[4,5,6]], unknown_regions:[],
              mesh_review:{status:'NEEDS_CLARIFICATION', removed_face_count:25, uncertain_face_count:8,
                removed_preview:[[1,2,3]], uncertain_preview:[[4,5,6]], mask_sha256:'c'.repeat(64),
                remaining_geometry_preserved:true, simplification_face_budget:{strategy:'SOURCE_PRESERVED'},
                after_preview:{display_points:[[0,0,0]],new_boundary_preview:[],
                  deviation:null}}
            })""")
            assert page.locator('#clean-comparison').is_visible()
            review = page.locator('#clean-review').inner_text()
            assert 'všechny zbývající naskenované plochy' in review
            assert 'přípravku' in review and 'svislého dílu' in review
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_disabled()
            page.locator('#clean-confirm-faces').check()
            page.locator('#clean-confirm').check()
            assert page.locator('#clean-accept').is_enabled()
            assert page.locator('#clean-confirm-wrap').is_visible()
            assert page.locator('#clean-accept').is_enabled()
            reveal_studio_control(page, '#cleaning-kind')
            page.locator('#cleaning-kind').select_option('symmetry')
            reveal_studio_control(page, '#clean-symmetry-mode')
            page.locator('#clean-symmetry-mode').select_option('MIRROR_CROSS')
            page.evaluate("""() => window.__scan2cadTestModule.renderCleaningReview({
              kind:'MIRROR_CROSS', status:'REVIEW_REQUIRED', workflow_id:'cross-ui',
              revision:window.__scan2cadTestModule.state.project.revision, coordinate_space:'MM', confidence:.8,
              cross:{origin:[1,2,3],axis:[0,0,1],normals:[[1,0,0],[0,1,0]]},
              quadrant_counts:[4,3,2,1], quadrant_similarity:[.9,.8,.7,.6],
              consensus:{group_count:2,unknown_source_count:3,partial_group_count:1,partial_preview_points:[[4,5,6]]},
              mesh_review:{status:'REVIEW_REQUIRED',added_face_count:4,added_preview:[[7,8,9]],mask_sha256:'d'.repeat(64),
                after_preview:{display_points:[[0,0,0]],new_boundary_preview:[]}}
            })""")
            reveal_studio_control(page, '#scan-cleaning-panel > summary')
            assert page.locator('#clean-sector-review .wizard-card').count() == 4
            assert page.locator('#clean-consensus-review').is_visible()
            assert '2' in page.locator('#clean-consensus-review').inner_text()
            assert page.locator('#clean-axis-cross-view').is_visible()
            assert page.locator('#clean-axis-line-view').is_hidden()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
