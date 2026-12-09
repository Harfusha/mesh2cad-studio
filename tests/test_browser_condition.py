from __future__ import annotations

from conftest import wait_for_browser_condition


class _Locator:
    def __init__(self, count: int, text: str = "") -> None:
        self._count = count
        self._text = text

    def count(self) -> int:
        return self._count

    def text_content(self) -> str:
        return self._text


class _Page:
    def __init__(self, count: int, text: str = "") -> None:
        self._count = count
        self._text = text

    def locator(self, _selector: str) -> _Locator:
        return _Locator(self._count, self._text)


def test_browser_condition_handles_present_and_missing_selectors() -> None:
    wait_for_browser_condition(_Page(1), "!!document.querySelector('#present')")
    wait_for_browser_condition(_Page(0), "!document.querySelector('#missing')")


def test_browser_condition_negates_text_match_not_element_existence() -> None:
    wait_for_browser_condition(
        _Page(1, "Osa navržena; bez oblasti se změnila"),
        "!document.querySelector('#review').textContent.includes('Oblast se změnila')",
        timeout=0,
    )
