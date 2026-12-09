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
