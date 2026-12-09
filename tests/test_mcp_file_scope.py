from scan2cad_recovery import mcp_server
from pathlib import Path

import pytest
pytestmark = pytest.mark.unit


def test_scan_import_refuses_paths_outside_configured_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path / "workspace")
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    monkeypatch.delenv("SCAN2CAD_ALLOWED_FILE_ROOTS", raising=False)
    outside = tmp_path / "outside.ply"
    outside.write_bytes(b"ply\n")

    assert mcp_server.scan_import(str(outside)) == {
        "status": "REFUSED",
        "error": "UNAPPROVED_LOCAL_PATH",
    }
