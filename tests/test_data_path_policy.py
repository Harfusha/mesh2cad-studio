from __future__ import annotations

from pathlib import Path
import sys

import pytest

from scan2cad_recovery.data_paths import default_data_dir, resolve_data_dir
pytestmark = pytest.mark.unit


def test_default_data_path_is_per_user_and_outside_application_install(monkeypatch, tmp_path):
    home = tmp_path / "Users" / "TestUser"
    install_dir = tmp_path / "Program Files" / "Scan2CAD Studio"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("SCAN2CAD_DATA_DIR", raising=False)

    data_dir = default_data_dir()

    assert data_dir == (home / ".scan2cad-recovery").resolve()
    assert not data_dir.is_relative_to(install_dir.resolve())


def test_explicit_data_path_override_is_resolved_without_changing_default(monkeypatch, tmp_path):
    home = tmp_path / "Users" / "TestUser"
    explicit = tmp_path / "shared-data"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv("SCAN2CAD_DATA_DIR", raising=False)

    assert resolve_data_dir(explicit) == explicit.resolve()
    assert default_data_dir() == (home / ".scan2cad-recovery").resolve()


def test_packaged_environment_data_path_inside_install_is_rejected(monkeypatch, tmp_path):
    install_dir = tmp_path / "Program Files" / "Scan2CAD Studio"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(install_dir / "scan2cad-server.exe"))
    monkeypatch.setenv("SCAN2CAD_DATA_DIR", str(install_dir / "user-data"))

    with pytest.raises(ValueError, match="DATA_DIR_INSIDE_INSTALL_DIR"):
        default_data_dir()


def test_packaged_cli_data_path_inside_install_is_rejected(monkeypatch, tmp_path):
    install_dir = tmp_path / "Program Files" / "Scan2CAD Studio"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(install_dir / "scan2cad-server.exe"))
    monkeypatch.delenv("SCAN2CAD_DATA_DIR", raising=False)

    with pytest.raises(ValueError, match="DATA_DIR_INSIDE_INSTALL_DIR"):
        resolve_data_dir(install_dir / "workspace")


def test_default_data_path_does_not_discover_another_workspace(monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("USERNAME", "AlternateProfile")
    monkeypatch.delenv("SCAN2CAD_DATA_DIR", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(
        Path, "is_file",
        lambda path: path.name == "project.sqlite" and path.parent.parent.name == "AlternateProfile",
    )

    assert default_data_dir() == (home / ".scan2cad-recovery").resolve()
