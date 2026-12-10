"""Project navigation and recovery through the visible UI and the real local API."""
from __future__ import annotations

import pytest

from conftest import reveal_studio_control, show_sources_in_browser
from test_guided_studio_browser import capture_evidence, create_project, guided_page, upload_scan

pytestmark = pytest.mark.browser


def _projects(client):
    response = client.get("/api/v1/projects")
    response.raise_for_status()
    return response.json()


def _post(client, path, payload):
    response = client.post(
        path, json=payload, headers={"Origin": str(client.base_url).rstrip("/")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _seed_project(client, name):
    return _post(client, "/api/v1/projects", {"name": name})


def _card(page, project_id):
    return page.locator(f'.projects-overview-card[data-project-id="{project_id}"]')


def _wait_for_workspace(page, project_id):
    page.wait_for_function(
        "id => window.state.project?.id === id && !document.querySelector('#editor-panel').hidden",
        arg=project_id,
    )


def _fail_list(route):
    if route.request.method == "GET":
        route.fulfill(status=503, json={"detail": {"code": "TEST_LIST_UNAVAILABLE"}})
    else:
        route.continue_()


def _build_surface_model(page, tmp_path, filename, radius=1.0):
    """Use the same real CPU surface path as the guided workflow regression."""
    import trimesh

    source = tmp_path / filename
    surface = trimesh.creation.icosphere(subdivisions=2, radius=radius)
    surface.update_faces(surface.triangles_center[:, 2] < radius * 0.5)
    surface.remove_unreferenced_vertices()
    surface.export(source)
    page.locator("#step-node-1").click()
    page.locator("#wizard-file-input").set_input_files(str(source))
    page.locator("#wizard-step-2").wait_for(state="visible")
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    page.locator("#wizard-prepare-btn").click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    page.locator("#wizard-run-btn").click()
    page.locator('#wizard-step-4:not([hidden]), #workflow-feedback[data-kind="error"]').first.wait_for(
        state="visible", timeout=90_000,
    )
    assert page.locator("#wizard-step-4").is_visible(), page.locator("#workflow-feedback").text_content()
    return page.evaluate("({ projectId: state.project.id, assetId: state.asset.asset_id, candidateId: state.candidate.candidate_id })")


def test_project_list_failure_keeps_search_and_draft_and_has_explicit_retry(guided_page):
    page, client, errors = guided_page
    bracket = _seed_project(client, "Žlutý držák")
    _seed_project(client, "Upper plate")
    page.locator("#projects-overview-refresh").click()
    _card(page, bracket["id"]).wait_for(state="visible")
    page.locator("#projects-overview-search").fill("zluty")
    assert page.locator(".projects-overview-card").count() == 1
    page.locator("#projects-overview-name").fill("Unsubmitted bracket")

    page.route("**/api/v1/projects", _fail_list)
    page.locator("#projects-overview-refresh").click()
    feedback = page.locator('#projects-overview-feedback[data-kind="error"]')
    feedback.wait_for(state="visible")
    assert "Could not refresh the project list." in feedback.inner_text()
    assert _card(page, bracket["id"]).is_visible()
    assert page.locator("#projects-overview-name").input_value() == "Unsubmitted bracket"
    assert page.locator("#projects-overview-search").input_value() == "zluty"
    assert page.locator("#projects-overview-retry").is_visible()

    page.locator("#studio-language").select_option("cs")
    assert "Seznam projektů se nepodařilo obnovit." in feedback.inner_text()
    assert page.locator("#projects-overview-name").input_value() == "Unsubmitted bracket"
    capture_evidence(page, "phase3-project-list-retry-cs.png")
    page.unroute("**/api/v1/projects", _fail_list)
    with page.expect_response(lambda response: response.request.method == "GET" and response.url.endswith("/api/v1/projects")):
        page.locator("#projects-overview-retry").click()
    feedback.wait_for(state="hidden")
    assert page.locator("#projects-overview-search").input_value() == "zluty"
    assert page.locator(".projects-overview-card").count() == 1
    page.locator("#projects-overview-clear").click()
    assert page.locator(".projects-overview-card").count() == 2
    capture_evidence(page, "phase3-projects-cs.png")
    assert len(_projects(client)) == 2, "Retrying a read must never create a project"
    assert not errors


def test_failed_create_stays_visible_and_retains_the_name_for_retry(guided_page):
    page, client, errors = guided_page
    attempts = []

    def reject_create(route):
        if route.request.method == "POST":
            attempts.append(route.request.post_data_json)
            route.fulfill(status=503, json={"detail": {"code": "TEST_CREATE_UNAVAILABLE"}})
        else:
            route.continue_()

    page.route("**/api/v1/projects", reject_create)
    page.locator("#projects-overview-name").fill("Mounting bracket draft")
    page.locator("#projects-overview-submit").click()
    feedback = page.locator('#projects-create-feedback[data-kind="error"]')
    feedback.wait_for(state="visible")
    assert "Could not create the project." in feedback.inner_text()
    assert page.locator("#projects-overview").is_visible()
    assert page.locator("#projects-overview-name").input_value() == "Mounting bracket draft"
    assert page.locator("#projects-overview-submit").is_enabled()
    assert _projects(client) == []

    page.locator("#studio-language").select_option("cs")
    assert "Projekt se nepodařilo vytvořit." in feedback.inner_text()
    page.unroute("**/api/v1/projects", reject_create)
    page.locator("#projects-overview-submit").click()
    page.locator("#editor-panel").wait_for(state="visible")
    projects = _projects(client)
    assert len(projects) == 1 and projects[0]["name"] == "Mounting bracket draft"
    assert attempts == [{"name": "Mounting bracket draft"}]
    assert not errors


def test_pending_create_accepts_one_post_and_translates_its_pending_state(guided_page):
    page, client, errors = guided_page
    pending = []

    def hold_create(route):
        if route.request.method == "POST":
            pending.append(route)
        else:
            route.continue_()

    page.route("**/api/v1/projects", hold_create)
    page.locator("#projects-overview-name").fill("Single submission")
    page.locator("#projects-overview-submit").dblclick()
    assert len(pending) == 1
    assert page.locator("#projects-overview-submit").is_disabled()
    assert page.locator("#projects-overview-name").is_disabled()
    assert page.locator("#projects-overview-create").get_attribute("aria-busy") == "true"
    assert "Creating project" in page.locator("#projects-create-feedback").inner_text()
    page.locator("#studio-language").select_option("cs")
    assert "Vytváříme projekt" in page.locator("#projects-create-feedback").inner_text()
    assert page.locator("#projects-overview-name").input_value() == "Single submission"

    response = pending[0].fetch()
    assert response.status == 201
    project = response.json()
    pending[0].fulfill(response=response)
    _wait_for_workspace(page, project["id"])
    assert len(pending) == 1
    assert len(_projects(client)) == 1
    assert page.locator("#projects-overview-create").get_attribute("aria-busy") == "false"
    assert not errors


def test_created_project_survives_a_failed_list_refresh_without_another_post(guided_page):
    page, client, errors = guided_page
    mutations = []
    page.on("request", lambda request: mutations.append(request.url)
            if request.method == "POST" and request.url.endswith("/api/v1/projects") else None)
    page.route("**/api/v1/projects", _fail_list)
    page.locator("#projects-overview-name").fill("Saved despite list failure")
    page.locator("#projects-overview-submit").click()
    page.locator("#editor-panel").wait_for(state="visible")
    projects = _projects(client)
    assert len(projects) == 1
    project = projects[0]
    assert page.evaluate("window.state.project.id") == project["id"]
    assert page.locator("#workspace-title").inner_text() == project["name"]
    assert len(mutations) == 1
    assert page.locator("#projects-create-feedback").is_hidden()

    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    feedback = page.locator('#projects-overview-feedback[data-kind="error"]')
    feedback.wait_for(state="visible")
    assert _card(page, project["id"]).is_visible(), "The saved project remains available even when listing fails"
    page.unroute("**/api/v1/projects", _fail_list)
    page.locator("#projects-overview-retry").click()
    feedback.wait_for(state="hidden")
    assert len(_projects(client)) == 1 and len(mutations) == 1
    assert not errors


def test_failed_project_open_keeps_the_current_real_model_until_retry_succeeds(guided_page, tmp_path):
    page, client, errors = guided_page
    create_project(page, "Model being reviewed")
    model = _build_surface_model(page, tmp_path, "reviewed-surface.ply")
    current = page.evaluate("window.state.project")
    other = _seed_project(client, "Another part")
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    _card(page, other["id"]).get_by_role("button").click()
    _wait_for_workspace(page, other["id"])
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    _card(page, current["id"]).get_by_role("button").click()
    _wait_for_workspace(page, current["id"])
    page.locator("#wizard-resume").wait_for(state="visible")
    assert page.locator('[data-resume-target="wizard-scan-select"]').is_visible()
    capture_evidence(page, "phase3-project-resume-en.png")
    page.locator('[data-resume-target="wizard-model-select"]').click()
    page.locator(f'#wizard-model-select option[value="{model["candidateId"]}"]').wait_for(state="attached")
    page.locator("#wizard-model-select").select_option(model["candidateId"])
    page.locator("#wizard-open-model").click()
    page.locator("#wizard-step-4").wait_for(state="visible")
    page.wait_for_function("() => window.scan2cadViewer.cadCount > 0")
    cad_count = page.evaluate("window.scan2cadViewer.cadCount")
    selected = page.locator("#wizard-model-select").input_value()

    def fail_assets(route):
        route.fulfill(status=503, json={"detail": {"code": "TEST_ASSETS_UNAVAILABLE"}})

    pattern = f"**/api/v1/projects/{other['id']}/assets"
    page.route(pattern, fail_assets)
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    _card(page, other["id"]).get_by_role("button").click()
    page.locator('#projects-overview-feedback[data-kind="error"]').wait_for(state="visible")
    assert page.locator("#projects-overview").is_visible()
    assert page.evaluate("window.state.project.id") == current["id"]
    assert page.evaluate("window.state.candidate.candidate_id") == model["candidateId"]
    assert page.evaluate("window.scan2cadViewer.cadCount") == cad_count
    assert page.locator("#wizard-model-select").input_value() == selected
    assert page.locator("#project-list").input_value() == current["id"]
    assert page.locator("#editor-workspace").get_attribute("data-workflow-stage") == "4"

    page.unroute(pattern, fail_assets)
    page.locator("#projects-overview-retry").click()
    _wait_for_workspace(page, other["id"])
    assert page.evaluate("window.state.candidate") is None
    assert not errors


def test_returning_to_the_current_project_keeps_scale_draft_and_scan_selection(guided_page):
    page, _client, errors = guided_page
    create_project(page, "Working scan")
    upload_scan(page)
    project_id = page.evaluate("window.state.project.id")
    asset_id = page.evaluate("window.state.asset.asset_id")
    page.locator("#wizard-custom-scale-toggle").click()
    page.locator("#wizard-custom-scale-input").fill("2.75")
    page.locator("#wizard-custom-scale-reference").fill("Measured 27.5 mm reference")
    show_sources_in_browser(page)
    page.locator(f'#wizard-scan-select option[value="{asset_id}"]').wait_for(state="attached")
    page.locator("#wizard-scan-select").select_option(asset_id)
    mutations = []
    page.on("request", lambda request: mutations.append(request.url) if request.method == "POST" else None)
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    _card(page, project_id).get_by_role("button").click()
    _wait_for_workspace(page, project_id)
    assert page.locator("#wizard-step-2").is_visible()
    assert page.locator("#wizard-custom-scale-input").input_value() == "2.75"
    assert page.locator("#wizard-custom-scale-reference").input_value() == "Measured 27.5 mm reference"
    assert page.locator("#wizard-scan-select").input_value() == asset_id
    assert page.evaluate("window.state.asset.asset_id") == asset_id
    assert mutations == [], "Returning to the current project must not save scale or start work"
    assert not errors


def test_saved_model_preview_failure_clears_old_geometry_and_retries_without_rebuilding(guided_page, tmp_path):
    page, _client, errors = guided_page
    create_project(page, "Preview recovery")
    first = _build_surface_model(page, tmp_path, "first-surface.ply", radius=1.0)
    second = _build_surface_model(page, tmp_path, "second-surface.ply", radius=1.5)
    assert first["candidateId"] != second["candidateId"]
    reveal_studio_control(page, "#wizard-model-select")
    page.locator(f'#wizard-model-select option[value="{first["candidateId"]}"]').wait_for(state="attached")
    page.locator("#wizard-model-select").select_option(first["candidateId"])
    page.locator("#wizard-open-model").click()
    page.wait_for_function(
        "id => state.candidate?.candidate_id === id && window.scan2cadViewer.cadCount > 0 && !document.querySelector('#viewer-mode-model').disabled",
        arg=first["candidateId"],
    )
    page.locator("#viewer-preview-feedback").wait_for(state="hidden")
    mutations = []
    page.on("request", lambda request: mutations.append(request.url)
            if request.method == "POST" and not request.url.endswith("/studio/stage") else None)

    def fail_preview(route):
        route.fulfill(status=503, json={"detail": {"code": "TEST_PREVIEW_UNAVAILABLE"}})

    model_pattern = f'**/api/v1/projects/{second["projectId"]}/cad/candidates/{second["candidateId"]}/preview'
    page.route(model_pattern, fail_preview)
    page.locator("#wizard-model-select").select_option(second["candidateId"])
    page.locator("#wizard-open-model").click()
    feedback = page.locator('#viewer-preview-feedback[data-kind="error"]')
    feedback.wait_for(state="visible")
    assert page.evaluate("window.state.candidate.candidate_id") == second["candidateId"]
    assert page.evaluate("window.scan2cadViewer.cadCount") == 0, "Model A must not remain beneath model B's identity"
    assert page.locator("#viewer-mode-model").is_disabled()
    assert page.locator("#viewer-mode-compare").is_disabled()
    assert "The model is saved" in feedback.inner_text()
    assert page.locator("#viewer-preview-retry").is_visible()
    capture_evidence(page, "phase3-model-preview-error-en.png")
    page.locator("#studio-language").select_option("cs")
    assert "Model je uložený" in feedback.inner_text()
    capture_evidence(page, "phase3-model-preview-error-cs.png")

    page.unroute(model_pattern, fail_preview)
    page.locator("#viewer-preview-retry").click()
    page.locator("#viewer-preview-feedback").wait_for(state="hidden")
    assert page.evaluate("window.scan2cadViewer.cadCount") > 0
    assert page.locator("#viewer-mode-model").is_enabled()
    assert page.locator("#viewer-mode-compare").is_enabled()
    assert page.evaluate("window.state.candidate.candidate_id") == second["candidateId"]

    # A missing source scan must not leave an old scan available for comparison,
    # even though the selected model's own preview has loaded successfully.
    scan_pattern = f'**/api/v1/projects/{second["projectId"]}/assets/{second["assetId"]}/preview**'
    page.route(scan_pattern, fail_preview)
    page.locator("#wizard-open-model").click()
    feedback.wait_for(state="visible")
    assert "Náhled původního skenu" in feedback.inner_text()
    assert page.evaluate("window.scan2cadViewer.displayedCount") == 0
    assert page.evaluate("window.scan2cadViewer.cadCount") > 0
    assert page.locator("#viewer-mode-scan").is_disabled()
    assert page.locator("#viewer-mode-compare").is_disabled()
    assert page.locator("#viewer-mode-model").is_enabled()
    page.unroute(scan_pattern, fail_preview)
    page.locator("#viewer-preview-retry").click()
    page.locator("#viewer-preview-feedback").wait_for(state="hidden")
    assert page.locator("#viewer-mode-compare").is_enabled()

    # Choosing a scan ends this model preview attempt and removes its retry.
    page.route(model_pattern, fail_preview)
    page.locator("#wizard-open-model").click()
    feedback.wait_for(state="visible")
    reveal_studio_control(page, "#wizard-scan-select").select_option(second["assetId"])
    page.locator("#wizard-open-scan").click()
    page.locator("#wizard-step-2").wait_for(state="visible")
    assert page.locator("#viewer-preview-feedback").is_hidden()
    assert page.locator("#viewer-preview-feedback").text_content() == ""
    assert page.locator("#viewer-preview-retry").is_hidden()
    assert page.evaluate("window.state.candidate") is None
    assert page.evaluate("window.state.asset.asset_id") == second["assetId"]
    page.unroute(model_pattern, fail_preview)
    assert mutations == [], "Retry preview must only reload saved data"
    assert not errors
