"""Verification of Windows standalone frozen executable and packaging artifacts (§37)."""
from __future__ import annotations
import hashlib
import json
import os
import zipfile
from pathlib import Path
import pytest
pytestmark = [pytest.mark.e2e, pytest.mark.slow, pytest.mark.distribution]

from scan2cad_recovery.release_manifest import get_cargo_target_dir, get_installer_bundle_dir


def test_windows_distribution_artifacts_present():
    root = Path(__file__).resolve().parent.parent
    dist_dir = root / "dist" / "windows"
    wheel = list(dist_dir.glob("*.whl"))
    assert len(wheel) >= 1, "Python distribution wheel must be built in dist/windows"
    manifest = get_installer_bundle_dir(root) / "installer-release-manifest.json"
    assert manifest.is_file(), "Build the supported Tauri installer before distribution checks"


def test_wheel_contains_studio_assets_and_native_geometry():
    root = Path(__file__).resolve().parent.parent
    explicit_wheel = os.environ.get("SCAN2CAD_WHEEL_PATH")
    wheels = [Path(explicit_wheel)] if explicit_wheel else sorted((root / "dist" / "windows").glob("*.whl"))
    assert wheels, "Build the release wheel in dist/windows before distribution tests"
    with zipfile.ZipFile(wheels[-1]) as wheel:
        entries = set(wheel.namelist())
        metadata = next(name for name in entries if name.endswith(".dist-info/WHEEL"))
        assert "Tag: py3-none-win_amd64" in wheel.read(metadata).decode("utf-8")
    assert wheels[-1].name.endswith("-py3-none-win_amd64.whl")
    assert any(name.endswith(".data/data/share/scan2cad/web/index.html") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/dist/app.js") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/dist/app/layout.mjs") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/dist/app/i18n.mjs") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/dist/app/locales/messages.js") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/dist/app/multiscan-review.mjs") for name in entries)
    assert not any(name.endswith("/web/multiscan-review.js") for name in entries)
    assert not any(
        name.endswith(("/services/cad_service.py", "/services/metrology_service.py", "/services/scan_service.py"))
        for name in entries
    )
    assert any(name.endswith(".data/data/share/scan2cad/scan2cad-build-metadata.json") for name in entries)
    assert any(name.endswith("scan2cad_recovery/scan2cad_geometry_core.dll") for name in entries)


def test_supported_installer_manifest_matches_built_artifacts():
    root = Path(__file__).resolve().parent.parent
    bundle = get_installer_bundle_dir(root)
    manifest = json.loads((bundle / "installer-release-manifest.json").read_text(encoding="utf-8"))
    installer = bundle / manifest["installer"]["file"]
    assert installer.is_file()
    assert installer.stat().st_size == manifest["installer"]["size_bytes"]
    with installer.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == manifest["installer"]["sha256"]
    sbom = bundle / manifest["sbom"]["file"]
    assert sbom.is_file()
    assert hashlib.sha256(sbom.read_bytes()).hexdigest() == manifest["sbom"]["sha256"]

    sidecar_manifest = get_cargo_target_dir(root) / "release" / "sidecar-manifest.json"
    sidecar_record = json.loads(sidecar_manifest.read_text(encoding="utf-8"))["sidecar"]
    sidecar = next((root / "src-tauri" / "binaries").glob("scan2cad-server-*.exe"))
    assert manifest["sidecar"] == sidecar_record, "Installer manifest must match the packaged sidecar"
    assert sidecar.stat().st_size == sidecar_record["size_bytes"]
    with sidecar.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == sidecar_record["sha256"]
