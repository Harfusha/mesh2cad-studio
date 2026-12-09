from __future__ import annotations

from typing import Any

import pytest

from test_guided_studio_browser import guided_page

pytestmark = pytest.mark.browser


def test_pcvr_stage_update_hydrates_open_desktop_workspace(guided_page: Any) -> None:
    page, client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill("Shared desktop and PCVR stage")
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator("#editor-panel").wait_for(state="visible")
    project_id = page.evaluate("window.state.project.id")
    assert page.locator("#editor-workspace").get_attribute("data-workflow-stage") == "1"

    response = client.post(
        f"/api/v1/projects/{project_id}/studio/stage",
        json={"stage": "cad", "stage_index": 2, "source": "pcvr"},
        headers={"Origin": str(client.base_url).rstrip("/")},
    )
    assert response.status_code == 200, response.text

    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for(timeout=8_000)
    assert not errors


def test_desktop_open_preserves_saved_pcvr_stage_until_user_changes_it(guided_page: Any) -> None:
    page, client, errors = guided_page
    origin = {"Origin": str(client.base_url).rstrip("/")}
    project = client.post("/api/v1/projects", json={"name": "PCVR stage before desktop opens"}, headers=origin)
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    stage_path = f"/api/v1/projects/{project_id}/studio/stage"
    response = client.post(stage_path, json={"stage": "cad", "stage_index": 2, "source": "pcvr"}, headers=origin)
    assert response.status_code == 200, response.text

    page.reload(wait_until="domcontentloaded")
    page.locator(f'.projects-overview-card[data-project-id="{project_id}"]').get_by_role("button").click()
    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for(timeout=8_000)
    assert client.get(stage_path).json()["source"] == "pcvr"

    with page.expect_response(lambda item: item.url.endswith(stage_path) and item.request.method == "POST") as posted:
        page.locator("#step-node-1").click()
    assert posted.value.ok
    saved = client.get(stage_path).json()
    assert (saved["stage"], saved["stage_index"], saved["source"]) == ("scan", 0, "desktop")
    assert not errors



def test_desktop_reads_pcvr_stage_after_its_own_stage_write_is_rejected(guided_page: Any) -> None:
    page, client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill("Rejected desktop stage")
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator('#editor-workspace[data-workflow-stage="1"]').wait_for()
    project_id = page.evaluate("window.state.project.id")
    stage_path = f"/api/v1/projects/{project_id}/studio/stage"
    origin = {"Origin": str(client.base_url).rstrip("/")}
    assert client.post(
        stage_path,
        json={"stage": "cad", "stage_index": 2, "source": "pcvr"},
        headers=origin,
    ).is_success
    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for()

    denied = []

    def reject_desktop_post(route: Any) -> None:
        if route.request.method != "POST":
            route.continue_()
            return
        denied.append(route.request.post_data_json)
        route.fulfill(status=409, json={"detail": {"code": "PROJECT_REVISION_CONFLICT"}})

    page.route(f"**{stage_path}", reject_desktop_post)
    page.locator("#step-node-1").click()
    page.locator('#editor-workspace[data-workflow-stage="1"]').wait_for()
    page.locator('#editor-workspace[data-workflow-stage="3"]').wait_for(timeout=8_000)

    assert denied == [{"stage": "scan", "stage_index": 0, "source": "desktop"}]
    assert not errors
