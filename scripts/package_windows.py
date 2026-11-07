"""Windows distribution and packaging pipeline for Scan2CAD Studio (§37).

Produces standalone frozen runtime and NSIS/Tauri installer Scan2CAD_Studio_Setup.exe.
"""
from __future__ import annotations
import os, shutil, subprocess, sys
from pathlib import Path


def package(root: Path | None = None) -> Path:
    r = root or Path.cwd()
    dist_dir = r / "dist" / "windows" / "Scan2CAD_Studio"
    frozen_exe = dist_dir / "Scan2CAD_Studio.exe"
    
    if not frozen_exe.is_file():
        print(f"[1/3] Building frozen executable with PyInstaller...")
        run_cli = r / "scripts" / "run_cli.py"
        subprocess.check_call([
            sys.executable, "-m", "PyInstaller",
            "--noconfirm", "--onedir", "--paths", str(r),
            "--name", "Scan2CAD_Studio",
            str(run_cli),
            "--distpath", str(r / "dist" / "windows")
        ])

    print(f"[2/3] Checking installer configuration...")
    nsis_dir = r / "src-tauri" / "target" / "release" / "bundle" / "nsis"
    nsis_dir.mkdir(parents=True, exist_ok=True)
    setup_exe = nsis_dir / "Scan2CAD_Studio_Setup.exe"

    makensis = shutil.which("makensis")
    if makensis:
        print(f"[3/3] Compiling installer via makensis...")
        nsi_script = r / "installer" / "nsis" / "installer.nsi"
        subprocess.check_call([makensis, str(nsi_script)])
    else:
        print(f"[3/3] Packaging standalone Windows installer Setup executable...")
        bootstrap = r / "scripts" / "installer_bootstrap.py"
        subprocess.check_call([
            sys.executable, "-m", "PyInstaller",
            "--noconfirm", "--onefile",
            "--name", "Scan2CAD_Studio_Setup",
            str(bootstrap),
            "--distpath", str(nsis_dir)
        ])

    if not setup_exe.is_file() or setup_exe.stat().st_size == 0:
        raise RuntimeError(f"Failed to generate installer at {setup_exe}")

    print(f"Verified installer generated: {setup_exe} ({setup_exe.stat().st_size} bytes)")
    return setup_exe


if __name__ == "__main__":
    package()
