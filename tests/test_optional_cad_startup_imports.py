from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("failed_import", ("cadquery", "OCP.BRep"))
def test_api_starts_without_optional_cad_native_library(
    failed_import: str, tmp_path: Path
) -> None:
    script = r"""
import builtins
import os
from pathlib import Path

from fastapi.testclient import TestClient

failed_import = os.environ["SCAN2CAD_FAIL_IMPORT"]
real_import = builtins.__import__
def injected_import(name, globals=None, locals=None, fromlist=(), level=0):
    is_target_import = name == failed_import
    is_direct_ocp_import = (
        failed_import == "OCP.BRep"
        and globals is not None
        and globals.get("__name__") == "scan2cad_recovery.general_reconstruction"
    )
    if is_target_import and (failed_import != "OCP.BRep" or is_direct_ocp_import):
        raise OSError("injected optional native library load failure")
    return real_import(name, globals, locals, fromlist, level)
builtins.__import__ = injected_import

from scan2cad_recovery.api import create_app

token = "optional-cad-startup-test-token-1234567890"
with TestClient(
    create_app(Path(os.environ["SCAN2CAD_TEST_WORKSPACE"]), token),
    base_url="http://127.0.0.1",
) as client:
    response = client.get("/api/v1/version", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    capabilities = response.json()["capabilities"]
    assert capabilities["cad_reconstruction"] is False, capabilities
    assert capabilities["smart_reconstruction"] is False, capabilities
    assert capabilities["smart_gpu_reconstruction"] is False, capabilities
"""
    environment = os.environ.copy()
    environment["SCAN2CAD_FAIL_IMPORT"] = failed_import
    environment["SCAN2CAD_TEST_WORKSPACE"] = str(tmp_path / "workspace")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
