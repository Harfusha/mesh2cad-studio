import pytest

import conftest
pytestmark = pytest.mark.browser


def test_find_chrome_uses_playwright_managed_chromium(monkeypatch, tmp_path):
    browser = tmp_path / "playwright-chromium.exe"
    browser.write_bytes(b"browser")

    monkeypatch.setattr(conftest, "_find_system_chrome", lambda: None, raising=False)
    monkeypatch.setattr(
        conftest, "_find_playwright_chromium", lambda: str(browser), raising=False
    )

    assert conftest.find_chrome() == str(browser)


def test_required_browser_mode_fails_instead_of_skipping(monkeypatch):
    monkeypatch.setenv("SCAN2CAD_REQUIRE_BROWSER_E2E", "1")
    monkeypatch.setattr(conftest, "_find_system_chrome", lambda: None, raising=False)
    monkeypatch.setattr(conftest, "_find_playwright_chromium", lambda: None, raising=False)

    with pytest.raises(RuntimeError, match="CHROMIUM_NOT_INSTALLED"):
        conftest.find_chrome()
