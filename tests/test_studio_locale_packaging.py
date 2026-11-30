"""The installed desktop must include the same localization modules as the checkout."""
from __future__ import annotations

from pathlib import Path
import re
import tomllib

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def test_all_browser_modules_and_catalogs_are_included_in_wheel_data() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    data_files = config["tool"]["setuptools"]["data-files"]
    packaged = {
        path.resolve()
        for destination, patterns in data_files.items()
        if destination.startswith("share/scan2cad/web")
        for pattern in patterns
        for path in ROOT.glob(pattern)
    }
    for path in (ROOT / "web").rglob("*"):
        if path.is_relative_to(ROOT / "web" / "dist"):
            continue
        if path.suffix not in {".js", ".mjs", ".html", ".css"}:
            continue
        assert path.resolve() in packaged, f"Installed Studio would be missing {path.relative_to(ROOT)}"
        if path.suffix not in {".js", ".mjs"}:
            continue
        for specifier in re.findall(r"(?:from\s*|import\s*)['\"](\.[^'\"]+)['\"]", path.read_text(encoding="utf-8")):
            dependency = (path.parent / specifier).resolve()
            assert dependency.is_file(), f"Missing module: {specifier} from {path.name}"
            assert dependency in packaged, f"Module excluded from installed desktop: {dependency}"
