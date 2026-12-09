"""PCVR-to-desktop project handoff against the authenticated local Studio."""
from __future__ import annotations

from urllib.parse import urlencode, urlsplit, urlunsplit

import pytest
from typing import Any

from test_guided_studio_browser import guided_page

pytestmark = pytest.mark.browser


def test_studio_handoff_query_reopens_the_same_project(guided_page: Any) -> None:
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
