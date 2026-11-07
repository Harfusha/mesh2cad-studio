"""Unit and integration tests for Windows desktop shell and NSIS packaging (§37)."""
from __future__ import annotations
import json
from pathlib import Path
import pytest
from conftest import ROOT


def test_nsis_script_configuration():
    nsi = ROOT / "installer" / "nsis" / "installer.nsi"
    assert nsi.is_file()
    content = nsi.read_text(encoding="utf-8")
    assert '!define PRODUCT_NAME "Scan2CAD Studio"' in content
    assert '!define PRODUCT_VERSION "1.0.0"' in content
    assert "Section Uninstall" in content


def test_tauri_configuration():
    tauri_conf = ROOT / "src-tauri" / "tauri.conf.json"
    cargo_toml = ROOT / "src-tauri" / "Cargo.toml"
    assert tauri_conf.is_file()
    assert cargo_toml.is_file()

    data = json.loads(tauri_conf.read_text(encoding="utf-8"))
    assert data["package"]["productName"] == "Scan2CAD Studio"
    assert "nsis" in data["tauri"]["bundle"]["targets"]


def test_frozen_and_setup_executables():
    frozen_exe = ROOT / "dist" / "windows" / "Scan2CAD_Studio" / "Scan2CAD_Studio.exe"
    setup_exe = ROOT / "src-tauri" / "target" / "release" / "bundle" / "nsis" / "Scan2CAD_Studio_Setup.exe"

    assert frozen_exe.is_file(), "Frozen executable must exist in dist/windows"
    assert setup_exe.is_file(), "Setup installer must exist in src-tauri bundle"

    # Verify PE MZ headers
    with frozen_exe.open("rb") as f:
        assert f.read(2) == b"MZ"
    with setup_exe.open("rb") as f:
        assert f.read(2) == b"MZ"


def test_installer_bootstrap_roundtrip(tmp_path):
    from scripts.installer_bootstrap import install, uninstall
    target = tmp_path / "installed_app"
    res = install(target, silent=True)
    assert res == 0
    assert (target / "uninstall.bat").is_file()

    un_res = uninstall(target)
    assert un_res == 0
    assert not target.exists()
