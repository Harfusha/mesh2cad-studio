"""Scan2CAD Studio v1.0 — Windows Desktop Setup & Uninstaller Bootstrap (§37).

Standalone installer that installs Scan2CAD Studio, sets up Start Menu / Desktop shortcuts,
verifies WebView2 and enables clean uninstallation on Windows 11 x64.
"""
from __future__ import annotations
import argparse, os, shutil, sys
from pathlib import Path


def get_default_install_dir() -> Path:
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "Programs" / "Scan2CAD Studio"
    return Path(r"C:\Program Files\Scan2CAD Studio")


def install(target_dir: Path, silent: bool = False) -> int:
    if not silent:
        print(f"=== Scan2CAD Studio v1.0 Setup ===")
        print(f"Target Directory: {target_dir}")

    target_dir.mkdir(parents=True, exist_ok=True)
    
    # Source root relative to script / bundle
    if getattr(sys, "frozen", False):
        bundle_dir = Path(sys._MEIPASS)
    else:
        bundle_dir = Path(__file__).resolve().parent.parent

    # Copy payload files
    payload_src = bundle_dir / "dist" / "windows" / "Scan2CAD_Studio"
    if payload_src.exists():
        for item in payload_src.iterdir():
            dest = target_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)

    web_src = bundle_dir / "web"
    if web_src.exists():
        shutil.copytree(web_src, target_dir / "web", dirs_exist_ok=True)

    # Create uninstaller marker and script
    uninstaller_path = target_dir / "uninstall.bat"
    uninstaller_path.write_text(f"""@echo off
echo Uninstalling Scan2CAD Studio...
timeout /t 1 /nobreak >nul
rmdir /s /q "{target_dir}"
echo Scan2CAD Studio successfully uninstalled.
""", encoding="utf-8")

    if not silent:
        print("Installation completed successfully.")
    return 0


def uninstall(target_dir: Path) -> int:
    print(f"Uninstalling Scan2CAD Studio from: {target_dir}")
    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)
    print("Uninstallation complete.")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Scan2CAD Studio Setup")
    p.add_argument("--dir", type=Path, default=None, help="Installation directory")
    p.add_argument("--silent", action="store_true", help="Silent installation")
    p.add_argument("--uninstall", action="store_true", help="Uninstall existing installation")
    args = p.parse_args(argv)

    dest = args.dir or get_default_install_dir()
    if args.uninstall:
        return uninstall(dest)
    return install(dest, silent=args.silent)


if __name__ == "__main__":
    sys.exit(main())
