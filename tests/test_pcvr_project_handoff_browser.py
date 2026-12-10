"""PCVR-to-desktop project handoff against the authenticated local Studio."""
from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx
import pytest

from conftest import PLY
from test_guided_studio_browser import guided_page

if TYPE_CHECKING:
    from playwright.sync_api import Page

pytestmark = pytest.mark.browser


def test_studio_handoff_query_reopens_the_same_project(guided_page: tuple[Page, httpx.Client, list[str]]) -> None:
    page, _client, errors = guided_page
    page.locator('#studio-primary-nav a[data-view="projects"]').click()
    page.locator("#projects-overview-name").fill("PCVR handoff")
    page.locator('#projects-overview-create button[type="submit"]').click()
    page.locator("#editor-panel").wait_for(state="visible")
    project_id = page.evaluate("window.state.project.id")

    parts = urlsplit(page.url)
    handoff_url = urlunsplit((parts.scheme, parts.netloc, "/studio/", urlencode({"project_id": project_id}), ""))
    page.goto(handoff_url, wait_until="domcontentloaded")
    page.wait_for_function(
        "id => window.state.project?.id === id && document.querySelector('#project-list')?.value === id",
        arg=project_id,
    )
    page.locator("#editor-panel").wait_for(state="visible")

    assert page.locator("#project-list").input_value() == project_id
    assert not errors


@pytest.mark.parametrize("same_project", [True, False], ids=["selected-scan", "other-project"])
def test_studio_handoff_restores_only_the_projects_selected_scan(guided_page: tuple[Page, httpx.Client, list[str]], same_project: bool) -> None:
    page, client, errors = guided_page
    origin = {"Origin": str(client.base_url).rstrip("/")}

    def create_project(name: str) -> str:
        response = client.post("/api/v1/projects", json={"name": name}, headers=origin)
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    project_id = create_project("PCVR scan handoff")
    upload_project = project_id if same_project else create_project("Separate PCVR project")
    upload = client.post(
        f"/api/v1/projects/{upload_project}/upload?expected_revision=0&filename=vr-selected.ply",
        content=PLY.read_bytes(),
        headers={**origin, "Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["asset_id"]
    path = f"/api/v1/projects/{project_id}/studio/stage"
    assert client.post(
        path, json={"stage": "scan", "stage_index": 0, "source": "pcvr"}, headers=origin
    ).is_success

    query = urlencode({"project_id": project_id, "asset_id": asset_id})
    page.goto(f"{origin['Origin']}/studio/?{query}", wait_until="domcontentloaded")
    page.locator("#editor-panel").wait_for(state="visible")

    if same_project:
        page.locator(f'#editor-panel[data-pcvr-asset-id="{asset_id}"]').wait_for()
        page.locator("#workflow-feedback").filter(has_text="Scan and reference data loaded.").wait_for()
        assert page.locator("#asset-list").input_value() == asset_id
    else:
        page.locator("#workflow-feedback").filter(has_text="The scan was not found.").wait_for()
        assert page.locator("#editor-panel").get_attribute("data-pcvr-asset-id") is None

    assert page.locator("#editor-workspace").get_attribute("data-workflow-stage") == "1"
    saved = client.get(path).json()
    assert (saved["stage"], saved["source"]) == ("scan", "pcvr")
    assert not errors
