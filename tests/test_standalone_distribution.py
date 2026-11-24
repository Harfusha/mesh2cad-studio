"""Verification of Windows standalone frozen executable and packaging artifacts (§37)."""
from __future__ import annotations
import hashlib
import json
import os
import subprocess
import zipfile
from pathlib import Path
import pytest
pytestmark = [pytest.mark.e2e, pytest.mark.slow, pytest.mark.distribution]


def test_windows_distribution_artifacts_present():
    root = Path(__file__).resolve().parent.parent
    dist_dir = root / "dist" / "windows"
    wheel = list(dist_dir.glob("*.whl"))
    assert len(wheel) >= 1, "Python distribution wheel must be built in dist/windows"
    
    exe = dist_dir / "Scan2CAD_Studio" / "Scan2CAD_Studio.exe"
    assert exe.is_file(), "Scan2CAD_Studio.exe must exist in dist/windows/Scan2CAD_Studio/"


def test_wheel_contains_studio_assets_and_native_geometry():
    root = Path(__file__).resolve().parent.parent
    explicit_wheel = os.environ.get("SCAN2CAD_WHEEL_PATH")
    wheels = [Path(explicit_wheel)] if explicit_wheel else sorted((root / "dist" / "windows").glob("*.whl"))
    assert wheels, "Build the release wheel in dist/windows before distribution tests"
    with zipfile.ZipFile(wheels[-1]) as wheel:
        entries = set(wheel.namelist())
    assert any(name.endswith(".data/data/share/scan2cad/web/index.html") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/app.js") for name in entries)
    assert any(name.endswith(".data/data/share/scan2cad/web/app/layout.mjs") for name in entries)
    assert any(name.endswith("scan2cad_recovery/scan2cad_geometry_core.dll") for name in entries)


def test_standalone_executable_execution(tmp_path):
    root = Path(__file__).resolve().parent.parent
    exe = root / "dist" / "windows" / "Scan2CAD_Studio" / "Scan2CAD_Studio.exe"
    if not exe.is_file():
        pytest.skip("Standalone executable not built in this environment")

    # 1. Test --help
    res_help = subprocess.run([str(exe), "--help"], capture_output=True, text=True, timeout=15)
    assert res_help.returncode == 0
    assert "scan2cad-recovery reconstruct" in res_help.stdout or "usage:" in res_help.stdout

    # 2. Test actual reconstruction run
    input_ply = root / "fixtures" / "synthetic_four_hole_plate.ply"
    out_dir = tmp_path / "exe_out"
    cmd = [
        str(exe),
        str(input_ply),
        "--output", str(out_dir),
        "--scale-mm-per-source-unit", "1",
        "--reference-id", "test-independent-mm",
        "--confirm-scale",
        "--confirm-cad"
    ]
    res_run = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert res_run.returncode == 0, f"Executable failed: {res_run.stderr}\n{res_run.stdout}"
    
    # 3. Verify generated artifacts
    step_file = out_dir / "model.step"
    stl_file = out_dir / "model.stl"
    assert step_file.is_file() and step_file.stat().st_size > 1000
    assert stl_file.is_file() and stl_file.stat().st_size > 1000


def test_setup_installer_executable():
    root = Path(__file__).resolve().parent.parent
    installer = root / "src-tauri" / "target" / "release" / "bundle" / "nsis" / "Scan2CAD_Studio_Setup.exe"
    assert installer.is_file(), "Scan2CAD_Studio_Setup.exe must exist in src-tauri bundle dir"
    res = subprocess.run([str(installer), "--help"], capture_output=True, text=True, timeout=15)
    assert res.returncode == 0
    assert "Scan2CAD Studio Setup" in res.stdout or "--help" in res.stdout
