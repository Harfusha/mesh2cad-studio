"""Guided UI against the real local API; reconstruction responses are isolated explicitly."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import threading
import time
from urllib.parse import urlsplit

import httpx
import pytest
import uvicorn

from conftest import PLY, find_chrome, reveal_studio_control
from scan2cad_recovery.api import create_app

pytestmark = pytest.mark.browser


@pytest.fixture
def guided_page(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("SCAN2CAD_BROWSER_EXECUTABLE") or find_chrome()
    if not executable:
        pytest.skip("Chromium is not installed")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{sock.getsockname()[1]}"
    app = create_app(tmp_path / "workspace", token="guided-ui-test-" + "x" * 48)
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        with httpx.Client(base_url=address, trust_env=False, timeout=30) as client:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("The real local API did not start")
            client.get("/studio/").raise_for_status()
            with playwright.sync_playwright() as runtime:
                browser = runtime.chromium.launch(
                    executable_path=executable, headless=True,
                    args=["--no-sandbox", "--disable-dev-shm-usage", "--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"],
                )
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.set_default_timeout(10_000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(address + "/studio/", wait_until="domcontentloaded")
                page.locator("#projects-overview").wait_for(state="visible")
                yield page, client, errors
                browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        sock.close()


def create_project(page, name="Guided browser test"):
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill(name)
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator("#editor-panel").wait_for(state="visible")


def upload_scan(page):
    page.locator("#wizard-file-input").set_input_files(str(PLY))
    page.locator("#wizard-step-2").wait_for(state="visible")


def capture_evidence(page, filename):
    """Optional review artifacts from these exact browser interactions."""
    directory = os.environ.get("SCAN2CAD_UI_EVIDENCE_DIR")
    if directory:
        output = Path(directory)
        output.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(output / filename), full_page=not filename.startswith(("desktop-tools-", "desktop-review-")), animations="disabled")


def test_first_run_language_switch_preserves_inputs_and_persists(guided_page):
    page, _client, errors = guided_page
    assert page.locator("html").get_attribute("lang") == "en"
    assert page.locator("#studio-language").input_value() == "en"
    assert page.locator('#studio-primary-nav a[data-view="projects"]').inner_text() == "Projects"
    page.locator("#projects-onboarding").wait_for(state="visible")
    assert page.locator("#projects-onboarding li").count() == 4
    assert page.locator('label[for="projects-overview-name"]').is_visible()
    assert page.locator("#projects-overview").get_by_label("Project name", exact=True).is_visible()
    assert not page.locator("#projects-overview-search").is_enabled()
    capture_evidence(page, "desktop-projects-en.png")
    page.locator("#projects-overview-name").fill("My untouched project")
    page.locator("#studio-language").select_option("cs")
    assert page.locator("html").get_attribute("lang") == "cs"
    assert page.locator("#projects-overview-name").input_value() == "My untouched project"
    assert page.locator("#projects-onboarding-title").inner_text() == "Jak to funguje"
    capture_evidence(page, "desktop-projects-cs.png")
    page.reload(wait_until="domcontentloaded")
    page.locator("#projects-overview").wait_for(state="visible")
    assert page.locator("#studio-language").input_value() == "cs"
    assert page.locator("html").get_attribute("lang") == "cs"
    assert not errors


def test_workspace_entry_and_preview_controls_guide_first_use(guided_page):
    page, _client, errors = guided_page
    workspace = page.locator('#studio-primary-nav a[data-view="workspace"]')
    workspace.click()
    assert not page.url.endswith("#editor-panel")
    assert page.locator("#projects-overview-name").evaluate("el => el === document.activeElement")
    create_project(page)
    assert page.locator("#scan-view-reset").is_disabled()
    assert page.locator("#caliper-toggle").is_disabled()
    assert page.locator("#viewer-empty-state").is_visible()

    upload_scan(page)
    assert page.locator("#scan-view-reset").is_enabled()
    assert page.locator("#caliper-toggle").is_enabled()
    page.locator("#wizard-custom-scale-toggle").click()
    page.locator("#wizard-custom-scale-input").fill("1.25")
    page.locator("#wizard-custom-scale-reference").fill("Measured hole diameter: 25 mm")
    action = page.locator("#wizard-prepare-btn")
    assert action.is_enabled()
    bounds = action.bounding_box()
    assert 0 < bounds["y"] < bounds["y"] + bounds["height"] <= 768
    inspector = page.locator("#editor-inspector").bounding_box()
    assert inspector["y"] + inspector["height"] < bounds["y"]
    page.locator("#workspace-stage-tools").click()
    assert page.locator("#scan-cleaning-panel").is_visible()
    assert page.locator("#advanced-tools-section > summary").evaluate("el => el === document.activeElement")
    page.locator("#caliper-toggle").click()
    assert page.locator("#caliper-toggle").get_attribute("aria-pressed") == "true"
    page.locator("#caliper-toggle").click()
    assert page.locator("#caliper-toggle").get_attribute("aria-pressed") == "false"
    assert not errors


def test_czech_header_has_no_overlapping_actions_at_320_pixels(guided_page):
    page, _client, errors = guided_page
    page.set_viewport_size({"width": 320, "height": 720})
    page.locator("#studio-language").select_option("cs")
    assert page.get_by_role("combobox", name="Jazyk", exact=True).count() == 1
    navigation = page.locator("#studio-primary-nav").bounding_box()
    search = page.locator("#studio-tool-search").bounding_box()
    assert search["y"] + search["height"] <= navigation["y"]
    for link in page.locator("#studio-primary-nav a").all():
        bounds = link.bounding_box()
        assert navigation["x"] <= bounds["x"] < bounds["x"] + bounds["width"] <= navigation["x"] + navigation["width"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors


def test_settings_shows_ai_check_failures_and_a_read_only_model_inventory(guided_page):
    page, _client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="settings"]').click()
    models = page.locator("#ai-model-list")
    check = page.locator("#ai-check-status")
    assert models.is_hidden()
    page.route("**/ai/models", lambda route: route.fulfill(status=503, json={"detail": "Unavailable"}))
    check.click()
    page.get_by_text("Could not check AI availability. Try again.").wait_for()
    assert check.is_enabled()
    assert models.is_hidden()
    page.unroute("**/ai/models")
    page.route("**/ai/models", lambda route: route.fulfill(json={
        "models": [{"model_id": "local-model", "runtime": "ollama"}],
        "active_model": "local-model",
        "ollama_probe": {"online": True, "version": "test"},
    }))
    check.click()
    page.get_by_text("Detected models").click()
    assert models.get_by_role("listitem").inner_text() == "local-model (ollama)"
    assert "local-model" in page.locator("#ai-status-badge").inner_text()
    assert not errors


def test_prepare_confirms_real_scale_without_starting_a_build(guided_page):
    page, client, errors = guided_page
    create_project(page)
    assert page.locator("#step-node-2").get_attribute("aria-disabled") == "true"
    page.locator("#step-node-3").focus()
    page.keyboard.press("Enter")
    assert page.locator("#workflow-feedback").is_visible()
    assert page.locator("#wizard-step-1").is_visible()
    upload_scan(page)
    assert page.locator("#wizard-prepare-btn").is_disabled()
    assert page.locator("#step-node-3").get_attribute("aria-disabled") == "true"
    page.locator("#wizard-custom-scale-toggle").click()
    page.locator("#wizard-scale-calculator-details > summary").click()
    page.locator("#wizard-scale-calculator button").click()
    assert page.locator("#wizard-scale-calculator-status").get_attribute("data-kind") == "error"
    assert page.locator("#wizard-prepare-btn").is_disabled()
    page.locator("#wizard-scale-scan-length").fill("20")
    page.locator("#wizard-scale-part-length").fill("25")
    page.locator("#wizard-scale-calculator button").click()
    assert page.locator("#wizard-custom-scale-input").input_value() == "1.25"
    assert page.locator("#wizard-prepare-btn").is_disabled()
    page.locator("#wizard-custom-scale-reference").fill("Measured physical reference: 25 mm")
    page.locator("#studio-language").select_option("cs")
    assert page.locator("#wizard-custom-scale-input").input_value() == "1.25"
    assert page.locator("#wizard-custom-scale-reference").input_value() == "Measured physical reference: 25 mm"
    assert page.locator("#workflow-stage-title").inner_text() == "Nastavte měřítko"
    assert page.locator("#wizard-prepare-btn").is_enabled()
    page.locator("#wizard-scale-part-length").fill("30")
    assert page.locator("#wizard-scale-calculator-status").is_hidden()
    assert page.locator("#wizard-custom-scale-input").input_value() == ""
    assert page.locator("#wizard-prepare-btn").is_disabled()
    page.locator("#wizard-custom-scale-input").fill("1.25")
    page.locator("#wizard-scale-part-length").fill("25")
    assert page.locator("#wizard-custom-scale-input").input_value() == "1.25"
    page.locator("#wizard-scale-calculator button").click()
    assert page.locator("#wizard-prepare-btn").is_enabled()
    page.locator("#wizard-scale-calculator button").scroll_into_view_if_needed()
    heading = page.locator("#workflow-stage-title").bounding_box()
    inspector = page.locator("#editor-inspector").bounding_box()
    assert heading["y"] >= inspector["y"] and heading["y"] + heading["height"] <= inspector["y"] + 100
    capture_evidence(page, "desktop-scale-calculator-cs.png")
    page.locator("#wizard-scale-calculator-details > summary").click()
    capture_evidence(page, "desktop-prepare-cs.png")
    submitted_builds = []
    page.on("request", lambda request: submitted_builds.append(request.url)
            if request.method == "POST" and "reconstruction-jobs" in request.url else None)
    page.locator("#wizard-prepare-btn").focus()
    page.keyboard.press("Enter")
    page.locator("#wizard-step-3").wait_for(state="visible")
    assert page.locator("#workflow-stage-title").evaluate("el => el === document.activeElement")
    assert submitted_builds == [], "Preparing the scan must not implicitly start reconstruction"
    project = client.get("/api/v1/projects").json()[0]
    assets = client.get(f"/api/v1/projects/{project['id']}/assets").json()
    assert assets[0]["calibrated"] is True
    assert assets[0]["scale_mm_per_source_unit"] == 1.25
    page.locator("#studio-language").select_option("en")
    assert page.locator("#wizard-step-3").is_visible()
    assert page.locator("#wizard-run-btn").inner_text().strip() == "Build model"
    assert page.locator("#wizard-build-preflight").is_visible()
    assert PLY.name in page.locator("#wizard-build-source").inner_text()
    assert "1.25 mm / scan unit" in page.locator("#wizard-build-scale").inner_text()
    assert page.locator("#wizard-build-mode").inner_text() == "Automatic"
    capture_evidence(page, "desktop-build-en.png")
    assert not errors


def test_failed_scan_replacement_preserves_unsaved_scale_measurement(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.locator("#wizard-custom-scale-toggle").click()
    page.locator("#wizard-custom-scale-input").fill("1.234")
    page.locator("#wizard-custom-scale-reference").fill("Measured hole diameter: 8 mm")
    original_asset = page.locator("#asset").inner_text()

    page.route("**/api/v1/projects/*/upload?*", lambda route: route.fulfill(
        status=500, content_type="application/json",
        body=json.dumps({"detail": {"code": "TEST_UPLOAD_FAILURE"}}),
    ))
    with page.expect_response(lambda response: response.request.method == "POST" and "/upload?" in response.url) as upload:
        page.locator("#wizard-file-input").set_input_files({
            "name": "replacement.ply", "mimeType": "", "buffer": PLY.read_bytes(),
        })

    assert upload.value.status == 500
    page.locator("#wizard-upload-progress").wait_for(state="hidden")
    assert page.locator("#asset").inner_text() == original_asset
    assert page.locator("#wizard-custom-scale-panel").is_visible()
    assert page.locator("#wizard-custom-scale-input").input_value() == "1.234"
    assert page.locator("#wizard-custom-scale-reference").input_value() == "Measured hole diameter: 8 mm"
    assert page.locator("#wizard-scale-input").input_value() == "1.234"
    assert page.locator("#wizard-scale-reference").input_value() == "Measured hole diameter: 8 mm"
    assert not errors


def test_failed_build_is_visible_and_retryable_without_duplicate_submission(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    submissions = []

    def failed_job(route):
        request = route.request
        if request.method == "POST" and urlsplit(request.url).path.endswith("/smart-gpu/reconstruction-jobs"):
            submissions.append(request.method)
            route.fulfill(status=503, content_type="application/json", body=json.dumps({"detail": {"code": "TEST_WORKER_UNAVAILABLE"}}))
            return
        route.continue_()

    page.route("**/smart-gpu/reconstruction-jobs**", failed_job)
    page.locator("#wizard-run-btn").click()
    page.locator('#workflow-feedback[data-kind="error"]').wait_for(state="visible")
    assert page.locator("#wizard-step-3").is_visible()
    assert page.locator("#workflow-stage-title").inner_text() == "Build failed"
    assert page.locator("#wizard-reconstruction-retry").is_enabled()
    assert page.locator("#wizard-build-intro").is_hidden()
    assert page.locator(".wizard-step-3-title").count() == 0
    assert page.locator("#wizard-reconstruction-pause-help").is_hidden()
    assert "reconstructing your scan" not in page.locator("#wizard-build-progress").inner_text().lower()
    assert page.locator("#wizard-reconstruction-progress").get_attribute("value") == "0"
    assert page.locator("#wizard-reconstruction-progress-count").inner_text() == "0 / 7"
    assert page.locator("#wizard-build-stage-details").evaluate("el => el.open")
    assert "btn-primary-lg" in (page.locator("#wizard-reconstruction-retry").get_attribute("class") or "")
    retry_box = page.locator("#wizard-reconstruction-retry").bounding_box()
    assert retry_box["y"] + retry_box["height"] <= page.viewport_size["height"]
    assert page.locator("#workflow-stage-help").is_hidden()
    assert page.locator("#wizard-reconstruction-status").is_hidden()
    assert "Your original scan remains saved." in page.locator("#workflow-feedback").inner_text()
    assert page.locator(".pipeline-checklist .active").count() == 0
    capture_evidence(page, "desktop-retry-en.png")
    page.locator("#studio-language").select_option("cs")
    assert page.locator('#workflow-feedback[data-kind="error"]').is_visible()
    assert page.locator("#workflow-stage-title").inner_text() == "Model se nepodařilo vytvořit"
    page.locator("#wizard-reconstruction-retry").click()
    assert len(submissions) == 2
    assert not errors


@pytest.mark.parametrize(("status", "title", "action", "completed"), [
    ("QUEUED", "Build queued", "cancel", 0),
    ("PAUSED", "Build paused", "resume", 2),
])
def test_waiting_build_has_a_state_heading_and_action(guided_page, status, title, action, completed):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    job = {"id": "waiting-job", "status": status, "progress": {"completed_stages": completed, "total_stages": 7}}

    page.route("**/smart-gpu/reconstruction-jobs**", lambda route: route.fulfill(json=job))
    page.locator("#wizard-run-btn").click()
    page.locator(f"#wizard-reconstruction-{action}").wait_for(state="visible")
    assert page.locator("#workflow-stage-title").inner_text() == title
    assert page.locator("#wizard-reconstruction-progress").get_attribute("value") == str(completed)
    assert not errors


def test_fit_view_bounds_real_rendered_geometry_and_keyboard_hint(guided_page):
    from io import BytesIO
    from PIL import Image
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    canvas=page.locator("#scan-viewport")
    page.wait_for_function("() => window.scan2cadViewer.displayedCount > 0")
    assert page.locator("#viewer-navigation-hint").is_visible()
    for width,height in ((390,768),(768,768),(1366,768),(1920,1080)):
        page.set_viewport_size({"width":width,"height":height})
        page.locator("#scan-view-reset").click()
        im=Image.open(BytesIO(canvas.screenshot())).convert("RGB")
        # Cyan rendered scan points; the separate orientation triad is not cyan.
        from PIL import ImageChops
        import numpy as np
        r,g,b=im.split()
        mask=ImageChops.multiply(r.point(lambda x:255 if x<190 else 0), g.point(lambda x:255 if x>160 else 0))
        mask=ImageChops.multiply(mask,b.point(lambda x:255 if x>180 else 0))
        ys,xs=np.nonzero(np.asarray(mask))
        assert len(xs)>100
        # Ignore the small non-geometry coordinate-axis overlay. Exact point
        # clipping is independently checked in the projection unit test.
        x1,x2=np.percentile(xs,[0.5,99.5])
        y1,y2=np.percentile(ys,[0.5,99.5])
        assert x1>=im.width*.06 and x2<=im.width*.94
        assert y1>=im.height*.06 and y2<=im.height*.94
        assert max((x2-x1)/im.width,(y2-y1)/im.height)>.54
        capture_evidence(page,f"desktop-fit-{width}.png")
    assert not errors


def test_terminal_failure_preserves_observed_stage_and_progress(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    def job(route):
        if route.request.method=="POST":
            return route.fulfill(status=202,json={"id":"terminal-test","status":"QUEUED","progress":{"completed_stages":0,"total_stages":7}})
        return route.fulfill(json={"id":"terminal-test","status":"FAILED_TERMINAL","current_step":"mesh_prepared",
            "last_saved_stage":"design_intent_inferred","progress":{"stage":"mesh_prepared","completed_stages":4,"total_stages":7},
            "error":{"code":"SIMPLIFICATION_DEVIATION_TOO_HIGH","validation_reason":"BOUNDARY_GEOMETRY_CHANGED"}})
    page.route("**/smart-gpu/reconstruction-jobs**",job)
    page.locator("#wizard-run-btn").click()
    page.locator("#wizard-reconstruction-retry").wait_for(state="visible")
    assert page.locator("#wizard-reconstruction-progress-count").inner_text()=="4 / 7"
    assert "Simplification changed the mesh boundary." in page.locator("#wizard-reconstruction-status").inner_text()
    stage=page.locator("#wizard-reconstruction-failure-stage").inner_text()
    assert "Stage at failure:" in stage and "Last saved stage:" in stage
    assert page.locator("#reconstruction-step-mesh_prepared").evaluate("el => el.classList.contains('failed')")
    capture_evidence(page,"desktop-terminal-failure-en.png")
    page.locator("#studio-language").select_option("cs")
    assert "Poslední uložený krok:" in page.locator("#wizard-reconstruction-failure-stage").inner_text()
    capture_evidence(page,"desktop-terminal-failure-cs.png")
    assert not errors


def test_batch_upload_retains_progress_on_late_single_upload_failure(guided_page, tmp_path):
    page, _client, errors = guided_page
    create_project(page)
    held_uploads = {}

    def hold_upload(route):
        filename = route.request.url.split("filename=", 1)[1]
        held_uploads[filename] = route

    page.route("**/upload?*", hold_upload)
    files = [tmp_path / name for name in ("single.ply", "batch-a.ply", "batch-b.ply")]
    data = PLY.read_bytes()
    for path in files:
        path.write_bytes(data)

    upload = page.locator("#wizard-file-input")
    progress = page.locator("#wizard-upload-progress")
    with page.expect_request(lambda request: request.url.endswith("filename=single.ply")):
        upload.set_input_files(str(files[0]))
    progress.wait_for(state="visible")
    single_generation = progress.get_attribute("data-upload-generation")

    with page.expect_request(lambda request: request.url.endswith("filename=batch-a.ply")):
        upload.set_input_files([str(path) for path in files[1:]])
    batch_generation = progress.get_attribute("data-upload-generation")
    assert batch_generation is not None and batch_generation != single_generation

    with page.expect_response(lambda response: response.url.endswith("filename=single.ply")):
        held_uploads["single.ply"].fulfill(status=500, json={"detail": {"code": "TEST_UPLOAD_FAILED"}})
    assert progress.is_visible()
    assert progress.get_attribute("data-upload-generation") == batch_generation

    held_uploads["batch-a.ply"].fulfill(status=500, json={"detail": {"code": "TEST_UPLOAD_FAILED"}})
    progress.wait_for(state="hidden")
    assert not errors


def test_tool_finder_keyboard_prerequisites_and_navigation_never_run_a_tool(guided_page):
    page, _client, errors = guided_page
    mutations = []
    sockets = []
    page.on("request", lambda request: mutations.append(request.url) if request.method == "POST" else None)
    page.on("websocket", lambda socket: sockets.append(socket.url))
    page.keyboard.press("Control+k")
    query = page.locator("#studio-tool-query")
    assert query.evaluate("el => el === document.activeElement")
    query.fill("měřítko")
    units = page.locator('[data-tool-id="units"]')
    assert units.get_attribute("aria-disabled") == "true"
    assert units.locator(".studio-tool-result__reason").inner_text()
    page.keyboard.press("Enter")
    assert page.locator("#studio-tool-dialog").is_visible()
    units.focus()
    page.keyboard.press("Enter")
    assert page.locator("#studio-tool-dialog").is_visible()
    assert page.locator("#projects-overview").is_visible()
    query.fill("terminal")
    query.focus()
    page.keyboard.press("ArrowDown")
    assert page.locator('[data-tool-id="terminal"]').evaluate("el => el === document.activeElement")
    page.keyboard.press("Space")
    assert page.locator("#studio-tool-dialog").is_hidden()
    assert page.locator("#settings-view").is_visible()
    assert page.locator("#terminal-connect-btn").is_visible()
    assert page.locator("#terminal-connect-btn").evaluate("el => el === document.activeElement")
    assert page.get_by_role("textbox", name="Enter a command").is_disabled()
    assert page.locator("#terminal-send-btn").is_disabled()
    assert sockets == [], "Opening Terminal must not connect it"
    assert mutations == [], "Tool search is navigation, not an operation"
    page.locator("#studio-tool-search").click()
    query.fill("not-a-real-tool-name")
    assert page.locator("#studio-tool-empty").is_visible()
    page.keyboard.press("Escape")
    assert page.locator("#studio-tool-search").evaluate("el => el === document.activeElement")
    assert not errors


def test_terminal_shows_when_the_server_refuses_the_connection(guided_page):
    page, _client, errors = guided_page
    page.keyboard.press("Control+k")
    page.locator("#studio-tool-query").fill("terminal")
    page.locator('[data-tool-id="terminal"]').click()
    page.locator("#studio-language").select_option("cs")
    assert page.get_by_role("textbox", name="Zadejte příkaz").is_disabled()
    assert "Terminál není připojen" in page.locator("#terminal-screen").inner_text()
    page.locator("#terminal-connect-btn").click()
    page.locator("#terminal-status.is-error").wait_for()
    assert page.locator("#terminal-connect-btn").inner_text() == "Připojit terminál"
    assert page.locator("#terminal-send-btn").is_disabled()
    assert "je terminál na serveru povolený" in page.locator("#terminal-status").inner_text()
    assert not errors


def test_tool_finder_reveals_advanced_controls_and_preserves_work_in_both_languages(guided_page):
    page, _client, errors = guided_page
    # Playwright arms native chooser interception asynchronously on subscription.
    # Register before navigation so the first keyboard activation is intercepted.
    page.on("filechooser", lambda _chooser: None)
    create_project(page, "Workshop bracket")
    upload_scan(page)
    assert page.locator("#workspace-title").inner_text() == "Workshop bracket"
    original = page.evaluate("({ project: state.project.id, asset: state.asset.asset_id, calibrated: state.asset.calibrated })")
    page.locator("#workspace-sources-toggle").click()
    page.wait_for_function("() => document.querySelector('#wizard-scan-select').options.length > 1")
    assert page.locator("#wizard-project-select").input_value() == original["project"]
    assert page.locator("#wizard-saved-scans").is_visible()
    page.locator("#wizard-scan-select").select_option(original["asset"])
    page.locator("#workspace-sources-toggle").click()
    page.locator("#workspace-sources-toggle").click()
    page.wait_for_function("() => document.querySelector('#wizard-scan-select').value === state.asset.asset_id")
    page.locator("#workspace-sources-toggle").click()
    mutations = []
    page.on("request", lambda request: mutations.append(request.url)
            if request.method == "POST" and not request.url.endswith("/studio/stage") else None)

    def find_tool(query_text, tool_id):
        page.locator("#studio-tool-search").click()
        page.locator("#studio-tool-query").fill(query_text)
        page.locator(f'[data-tool-id="{tool_id}"]').click()
        assert page.locator("#studio-tool-dialog").is_hidden()

    find_tool("kalibrace", "calibration")
    assert page.locator("#wizard-step-2").is_visible()
    assert page.locator("#calibration-references").is_visible()
    page.locator("#calibration-references").fill("edge, 20, 25, 0.1\nsecond, 40, 50, 0.1")
    find_tool("CAD definition", "definition")
    assert page.locator("#wizard-step-1").is_visible()
    assert page.locator("#compiler-ir-json").is_visible()
    page.locator("#compiler-ir-json").fill('{"draft": "preserve this text"}')
    page.locator("#studio-language").select_option("cs")
    find_tool("calibration", "calibration")
    assert page.locator("#calibration-references").input_value() == "edge, 20, 25, 0.1\nsecond, 40, 50, 0.1"
    find_tool("definice", "definition")
    assert page.locator("#compiler-ir-json").input_value() == '{"draft": "preserve this text"}'
    find_tool("photos", "photos")
    assert page.locator("#wizard-add-photos-btn").evaluate("el => el === document.activeElement")
    with page.expect_file_chooser() as chooser:
        page.keyboard.press("Enter")
    chooser.value.set_files([])
    find_tool("podstavec", "cleaning")
    assert page.locator("#cleaning-kind").is_visible()
    assert page.evaluate("({ project: state.project.id, asset: state.asset.asset_id, calibrated: state.asset.calibrated })") == original
    assert mutations == [], "Finding controls must not calibrate, compile, clean, import or reconstruct"
    missing = page.evaluate("""async () => {
      const { TOOL_CATALOG } = await import('/studio/dist/app/tool-catalog.mjs');
      return TOOL_CATALOG.filter(tool => !document.querySelector(tool.target)).map(tool => tool.id);
    }""")
    assert missing == [], f"Tool destinations missing from the actual UI: {missing}"
    page.locator("#studio-tool-search").click()
    page.locator("#studio-tool-query").fill("měřítko")
    capture_evidence(page, "desktop-tools-cs.png")
    page.keyboard.press("Escape")
    page.locator("#studio-language").select_option("en")
    page.locator("#studio-tool-search").click()
    page.locator("#studio-tool-query").fill("model")
    capture_evidence(page, "desktop-tools-en.png")
    assert not errors


def test_keyboard_stages_settings_and_narrow_layout_keep_the_working_session(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.locator("#step-node-2").focus()
    page.keyboard.press("ArrowLeft")
    assert page.locator("#step-node-1").evaluate("element => element === document.activeElement")
    page.keyboard.press("Enter")
    assert page.locator("#wizard-step-1").is_visible()
    page.locator("#step-node-2").click()
    page.locator('#studio-primary-nav a[data-view="settings"]').click()
    assert page.locator("#settings-view").is_visible()
    assert page.locator("#editor-panel").is_hidden()
    capture_evidence(page, "desktop-settings-en.png")
    page.locator('#studio-primary-nav a[data-view="workspace"]').click()
    assert page.locator("#wizard-step-2").is_visible()
    page.locator("#workspace-sources-toggle").click()
    assert page.locator("#editor-sidebar").is_visible()
    page.locator("#workspace-sources-toggle").click()
    assert page.locator("#editor-sidebar").is_hidden()
    original = page.evaluate("({ project: state.project.id, asset: state.asset.asset_id })")
    navigation_mutations = []
    page.on("request", lambda request: navigation_mutations.append(request.url) if request.method == "POST" else None)
    for width in (1920, 1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 768})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert page.locator("#scan-viewport").bounding_box()["width"] >= min(300, width - 50)
        if width >= 1024:
            for control in ('.scale-preset-btn[data-unit="mm"]', '#wizard-prepare-btn'):
                bounds = page.locator(control).bounding_box()
                assert 0 <= bounds["y"] < bounds["y"] + bounds["height"] <= 768
        else:
            task = page.locator("#editor-inspector").bounding_box()
            preview = page.locator("#editor-main-column").bounding_box()
            assert task["y"] + task["height"] <= preview["y"], "The current task should precede the preview on a narrow screen"
            page.locator("#workspace-show-preview").click()
            assert page.locator("#viewer-mode-scan").evaluate("el => el === document.activeElement")
            page.locator("#workspace-return-to-task").click()
            assert page.locator("#workflow-stage-title").evaluate("el => el === document.activeElement")
            page.evaluate("window.scrollTo(0, 0)")
        capture_evidence(page, f"desktop-prepare-{width}-en.png")
    assert page.evaluate("({ project: state.project.id, asset: state.asset.asset_id })") == original
    assert navigation_mutations == [], "Responsive navigation must not alter scans or start operations"
    assert not errors


def test_task_changes_reveal_the_heading_without_resetting_tools_in_the_same_step(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    page.locator("#step-node-2").click()
    page.locator("#workspace-stage-tools").click()
    page.locator("#context-scale > summary").click()
    page.locator("#scale").fill("2.25")
    inspector = page.locator("#editor-inspector")
    inspector.evaluate("el => el.scrollTop = el.scrollHeight")
    scroll_before = inspector.evaluate("el => el.scrollTop")
    assert scroll_before > 100, "This scenario must start in the lower part of an expanded task"
    page.locator("#step-node-2").click()
    assert inspector.evaluate("el => el.scrollTop") == scroll_before
    page.locator("#step-node-3").click()
    assert inspector.evaluate("el => el.scrollTop") == 0
    task = inspector.bounding_box()
    title = page.locator("#workflow-stage-title").bounding_box()
    assert task["y"] <= title["y"] < title["y"] + title["height"] <= task["y"] + task["height"]
    assert page.locator("#scale").input_value() == "2.25"
    assert page.locator("#step-node-3").evaluate("el => el === document.activeElement"), "Step navigation retains keyboard focus for arrow-key navigation"
    assert not errors


def test_clearing_a_model_preview_keeps_the_scan_and_removes_model_evidence(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.wait_for_function("() => window.scan2cadViewer.displayedCount > 0")
    mutations = []
    page.on("request", lambda request: mutations.append(request.url) if request.method == "POST" else None)
    result = page.evaluate("""() => {
      const viewer = window.scan2cadViewer;
      const source = { count: viewer.displayedCount, units: viewer.scanUnits };
      // Deliberate renderer fixture: the source scan is real, this small model tests reset behavior only.
      viewer.setCadPreview({ status: 'PREVIEW_ONLY', units: 'mm',
        display_vertices: [[0,0,0], [1,0,0], [0,1,0]], display_faces: [[0,1,2]],
        display_face_bindings: [{ parameter_key: 'width', feature_id: 'test-face' }],
        bounds: { min: [0,0,0], max: [1,1,1] } });
      viewer.setUnknownRegions([{min:[0,0,0], max:[1,1,1], reason:'model-only test region'}]);
      viewer.setGeometryEvidence({schema_version:1, observed_regions:[{triangle_count:1}], inferred_regions:[], unknown_regions:[{}], completed_regions:[]});
      viewer.setProposalPreview([[1,0,0]]);
      viewer.setProtectedRegions([{center:[0,0,0], radius:1}]);
      viewer.setDeviationAvailable(true);
      const hadModel = viewer.cadCount > 0 && viewer.startCadFeatureSelection(() => {});
      viewer.clearCadPreview();
      return { source, hadModel, count:viewer.displayedCount, units:viewer.scanUnits, model:viewer.cadCount,
        proposals:viewer.proposalCount, unknown:viewer.unknownRegionCount,
        canPickModel:viewer.startCadFeatureSelection(() => {}),
        protected:document.querySelector('#scan-protected-regions').childElementCount,
        modelEvidence:document.querySelector('#scan-unknown-regions').childElementCount };
    }""")
    assert result["hadModel"] is True
    assert result["count"] == result["source"]["count"]
    assert result["units"] == result["source"]["units"]
    assert result["model"] == 0 and result["canPickModel"] is False
    assert result["unknown"] == 0 and result["modelEvidence"] == 0
    assert result["proposals"] == 1 and result["protected"] > 0
    assert page.locator("#viewer-mode-scan").get_attribute("aria-pressed") == "true"
    assert page.locator("#viewer-mode-model").is_disabled()
    assert page.locator("#viewer-mode-compare").is_disabled()
    assert page.locator('#viewer-heatmap-mode option[value="deviation"]').is_disabled()
    assert not page.locator("#scan-viewport-status").inner_text().startswith("Model preview")
    assert mutations == [], "Clearing a stale visual model must not change the scan or project"
    assert not errors


def test_fit_view_keeps_unknown_region_edges_inside_the_overlay(guided_page):
    page, _client, errors = guided_page
    create_project(page)
    upload_scan(page)
    page.wait_for_function("() => window.scan2cadViewer.displayedCount > 0")
    page.evaluate("""() => {
      const box = {min: [-2, -2, -2], max: [2, 2, 2], edge_count: 12};
      window.scan2cadViewer.setUnknownRegions([box]);
      window.scan2cadViewer.setObservedOpenBoundaries([box]);
    }""")
    page.locator("#scan-view-reset").click()
    points = page.locator("#scan-unknown-regions line").evaluate_all("""lines => {
      const rect = lines[0].ownerSVGElement.getBoundingClientRect();
      const width = rect.width, height = rect.height;
      return {width, height, points: lines.flatMap(line =>
        ['x1', 'y1', 'x2', 'y2'].map(key => Number(line.getAttribute(key))))};
    }""")
    assert len(points["points"]) == 24 * 4
    assert all(0 <= value <= (points["width"] if index % 2 == 0 else points["height"])
               for index, value in enumerate(points["points"]))
    assert not errors


def test_real_build_review_download_and_reopen_keep_honest_geometry_status(guided_page, tmp_path):
    """Real CPU job, STEP export and saved candidate; no job/candidate mocks."""
    import trimesh

    page, client, errors = guided_page
    source = tmp_path / "surface-scan.ply"
    surface = trimesh.creation.icosphere(subdivisions=2)
    surface.update_faces(surface.triangles_center[:, 2] < 0.5)
    surface.remove_unreferenced_vertices()
    surface.export(source)
    create_project(page, "Surface review")
    page.locator("#wizard-file-input").set_input_files(str(source))
    page.locator("#wizard-step-2").wait_for(state="visible")
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    page.locator("#wizard-run-btn").click()
    page.locator('#wizard-step-4:not([hidden]), #workflow-feedback[data-kind="error"]').first.wait_for(state="visible", timeout=90_000)
    assert page.locator("#wizard-step-4").is_visible(), page.locator("#workflow-feedback").text_content()
    assert page.locator("#wizard-success-title").inner_text().startswith("Open surface")
    page.locator("#step-node-2").click()
    assert page.locator("#workflow-feedback").is_hidden()
    page.locator("#step-node-4").click()
    other_formats = page.locator("#wizard-other-downloads")
    assert other_formats.get_attribute("open") is None
    other_formats.locator("summary").click()
    assert other_formats.get_by_role("button", name="All files (ZIP)").is_visible()
    other_formats.locator("summary").click()
    assert page.locator("#wizard-open-surface-help").is_visible()
    assert page.locator("#candidate-confirm").is_hidden()
    assert page.locator("#cad-dxf-export").is_disabled()
    assert page.locator("#metrology-cert-view").is_disabled()
    assert "add scans from other angles" in page.locator("#wizard-success-desc").inner_text().lower()
    page.wait_for_function("() => !document.querySelector('#viewer-mode-compare').disabled")
    selected_before_views = page.evaluate("({ project: state.project.id, asset: state.asset.asset_id, candidate: state.candidate.candidate_id })")
    view_mutations = []
    page.on("request", lambda request: view_mutations.append(request.url) if request.method == "POST" else None)
    for mode, scan_visible, model_visible in [("scan", True, False), ("model", False, True), ("compare", True, True)]:
        page.locator(f"#viewer-mode-{mode}").click()
        assert page.locator(f"#viewer-mode-{mode}").get_attribute("aria-pressed") == "true"
        assert page.locator('[data-view-layer="scan"]').is_checked() == scan_visible
        assert page.locator('[data-view-layer="cad"]').is_checked() == model_visible
        caption = page.locator("#scan-viewport-status").inner_text()
        if mode == "scan":
            assert not caption.startswith("Model preview")
            assert "points" in caption
        else:
            assert caption.startswith("Model preview")
    assert page.evaluate("({ project: state.project.id, asset: state.asset.asset_id, candidate: state.candidate.candidate_id })") == selected_before_views
    assert view_mutations == [], "View modes only change visible layers, never the model or API"
    for locale in ("en", "cs"):
        page.locator("#studio-language").select_option(locale)
        for width, height in ((1366, 768), (1280, 720), (1024, 768)):
            page.set_viewport_size({"width": width, "height": height})
            inspector = page.locator("#editor-inspector").bounding_box()
            quality = page.locator("#wizard-success-banner").bounding_box()
            step = page.locator("#wizard-downloads-grid button.is-primary").bounding_box()
            assert inspector["y"] <= quality["y"] < quality["y"] + quality["height"] < step["y"]
            assert step["y"] + step["height"] <= min(height, inspector["y"] + inspector["height"]), f"Primary STEP export is clipped at {width}×{height} in {locale}"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            capture_evidence(page, f"desktop-review-{width}-{locale}.png")
    page.set_viewport_size({"width": 1366, "height": 768})
    page.locator("#studio-language").select_option("en")
    capture_evidence(page, "desktop-review-en.png")
    page.keyboard.press("Control+k")
    page.locator("#studio-tool-query").fill("compare")
    page.locator('[data-tool-id="compare"]').click()
    assert page.locator("#wizard-review-comparison").get_attribute("open") is not None
    assert page.locator("#wizard-review-comparison-title").evaluate("el => el === document.activeElement")
    assert page.locator("#wizard-review-comparison .field-help").is_visible()
    page.locator("#wizard-review-comparison-title").click()
    assert view_mutations == [], "Opening comparison guidance only reveals existing controls"
    page.locator("#studio-language").select_option("cs")
    assert page.locator("#wizard-success-title").inner_text().startswith("Otevřený povrch")
    assert "doplňte skeny z dalších stran" in page.locator("#wizard-success-desc").inner_text()
    assert page.locator("#copilot-input").get_attribute("aria-label") == "Požadovaná úprava modelu"
    assert page.locator("#hub-code-editor").get_attribute("aria-label") == "Kód modelu v Pythonu"
    assert "Geometrie: Otevřený povrch" in page.locator("#lineage").text_content()
    assert page.locator("#candidate-confirm").is_hidden()
    capture_evidence(page, "desktop-review-cs.png")
    coverage = page.locator("#viewer-geometry-details")
    assert coverage.get_attribute("open") is None
    coverage.locator("summary").click()
    assert "Rozsah zakrytí neznáme." in coverage.locator("#viewer-geometry-counts").inner_text()
    assert page.locator("#scan-unknown-regions > text").count() == 0
    coverage.locator("summary").click()
    with page.expect_download() as download:
        page.locator("#wizard-downloads-grid button.is-primary").click()
    artifact = tmp_path / "reviewed-surface.step"
    download.value.save_as(artifact)
    assert artifact.stat().st_size > 100
    assert "ISO-10303-21" in artifact.read_text(errors="replace")
    capture_evidence(page, "desktop-export-cs.png")
    project = client.get("/api/v1/projects").json()[0]
    candidates = client.get(f"/api/v1/projects/{project['id']}/cad/candidates").json()
    candidate_id = candidates[0]["candidate_id"]
    page.reload(wait_until="domcontentloaded")
    page.locator("#projects-overview").wait_for(state="visible")
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-list article button").click()
    page.locator('[data-resume-target="wizard-model-select"]').click()
    page.locator("#editor-sidebar").wait_for(state="visible")
    if page.locator("#wizard-saved-projects").get_attribute("open") is None:
        page.locator("#wizard-saved-projects > summary").click()
    page.locator("#wizard-model-select").select_option(candidate_id)
    page.locator("#wizard-open-model").click()
    page.locator("#wizard-step-4").wait_for(state="visible", timeout=30_000)
    assert page.locator("#wizard-success-title").inner_text().startswith("Otevřený povrch")
    page.locator("#studio-language").select_option("en")
    assert page.locator("#wizard-success-title").inner_text().startswith("Open surface")
    assert "Geometry: Open surface" in page.locator("#lineage").text_content()
    assert page.locator("#candidate-confirm").is_hidden()
    page.wait_for_function("() => !document.querySelector('#viewer-mode-model').disabled")
    page.evaluate("window.scan2cadViewer.clearCadPreview()")
    assert page.locator("#viewer-mode-model").is_disabled()
    reveal_studio_control(page, "#load-exports").click()
    page.wait_for_function("() => !document.querySelector('#viewer-mode-model').disabled", timeout=30_000)
    assert page.evaluate("state.candidate.candidate_id") == candidate_id
    create_project(page, "New empty project")
    for mode in ["scan", "model", "compare"]:
        assert page.locator(f"#viewer-mode-{mode}").is_disabled()
        assert page.locator(f"#viewer-mode-{mode}").get_attribute("aria-pressed") == "false"
    assert page.locator('[data-view-layer="cad"]').is_disabled(), "A new project must not retain the previous model mesh"
    assert not errors
