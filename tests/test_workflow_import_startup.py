"""Keep lightweight adaptive workflow endpoints free of geometry imports."""

from __future__ import annotations

import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit


def test_workflow_service_import_defers_geometry_pipeline() -> None:
    code = (
        "import sys; "
        "import scan2cad_recovery.adaptive.workflow_service; "
        "assert 'trimesh' not in sys.modules; "
        "assert 'scan2cad_recovery.adaptive.pipeline' not in sys.modules"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
