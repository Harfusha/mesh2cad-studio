from __future__ import annotations

from conftest import wait_for_browser_condition


class _Locator:
    def __init__(self, count: int) -> None:
        self._count = count

    def count(self) -> int:
        return self._count


class _Page:
    def __init__(self, count: int) -> None:
        self._count = count

    def locator(self, _selector: str) -> _Locator:
        return _Locator(self._count)


def test_browser_condition_handles_present_and_missing_selectors() -> None:
    wait_for_browser_condition(_Page(1), "!!document.querySelector('#present')")
    wait_for_browser_condition(_Page(0), "!document.querySelector('#missing')")
