"""Guided UI against the real local API; reconstruction responses are isolated explicitly."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from conftest import PLY, find_chrome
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
                page.goto(address + "/studio/", wait_until="networkidle")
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
        page.screenshot(path=str(output / filename), full_page=True, animations="disabled")


def test_first_run_language_switch_preserves_inputs_and_persists(guided_page):
    page, _client, errors = guided_page
    assert page.locator("html").get_attribute("lang") == "en"
    assert page.locator("#studio-language").input_value() == "en"
    assert page.locator('#studio-primary-nav a[data-view="projects"]').inner_text() == "Projects"
    capture_evidence(page, "desktop-projects-en.png")
    page.locator("#projects-overview-name").fill("My untouched project")
    page.locator("#studio-language").select_option("cs")
    assert page.locator("html").get_attribute("lang") == "cs"
    assert page.locator("#projects-overview-name").input_value() == "My untouched project"
    capture_evidence(page, "desktop-projects-cs.png")
    page.reload(wait_until="networkidle")
    assert page.locator("#studio-language").input_value() == "cs"
    assert page.locator("html").get_attribute("lang") == "cs"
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
    page.locator("#wizard-custom-scale-input").fill("1.25")
    page.locator("#wizard-custom-scale-reference").fill("Measured physical reference: 25 mm")
    page.locator("#studio-language").select_option("cs")
    assert page.locator("#wizard-custom-scale-input").input_value() == "1.25"
    assert page.locator("#wizard-custom-scale-reference").input_value() == "Measured physical reference: 25 mm"
    assert page.locator("#wizard-prepare-btn").is_enabled()
    capture_evidence(page, "desktop-prepare-cs.png")
    submitted_builds = []
    page.on("request", lambda request: submitted_builds.append(request.url)
            if request.method == "POST" and "reconstruction-jobs" in request.url else None)
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    assert submitted_builds == [], "Preparing the scan must not implicitly start reconstruction"
    project = client.get("/api/v1/projects").json()[0]
    assets = client.get(f"/api/v1/projects/{project['id']}/assets").json()
    assert assets[0]["calibrated"] is True
    assert assets[0]["scale_mm_per_source_unit"] == 1.25
    page.locator("#studio-language").select_option("en")
    assert page.locator("#wizard-step-3").is_visible()
    assert page.locator("#wizard-run-btn").inner_text().strip() == "Build model"
    capture_evidence(page, "desktop-build-en.png")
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
        submissions.append(route.request.method)
        route.fulfill(status=503, content_type="application/json", body=json.dumps({"detail": {"code": "TEST_WORKER_UNAVAILABLE"}}))

    page.route("**/smart-gpu/reconstruction-jobs", failed_job)
    page.locator("#wizard-run-btn").click()
    page.locator('#workflow-feedback[data-kind="error"]').wait_for(state="visible")
    assert page.locator("#wizard-step-3").is_visible()
    assert page.locator("#wizard-reconstruction-retry").is_enabled()
    assert page.locator("#wizard-build-intro").is_hidden()
    capture_evidence(page, "desktop-retry-en.png")
    page.locator("#studio-language").select_option("cs")
    assert page.locator('#workflow-feedback[data-kind="error"]').is_visible()
    page.locator("#wizard-reconstruction-retry").click()
    assert len(submissions) == 2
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
    page.locator('#studio-primary-nav a[data-view="workspace"]').click()
    assert page.locator("#wizard-step-2").is_visible()
    page.locator("#workspace-sources-toggle").click()
    assert page.locator("#editor-sidebar").is_visible()
    page.locator("#workspace-sources-toggle").click()
    assert page.locator("#editor-sidebar").is_hidden()
    for width in (1920, 1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 768})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert page.locator("#scan-viewport").bounding_box()["width"] >= min(300, width - 50)
        if width >= 1024:
            for control in ('.scale-preset-btn[data-unit="mm"]', '#wizard-prepare-btn'):
                bounds = page.locator(control).bounding_box()
                assert 0 <= bounds["y"] < bounds["y"] + bounds["height"] <= 768
        capture_evidence(page, f"desktop-prepare-{width}-en.png")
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
    assert page.locator("#wizard-open-surface-help").is_visible()
    assert page.locator("#candidate-confirm").is_hidden()
    assert page.locator("#cad-dxf-export").is_disabled()
    assert page.locator("#metrology-cert-view").is_disabled()
    assert "not a closed solid" in page.locator("#wizard-success-desc").inner_text()
    capture_evidence(page, "desktop-review-en.png")
    page.locator("#studio-language").select_option("cs")
    assert page.locator("#wizard-success-title").inner_text().startswith("Otevřený povrch")
    assert "ne uzavřené těleso" in page.locator("#wizard-success-desc").inner_text().lower()
    assert "Geometrie: Otevřený povrch" in page.locator("#lineage").text_content()
    assert page.locator("#candidate-confirm").is_hidden()
    capture_evidence(page, "desktop-review-cs.png")
    with page.expect_download() as download:
        page.locator("#wizard-downloads-grid button.is-primary").click()
    artifact = tmp_path / "reviewed-surface.step"
    download.value.save_as(artifact)
    assert artifact.stat().st_size > 100
    assert "ISO-10303-21" in artifact.read_text(errors="replace")
    project = client.get("/api/v1/projects").json()[0]
    candidates = client.get(f"/api/v1/projects/{project['id']}/cad/candidates").json()
    candidate_id = candidates[0]["candidate_id"]
    page.reload(wait_until="networkidle")
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-list article button").click()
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
    assert not errors
