"""Reference photographs remain usable while inspecting a model."""
import os
import socket
import subprocess
import sys
import time

import httpx
import numpy as np
import pytest
import trimesh
from PIL import Image, ImageDraw

from conftest import ROOT, find_chrome, wait_for_browser_condition, reveal_studio_control, wait_for_photo_annotation_image
pytestmark = pytest.mark.browser


def _synthetic_pose_ties():
    width, height = 1280, 960
    points = np.asarray([
        [-80, -60, -20], [-25, -55, 15], [35, -45, -10], [75, -30, 25],
        [-65, 10, 35], [-15, 20, -25], [45, 15, 10], [85, 35, -15],
        [-50, 65, -5], [5, 70, 30], [55, 60, -30], [95, 75, 20],
    ], dtype=np.float64)
    camera_points = points + [0.0, 0.0, 1200.0]
    image_points = np.column_stack((
        (1200.0 * camera_points[:, 0] / camera_points[:, 2] + 640.0) / width,
        (1200.0 * camera_points[:, 1] / camera_points[:, 2] + 480.0) / height,
    ))
    return [
        {"image_point": image_point.tolist(), "scan_point_mm": point.tolist()}
        for point, image_point in zip(points, image_points)
    ]


def test_reference_comparison_in_browser(tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    chrome = find_chrome()
    if not chrome:
        pytest.skip('Chromium unavailable')
    mesh = tmp_path / 'part.stl'
    trimesh.creation.box(extents=(2.0, 2.0, 2.0)).export(mesh)
    photos = [tmp_path / 'front.jpg', tmp_path / 'rear.jpg']
    pose_ties = _synthetic_pose_ties()
    for index, path in enumerate(photos):
        size = (80, 120) if index == 0 else (1280, 960)
        image = Image.new('RGB', size, (40 + index * 100, 20, 30))
        if index == 1:
            draw = ImageDraw.Draw(image)
            for tie in pose_ties:
                x = tie['image_point'][0] * size[0]
                y = tie['image_point'][1] * size[1]
                draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill='white', outline='black')
        image.save(path)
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
            page.locator('#studio-language').select_option('cs')
            assert page.locator('#reference-compare').is_hidden()
            page.locator('#projects-overview-name').fill('Referenční test')
            page.locator('#projects-overview-create button').click()
            page.locator('#editor-panel').wait_for(state='visible')
            page.locator('#wizard-file-input').set_input_files(str(mesh))
            wait_for_browser_condition(page, "document.querySelector('#wizard-step-2').style.display!=='none'")
            page.locator('#wizard-reference-photo-input').set_input_files([str(p) for p in photos])
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            buttons = page.locator('#reference-compare-choices button')
            assert buttons.count() == 2
            buttons.nth(1).click()
            selected = page.locator('#reference-compare-image')
            assert selected.get_attribute('alt') == 'Referenční fotografie: rear.jpg'
            wait_for_browser_condition(page, "document.querySelector('#reference-compare-image').naturalWidth === 1280")
            canvas = page.locator('#photo-annotation-canvas')
            wait_for_photo_annotation_image(page)
            bounds = canvas.bounding_box()
            for x, y in ((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)):
                canvas.evaluate("(el, point) => el.dispatchEvent(new MouseEvent('click', {bubbles:true, clientX:el.getBoundingClientRect().left + el.clientWidth*point.x, clientY:el.getBoundingClientRect().top + el.clientHeight*point.y}))", {'x': x, 'y': y})
            page.locator('#photo-annotation-type').select_option('target_part')
            page.locator('#photo-annotation-note').fill('Svislý díl')
            page.locator('#photo-annotation-save').click()
            wait_for_browser_condition(page, "document.querySelector('#photo-annotation-status').textContent.includes('Geometrie se nemění.')")
            assert 'Díl k zachování: Svislý díl' in page.locator('#photo-annotation-list').text_content()
            assert page.locator('#scan-viewport').is_visible()
            from scan2cad_recovery.photo_annotations import create_photo_annotation
            from scan2cad_recovery.store import Store

            store = Store(tmp_path / 'store')
            with store.connect() as connection:
                project = connection.execute('SELECT id,revision FROM projects').fetchone()
                asset = connection.execute('SELECT id FROM assets WHERE project_id=?', (project['id'],)).fetchone()
                photo = connection.execute(
                    "SELECT id FROM reference_photos WHERE project_id=? AND original_name='rear.jpg'",
                    (project['id'],),
                ).fetchone()
            project_id, asset_id, photo_id = project['id'], asset['id'], photo['id']
            with store.transaction() as connection:
                connection.execute(
                    'INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)',
                    (asset_id, project_id, 100.0, 'synthetic-browser-fixture-mm', '2026-11-18T00:00:00Z',
                     '{"method":"USER_DIRECT_SCALE","source_coordinate_unit":"mm","status":"USER_CONFIRMED","scale_mm_per_source_unit":100.0}'),
                )
                revision = store.bump(connection, project_id, int(project['revision']))
                store.event(connection, project_id, 'SYNTHETIC_BROWSER_CALIBRATION', {'asset_id': asset_id})
            create_photo_annotation(
                store, project_id, photo_id, revision, 'target_part',
                [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]],
                note='Synthetic browser pose fixture', scan_correspondences=pose_ties, asset_id=asset_id,
            )
            page.reload()
            page.locator('#projects-overview-list button').first.click()
            page.locator('#editor-panel').wait_for(state='visible')
            page.locator('#step-node-1').click()
            reveal_studio_control(page, '#wizard-scan-select')
            page.locator('#wizard-saved-scans').wait_for(state='visible')
            page.locator('#wizard-scan-select').select_option(index=1)
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            assert page.locator('#reference-compare-choices button').count() == 2
            page.locator('#reference-compare-choices button').nth(1).click()
            wait_for_photo_annotation_image(page)
            page.locator('#photo-camera-pose-estimate:enabled').wait_for(state='visible')
            assert page.locator('#photo-camera-pose-estimate').is_enabled()
            page.locator('#photo-camera-pose-estimate').click()
            wait_for_browser_condition(
                page, "document.querySelector('#photo-camera-pose-result').textContent.includes('Poloha kamery je připravena ke kontrole.')"
            )
            page.locator('#photo-camera-pose-confirm').click()
            wait_for_browser_condition(
                page, "document.querySelector('#photo-annotation-status').textContent.includes('Poloha kamery je potvrzena')"
            )
            page.locator('#photo-region-project').click()
            wait_for_browser_condition(
                page, "document.querySelector('#photo-region-projection-result').textContent.includes('Promítnuté oblasti jsou připravené ke kontrole.')"
            )
            assert 'geometrie' in page.locator('#photo-annotation-status').text_content().lower()

            page.reload()
            page.locator('#projects-overview-list button').first.click()
            page.locator('#editor-panel').wait_for(state='visible')
            page.locator('#step-node-1').click()
            reveal_studio_control(page, '#wizard-scan-select')
            page.locator('#wizard-saved-scans').wait_for(state='visible')
            page.locator('#wizard-scan-select').select_option(index=1)
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            page.locator('#reference-compare-choices button').nth(1).click()
            wait_for_browser_condition(
                page, "document.querySelector('#photo-annotation-status').textContent.includes('byla obnovena pro aktuální revizi')"
            )
            assert page.locator('#photo-region-project').is_visible()

            headers = {'Authorization': 'Bearer ' + 'photo-ui-' + 'x' * 40}
            current_project = httpx.get(
                f'{base}/api/v1/projects/{project_id}', headers=headers, trust_env=False,
            ).json()
            unrelated_annotation = httpx.post(
                f'{base}/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations',
                headers=headers,
                json={
                    'expected_revision': current_project['revision'], 'region_type': 'unknown',
                    'polygon': [[0.3, 0.3], [0.4, 0.3], [0.35, 0.4]],
                }, trust_env=False,
            )
            assert unrelated_annotation.status_code == 201
            page.reload()
            page.locator('#projects-overview-list button').first.click()
            page.locator('#editor-panel').wait_for(state='visible')
            reveal_studio_control(page, '#wizard-scan-select')
            page.locator('#wizard-saved-scans').wait_for(state='visible')
            wait_for_browser_condition(page, "document.querySelector('#wizard-scan-select').options.length > 1")
            page.locator('#wizard-scan-select').select_option(index=1)
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            page.locator('#reference-compare-choices button').nth(1).click()
            wait_for_photo_annotation_image(page)
            # A polygon-only annotation does not change the confirmed camera's
            # photo, scan, calibration or matching-point bindings.
            assert page.locator('#photo-region-project').is_visible()

            second_scan = tmp_path / 'second-view.stl'
            second_scan.write_bytes(mesh.read_bytes())
            page.locator('#wizard-source-options > summary').click()
            page.locator('#wizard-multiscan-scale-confirm').check()
            with page.expect_response(lambda response: response.request.method == 'POST' and '/upload?' in response.url) as added_scan:
                page.locator('#wizard-add-scans-input').set_input_files(str(second_scan))
            assert added_scan.value.status == 201, added_scan.value.text()
            wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Přidaných skenů: 1')")
            page.locator('#wizard-prepare-btn').click()
            page.locator('#wizard-multiscan-review').wait_for(state='visible', timeout=60_000)
            if page.locator('#wizard-multiscan-confirm').is_disabled():
                reveal_studio_control(page, '#wizard-multiscan-adjust-apply')
                field = page.locator('#wizard-multiscan-adjust-controls fieldset').first
                field.locator('input[data-kind="translation"][data-axis="x"]').fill('0.1')
                with page.expect_response(lambda response: response.url.endswith('/adjust')) as adjusted:
                    page.locator('#wizard-multiscan-adjust-apply').click()
                assert adjusted.value.json()['needs_user_input'] is False
            assert page.locator('#wizard-multiscan-confirm').is_enabled()
            page.locator('#wizard-multiscan-confirm').click()
            page.locator('#wizard-multiscan-review').wait_for(state='hidden', timeout=60_000)

            page.reload()
            page.locator('#projects-overview-list button').first.click()
            page.locator('#editor-panel').wait_for(state='visible')
            page.locator('#step-node-1').click()
            reveal_studio_control(page, '#wizard-scan-select')
            page.locator('#wizard-saved-scans').wait_for(state='visible')
            wait_for_browser_condition(page, "document.querySelector('#wizard-scan-select').options.length > 2")
            page.locator('#wizard-scan-select').select_option(index=1)
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            assets = httpx.get(
                f'{base}/api/v1/projects/{project_id}/assets', headers=headers, trust_env=False,
            ).json()
            second_id = next(item['asset_id'] for item in assets if item['original_name'] == 'second-view.stl')
            registrations = httpx.get(
                f'{base}/api/v1/projects/{project_id}/multiscan', headers=headers, trust_env=False,
            ).json()['registrations']
            registration = httpx.get(
                f"{base}/api/v1/projects/{project_id}/multiscan/{registrations[0]['workflow_id']}",
                headers=headers, trust_env=False,
            ).json()
            source_index = registration['source_asset_ids'].index(second_id)
            source_to_project = np.asarray(registration['transforms'][source_index], dtype=np.float64)
            project_to_source = np.linalg.inv(source_to_project)
            extra_points = np.asarray([
                [-60, -30, -20], [-20, -45, 35], [30, -35, -40],
                [60, 5, 20], [-45, 45, 10], [25, 40, -15],
            ], dtype=np.float64)
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            page.locator('#reference-compare-choices button').nth(1).click()
            wait_for_photo_annotation_image(page)
            wait_for_browser_condition(
                page,
                "document.querySelector('#photo-annotation-status').textContent.includes('Klikáním označte oblast') "
                "|| document.querySelector('#photo-annotation-status').textContent.includes('Potvrzená poloha kamery byla obnovena')",
            )
            canvas = page.locator('#photo-annotation-canvas')
            for x, y in ((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)):
                bounds = canvas.bounding_box()
                canvas.click(position={'x': bounds['width'] * x, 'y': bounds['height'] * y})
            page.locator('#photo-annotation-input-mode').select_option('correspondence')
            wait_for_browser_condition(
                page,
                "document.querySelector('#photo-annotation-status').textContent.includes('Vyberte bod ve 3D náhledu')",
            )
            wait_for_browser_condition(page, "document.querySelector('#photo-correspondence-asset').options.length > 2")
            page.locator('#photo-correspondence-asset').select_option(second_id)
            assert page.locator('#photo-correspondence-asset').input_value() == second_id
            page.locator('#photo-correspondence-manual > summary').click()
            projected_points = [
                [(1200.0 * point[0] / (1200.0 + point[2]) + 640.0) / 1280,
                 (1200.0 * point[1] / (1200.0 + point[2]) + 480.0) / 960]
                for point in extra_points
            ]
            actual_image_points = canvas.evaluate(
                "(el, points) => { const r = el.getBoundingClientRect(); "
                "return points.map(p => [(Math.round(r.left + r.width * p[0]) - r.left) / r.width, "
                "(Math.round(r.top + r.height * p[1]) - r.top) / r.height]); }",
                projected_points,
            )
            second_pose_ties = []
            for point, image_point in zip(extra_points, actual_image_points):
                camera_z = 1200.0 + point[2]
                scan_point = np.asarray([
                    (image_point[0] * 1280 - 640) * camera_z / 1200.0,
                    (image_point[1] * 960 - 480) * camera_z / 1200.0,
                    point[2],
                ])
                second_pose_ties.append({
                    'image_point': image_point,
                    'scan_point_mm': (project_to_source @ np.append(scan_point, 1.0))[:3].tolist(),
                })
            for index, tie in enumerate(second_pose_ties, start=1):
                for axis, coordinate in zip(('x', 'y', 'z'), tie['scan_point_mm']):
                    page.locator(f'#photo-correspondence-{axis}').fill(str(coordinate))
                bounds = canvas.bounding_box()
                assert bounds['width'] > 0 and bounds['height'] > 0
                canvas.evaluate(
                    "(el, point) => { const rect = el.getBoundingClientRect(); "
                    "el.dispatchEvent(new MouseEvent('click', {bubbles:true, "
                    "clientX:rect.left + rect.width * point.x, "
                    "clientY:rect.top + rect.height * point.y})); }",
                    {'x': tie['image_point'][0], 'y': tie['image_point'][1]},
                )
                assert f'{index} z 6' in page.locator('#photo-correspondence-count').text_content(), (
                    page.locator('#photo-annotation-status').text_content(),
                    page.locator('#photo-annotation-input-mode').input_value(),
                    page.locator('#photo-correspondence-asset').input_value(),
                    bounds,
                )
            page.locator('#photo-annotation-note').fill('Vazby druhého skenu')
            assert '6 z 6' in page.locator('#photo-correspondence-count').text_content()
            with page.expect_response(
                lambda response: response.request.method == 'POST' and response.url.endswith('/annotations')
            ) as second_annotation:
                page.locator('#photo-annotation-save').click()
            assert second_annotation.value.status == 201, second_annotation.value.text()
            # The save reloads the photo editor after the POST response. Wait for
            # that reload before selecting the next scan and registration.
            wait_for_browser_condition(
                page, "document.querySelector('#photo-annotation-status').textContent.includes('Označení uloženo. Z uložených bodů')"
            )
            saved_annotations = httpx.get(
                f'{base}/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations',
                headers=headers, trust_env=False,
            ).json()['annotations']
            saved_second = next((item for item in saved_annotations
                                 if item.get('geometry_link', {}).get('asset_id') == second_id), None)
            assert saved_second is not None, (
                second_id,
                [(item.get('note'), item.get('geometry_link'), len(item.get('scan_correspondences', [])))
                 for item in saved_annotations],
            )
            np.testing.assert_allclose(
                [item['image_point'] for item in saved_second['scan_correspondences']],
                    [item['image_point'] for item in second_pose_ties], atol=1e-12,
            )
            np.testing.assert_allclose(
                [item['scan_point_mm'] for item in saved_second['scan_correspondences']],
                [item['scan_point_mm'] for item in second_pose_ties], atol=1e-9,
            )
            wait_for_photo_annotation_image(page)
            page.locator('#photo-annotation-input-mode').select_option('correspondence')
            wait_for_browser_condition(
                page,
                "document.querySelector('#photo-annotation-status').textContent.includes('Vyberte bod ve 3D náhledu')",
            )
            wait_for_browser_condition(page, "document.querySelector('#photo-correspondence-asset').options.length > 2")
            page.locator('#photo-correspondence-asset').select_option(asset_id)
            assert page.locator('#photo-correspondence-asset').input_value() == asset_id
            registration = page.locator('#photo-camera-pose-registration')
            wait_for_browser_condition(page, "document.querySelector('#photo-camera-pose-registration').options.length > 1")
            registration.select_option(index=1)
            pose_state = page.evaluate("""() => ({
                asset: document.querySelector('#photo-correspondence-asset').value,
                assets: Array.from(document.querySelector('#photo-correspondence-asset').options).map(option => option.value),
                registration: document.querySelector('#photo-camera-pose-registration').value,
                registrations: Array.from(document.querySelector('#photo-camera-pose-registration').options).map(option => option.value),
                registrationSources: (document.querySelector('#photo-camera-pose-registration')._registrations || []).map(item => ({id: item.workflow_id, sources: item.source_asset_ids})),
                annotationList: document.querySelector('#photo-annotation-list').textContent,
                count: document.querySelector('#photo-correspondence-count').textContent,
                mode: document.querySelector('#photo-annotation-input-mode').value,
                buttonDisabled: document.querySelector('#photo-camera-pose-estimate').disabled,
            })""")
            try:
                page.locator('#photo-camera-pose-estimate:enabled').wait_for(state='visible')
            except Exception as error:
                raise AssertionError(pose_state) from error
            assert page.locator('#photo-camera-pose-estimate').is_enabled(), pose_state
            with page.expect_response(
                lambda response: response.request.method == 'POST' and response.url.endswith('/camera-pose')
            ) as pose_estimate:
                page.locator('#photo-camera-pose-estimate').click()
            assert pose_estimate.value.status == 200, pose_estimate.value.text()
            pose_estimate_result = pose_estimate.value.json()
            assert pose_estimate_result['status'] == 'READY_FOR_REVIEW', (
                f"status={pose_estimate_result.get('status')} confidence={pose_estimate_result.get('confidence')} "
                f"reasons={pose_estimate_result.get('review_reason_codes')} count={pose_estimate_result.get('correspondence_count')} "
                f"coverage={pose_estimate_result.get('image_coverage_fraction')} "
                f"reprojection={pose_estimate_result.get('reprojection_error_px')} "
                f"nonplanarity={pose_estimate_result.get('nonplanarity_ratio')} "
                f"nullspace_gap={pose_estimate_result.get('nullspace_gap')} condition={pose_estimate_result.get('condition_number')}"
            )
            wait_for_browser_condition(
                page, "document.querySelector('#photo-camera-pose-result').textContent.includes('Poloha kamery je připravena ke kontrole.')"
            )
            page.locator('#photo-camera-pose-confirm').click()
            wait_for_browser_condition(
                page, "document.querySelector('#photo-annotation-status').textContent.includes('Poloha kamery je potvrzena')"
            )
            with page.expect_response(
                lambda response: response.request.method == 'POST' and response.url.endswith('/region-projection')
            ) as projection:
                page.locator('#photo-region-project').click()
            projected = projection.value.json()
            assert projected['status'] == 'READY_FOR_REVIEW'
            assert {item['asset_id'] for item in projected['source_face_ranges']} == {asset_id, second_id}
            assert projected['geometry_changed'] is False
            assert projected['candidate_created'] is False

            revised_project = httpx.get(
                f'{base}/api/v1/projects/{project_id}', headers=headers, trust_env=False,
            ).json()
            stale_dual_scan = httpx.post(
                f'{base}/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations',
                headers=headers,
                json={
                    'expected_revision': revised_project['revision'], 'region_type': 'unknown',
                    'polygon': [[0.3, 0.3], [0.4, 0.3], [0.35, 0.4]],
                    # Unlike the unrelated polygon above, revised matching
                    # points must invalidate the earlier camera approval.
                    'asset_id': asset_id,
                    'scan_correspondences': [
                        {'image_point': [tie['image_point'][0] + 0.015, tie['image_point'][1]],
                         'scan_point_mm': tie['scan_point_mm']}
                        for tie in pose_ties[:6]
                    ],
                }, trust_env=False,
            )
            assert stale_dual_scan.status_code == 201, stale_dual_scan.text
            page.reload()
            page.locator('#projects-overview-list button').first.click()
            page.locator('#editor-panel').wait_for(state='visible')
            page.locator('#step-node-1').click()
            reveal_studio_control(page, '#wizard-scan-select')
            page.locator('#wizard-saved-scans').wait_for(state='visible')
            wait_for_browser_condition(page, "document.querySelector('#wizard-scan-select').options.length > 2")
            page.locator('#wizard-scan-select').select_option(asset_id)
            page.locator('#wizard-open-scan').click()
            wait_for_browser_condition(page, "document.querySelector('#workflow-feedback').textContent.includes('Sken a podklady načteny.')")
            page.locator('#reference-compare').wait_for(state='visible')
            page.locator('#reference-compare > summary').click()
            page.locator('#reference-compare-choices button').nth(1).click()
            wait_for_photo_annotation_image(page)
            assert page.locator('#photo-region-project').is_hidden()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
