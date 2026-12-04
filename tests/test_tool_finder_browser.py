from test_guided_studio_browser import guided_page


def test_tool_finder_announces_result_count_and_locale(guided_page):
    page, _client, errors = guided_page
    page.keyboard.press("Control+k")
    query = page.locator("#studio-tool-query")
    status = page.locator("#studio-tool-result-status")
    assert status.is_visible()
    assert status.get_attribute("role") == "status"
    assert status.get_attribute("aria-live") == "polite"
    query.fill("calibration")
    assert status.inner_text() == "Matching tools: 1"
    page.locator("#studio-language").select_option("cs")
    assert status.inner_text() == "Počet odpovídajících nástrojů: 1"
    query.fill("no-such-tool")
    assert status.inner_text() == "Počet odpovídajících nástrojů: 0"
    assert not errors
