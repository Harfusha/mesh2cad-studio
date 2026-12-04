"""Real DOM checks for language changes without recreating working controls."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from conftest import find_chrome

pytestmark = pytest.mark.browser
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def locale_page():
    playwright = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("SCAN2CAD_BROWSER_EXECUTABLE") or find_chrome()
    if not executable:
        pytest.skip("Chromium is not installed")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(
            executable_path=executable,
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        page = browser.new_page(locale="cs-CZ")
        page.set_content('<main id="host"></main>')
        page.add_script_tag(path=str(ROOT / "web/dist/app/locales/messages.js"))
        page.add_script_tag(path=str(ROOT / "web/dist/app/i18n-core.js"))
        page.evaluate("""() => {
            window.locale = Scan2CADI18n.createI18n({storage: null, document, messages: {
                en: {name: 'Name', hint: 'Enter a name', choice: 'Current scan', action: 'Continue'},
                cs: {name: 'Název', hint: 'Zadejte název', choice: 'Aktuální sken', action: 'Pokračovat'}
            }});
            locale.setupLocalization(document);
        }""")
        yield page
        browser.close()


def test_markup_translation_preserves_inputs_focus_selection_and_listeners(locale_page):
    page = locale_page
    assert page.evaluate("locale.getLocale()") == "en", "Browser language must not override the English default"
    page.evaluate("""() => {
        const host = document.getElementById('host');
        locale.bindMarkup(host, () => `<label>${locale.t('name')}<input id="name" placeholder="${locale.t('hint')}" value="Initial"></label>
            <select id="scan"><option value="a">${locale.t('choice')}</option><option value="user-file">User scan.stl</option></select>
            <button id="continue">${locale.t('action')}</button>`);
        window.savedInput = document.getElementById('name');
        window.savedSelect = document.getElementById('scan');
        window.savedButton = document.getElementById('continue');
        window.clicks = 0;
        savedButton.addEventListener('click', () => clicks++);
    }""")
    page.locator("#name").fill("Můj vlastní projekt.stl")
    page.locator("#scan").select_option("user-file")
    page.locator("#name").focus()
    page.locator("#name").evaluate("element => element.setSelectionRange(4, 11)")
    page.evaluate("locale.setLocale('cs')")
    assert page.locator("label").inner_text() == "Název"
    assert page.locator("#name").get_attribute("placeholder") == "Zadejte název"
    assert page.locator("#continue").inner_text() == "Pokračovat"
    assert page.locator("#name").input_value() == "Můj vlastní projekt.stl"
    assert page.locator("#scan").input_value() == "user-file"
    assert page.evaluate("document.activeElement === savedInput")
    assert page.evaluate("[savedInput.selectionStart, savedInput.selectionEnd]") == [4, 11]
    assert page.evaluate("savedInput === document.getElementById('name') && savedSelect === document.getElementById('scan') && savedButton === document.getElementById('continue')")
    page.locator("#continue").click()
    assert page.evaluate("clicks") == 1
    page.evaluate("locale.setLocale('en')")
    assert page.locator("#name").input_value() == "Můj vlastní projekt.stl"
    assert page.locator("#scan").input_value() == "user-file"
    assert page.locator("#continue").inner_text() == "Continue"


def test_text_bindings_preserve_appended_controls_and_discarded_markup_stays_discarded(locale_page):
    page = locale_page
    page.evaluate("""() => {
        const host = document.getElementById('host');
        const label = document.createElement('label');
        locale.bindText(label, 'name');
        const input = document.createElement('input');
        input.id = 'retained'; input.value = '12.75'; label.append(input); host.append(label);
        const previous = document.createElement('section'); previous.id = 'replaced'; host.append(previous);
        locale.bindMarkup(previous, () => `<p>${locale.t('name')}</p>`);
        const replacement = document.createElement('input'); replacement.id = 'new-control'; replacement.value = 'Untouched';
        previous.replaceChildren(replacement);
        window.retained = input; window.replacement = replacement;
        locale.setLocale('cs');
    }""")
    assert page.locator("label").inner_text() == "Název"
    assert page.locator("#retained").input_value() == "12.75"
    assert page.locator("#new-control").input_value() == "Untouched"
    assert page.locator("#replaced p").count() == 0
    assert page.evaluate("retained === document.getElementById('retained') && replacement === document.getElementById('new-control')")
