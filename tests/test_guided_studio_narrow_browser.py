"""Short viewport access to the safe preparation action."""
from __future__ import annotations

import pytest

from test_guided_studio_browser import capture_evidence, create_project, guided_page, upload_scan

pytestmark = pytest.mark.browser


@pytest.mark.parametrize(("viewport", "language"), [
    ((390, 768), "en"),
    ((390, 768), "cs"),
    ((640, 360), "en"),
])
def test_short_narrow_viewport_keeps_task_action_reachable(guided_page, viewport, language):
    page, _client, errors = guided_page
    page.locator("#studio-language").select_option(language)
    create_project(page)
    upload_scan(page)
    page.locator("#step-node-2").click()
    page.set_viewport_size({"width": viewport[0], "height": viewport[1]})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

    task = page.locator(".editor-task-column").bounding_box()
    preview = page.locator("#editor-main-column").bounding_box()
    assert task["y"] + task["height"] <= preview["y"]
    action = page.locator("#wizard-prepare-btn")
    initial_box = action.bounding_box()
    if viewport == (390, 768):
        assert initial_box["y"] + initial_box["height"] <= viewport[1]
    if viewport == (640, 360):
        inspector = page.locator("#editor-inspector")
        assert inspector.evaluate("el => getComputedStyle(el).overflowY !== 'auto' && el.scrollHeight <= el.clientHeight + 1")
        unit = page.locator('.scale-preset-btn[data-unit="mm"]')
        unit.scroll_into_view_if_needed()
        assert page.evaluate("window.scrollY > 0"), "Short viewport should use page scroll, not a nested inspector"
        unit_box = unit.bounding_box()
        assert 0 <= unit_box["y"] and unit_box["y"] + unit_box["height"] <= viewport[1]
        assert unit.evaluate("el => el.contains(document.elementFromPoint(el.getBoundingClientRect().x + el.offsetWidth / 2, el.getBoundingClientRect().y + el.offsetHeight / 2))")
        unit_scroll_y = page.evaluate("window.scrollY")
    action.scroll_into_view_if_needed()
    action_box = action.bounding_box()
    assert 0 <= action_box["y"] and action_box["y"] + action_box["height"] <= viewport[1]
    if viewport == (640, 360):
        assert page.evaluate("window.scrollY") >= unit_scroll_y
    assert not action.is_enabled(), "Scale confirmation must stay disabled until a unit is selected"
    assert action.evaluate("(el, [x, y]) => el.contains(document.elementFromPoint(x, y))", [
        action_box["x"] + action_box["width"] / 2,
        action_box["y"] + action_box["height"] / 2,
    ])

    capture_evidence(page, f"narrow-prepare-{viewport[0]}x{viewport[1]}-{language}.png")
    page.locator('.scale-preset-btn[data-unit="mm"]').click()
    assert action.is_enabled()
    action.click()
    page.locator("#wizard-step-3").wait_for(state="visible")
    assert not errors
