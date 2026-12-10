from pathlib import Path
import sys

import pytest

from scan2cad_recovery.worker_environment import sanitized_worker_environment

pytestmark = pytest.mark.unit


def test_sanitized_worker_environment_preserves_user_site_without_leaking_secrets(tmp_path: Path) -> None:
    source = {
        "PATH": "C:/Windows/System32",
        "APPDATA": str(tmp_path / "Roaming"),
        "PYTHONPATH": "attacker-controlled-module-path",
        "SCAN2CAD_API_TOKEN": "must-not-leak",
    }

    env = sanitized_worker_environment(source)

    assert env["APPDATA"] == source["APPDATA"]
    assert env["PYTHONPATH"] == "."
    assert "SCAN2CAD_API_TOKEN" not in env
    assert env["PATH"] == source["PATH"]


def test_pyinstaller_workers_reuse_the_parent_extraction_without_inheriting_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = {
        "_PYI_ARCHIVE_FILE": "scan2cad-server.exe",
        "_PYI_APPLICATION_HOME_DIR": "extracted-runtime",
        "_PYI_PARENT_PROCESS_LEVEL": "1",
    }
    incoming = {
        **context,
        "SCAN2CAD_SESSION_TOKEN": "secret",
        "PYINSTALLER_RESET_ENVIRONMENT": "1",
    }
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert sanitized_worker_environment(incoming) == {"PYTHONPATH": "."}

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", "extracted-runtime", raising=False)
    assert sanitized_worker_environment(incoming) == {**context, "PYTHONPATH": "."}
