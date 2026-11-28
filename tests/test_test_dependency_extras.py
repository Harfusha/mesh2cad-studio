"""Keep the documented test extra sufficient for test-module collection."""

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_test_extra_includes_headless_opencv_for_cv2_test_imports():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    test_dependencies = project["project"]["optional-dependencies"]["test"]

    assert any(
        dependency.lower().startswith("opencv-python-headless")
        for dependency in test_dependencies
    )
