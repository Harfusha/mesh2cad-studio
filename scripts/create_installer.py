"""Build self-contained Windows installer Scan2CAD_Studio_Setup.exe (§37)."""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

def build_installer():
    root = Path(__file__).resolve().parent.parent
    src_app = root / "dist" / "windows" / "Scan2CAD_Studio"
    if not src_app.is_dir():
        raise RuntimeError(f"Application directory not found: {src_app}. Run build_windows_dist.ps1 first.")

    out_bundle_dir = root / "src-tauri" / "target" / "release" / "bundle" / "nsis"
    out_bundle_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = root / "build" / "installer_temp"
    if temp_dir.exists():
        shutil.rmtree(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)

    # 1. Package application files into payload.zip
    payload_zip = temp_dir / "app_payload.zip"
    print(f"[1/3] Packing application into {payload_zip.name}...")
    with zipfile.ZipFile(payload_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in src_app.rglob("*"):
            if f.is_file():
                rel_path = f.relative_to(src_app)
                zf.write(f, rel_path)
    print(f"Packed payload size: {payload_zip.stat().st_size / (1024*1024):.2f} MB")

    # 2. Generate installer script
    installer_script = temp_dir / "installer_main.py"
    installer_code = '''"""Scan2CAD Studio Windows Installer / Uninstaller (§37.2 & §37.6)."""
from __future__ import annotations
import argparse
import os
import shutil
import sys
import zipfile
from pathlib import Path

APP_NAME = "Scan2CAD Studio"

def get_default_install_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Programs" / "Scan2CAD Studio"
    return Path.home() / "AppData" / "Local" / "Programs" / "Scan2CAD Studio"

def main():
    p = argparse.ArgumentParser(description=f"{APP_NAME} Windows Setup")
    p.add_argument("--install-dir", type=Path, default=None, help="Target installation directory")
    p.add_argument("--silent", action="store_true", help="Silent noninteractive installation")
    p.add_argument("--uninstall", action="store_true", help="Uninstall application")
    args = p.parse_args()

    target_dir = args.install_dir or get_default_install_dir()

    if args.uninstall:
        print(f"Uninstalling {APP_NAME} from {target_dir}...")
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
            print("Uninstallation complete.")
            return 0
        else:
            print("Target directory does not exist. Nothing to uninstall.")
            return 0

    print(f"=== {APP_NAME} Windows Installer ===")
    print(f"Destination: {target_dir}")
    target_dir.mkdir(parents=True, exist_ok=True)

    payload_path = Path(__file__).parent / "app_payload.zip"
    if not payload_path.is_file():
        # Look in pyinstaller sys._MEIPASS
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            payload_path = Path(meipass) / "app_payload.zip"

    if not payload_path.is_file():
        print(f"Error: Installation payload not found at {payload_path}", file=sys.stderr)
        return 1

    print("Extracting application files...")
    with zipfile.ZipFile(payload_path, "r") as zf:
        zf.extractall(target_dir)

    # Write uninstaller script in target directory
    uninstaller_path = target_dir / "uninstall.bat"
    uninstaller_path.write_text(f'@echo off\\necho Uninstalling {APP_NAME}...\\nrmdir /s /q "{target_dir}"\\necho Uninstalled.\\n', encoding="utf-8")

    exe_path = target_dir / "Scan2CAD_Studio.exe"
    if exe_path.is_file():
        print(f"Successfully installed! Application executable: {exe_path}")
        return 0
    else:
        print("Warning: Executable not found after extraction.", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
'''
    installer_script.write_text(installer_code, encoding="utf-8")

    # 3. Compile installer with PyInstaller
    print(f"[2/3] Compiling standalone setup executable...")
    pyinstaller_exe = Path(sys.executable).parent / "pyinstaller.exe"
    cmd = [
        str(pyinstaller_exe),
        "--noconfirm",
        "--onefile",
        "--name", "Scan2CAD_Studio_Setup",
        "--add-data", f"{payload_zip};.",
        "--distpath", str(out_bundle_dir),
        str(installer_script)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr, file=sys.stderr)
        raise RuntimeError("Failed to build installer executable with PyInstaller")

    out_exe = out_bundle_dir / "Scan2CAD_Studio_Setup.exe"
    print(f"[3/3] Installer successfully created: {out_exe} ({out_exe.stat().st_size / (1024*1024):.2f} MB)")
    return out_exe

if __name__ == "__main__":
    build_installer()
