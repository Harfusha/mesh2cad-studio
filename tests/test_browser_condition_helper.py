"""Regression tests for the shared browser-condition helper."""
from typing import Any

import pytest

from conftest import wait_for_browser_condition


class WidthLocator:
    def locator(self, selector: str) -> "WidthLocator":
        assert selector == "#preview"
        return self

    def evaluate(self, expression: str) -> int:
        assert expression == "el => el.naturalWidth"
        return 800

    def inner_text(self, **kwargs: Any) -> str:
        return "800"


@pytest.mark.parametrize(
    ("comparison", "expected"),
    [
        ("> 0", True),
        (">= 800", True),
        ("=== 800", True),
        ("> 800", False),
        (">= 801", False),
        ("=== 799", False),
    ],
)
def test_browser_condition_natural_width(comparison: str, expected: bool) -> None:
    expression = "document.querySelector('#preview').naturalWidth " + comparison
    if expected:
        wait_for_browser_condition(WidthLocator(), expression, timeout=0)
    else:
        with pytest.raises(AssertionError, match="Timed out waiting"):
            wait_for_browser_condition(WidthLocator(), expression, timeout=0)
