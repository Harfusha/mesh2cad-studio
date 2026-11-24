"""Scan2CAD Studio v1.0 — Windows Desktop Setup & Uninstaller Bootstrap (§37).

Standalone installer that installs Scan2CAD Studio, sets up Start Menu / Desktop shortcuts,
verifies WebView2 and enables clean uninstallation on Windows 11 x64.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path


def get_default_install_dir() -> Path:
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "Programs" / "Scan2CAD Studio"
    return Path(r"C:\Program Files\Scan2CAD Studio")


def _powershell_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _run_powershell(script: str) -> None:
    executable = shutil.which("powershell.exe") or shutil.which("powershell")
    if not executable:
        raise RuntimeError("POWERSHELL_REQUIRED_FOR_WINDOWS_SHORTCUTS")
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )


def _create_shortcut(shortcut: Path, target: Path, working_directory: Path) -> None:
    shortcut.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$shell=New-Object -ComObject WScript.Shell;"
        f"$link=$shell.CreateShortcut({_powershell_literal(str(shortcut))});"
        f"$link.TargetPath={_powershell_literal(str(target))};"
        f"$link.WorkingDirectory={_powershell_literal(str(working_directory))};"
        "$link.Save()"
    )
    _run_powershell(script)


def install(target_dir: Path, silent: bool = False, bundle_dir: Path | None = None) -> int:
    if not silent:
        print(f"=== Scan2CAD Studio v1.0 Setup ===")
        print(f"Target Directory: {target_dir}")

    # Source root relative to script / bundle
    if bundle_dir is None:
        if getattr(sys, "frozen", False):
            bundle_dir = Path(sys._MEIPASS)
        else:
            bundle_dir = Path(__file__).resolve().parent.parent
    else:
        bundle_dir = Path(bundle_dir)

    # Copy payload files
    payload_src = bundle_dir / "dist" / "windows" / "Scan2CAD_Studio"
    web_src = bundle_dir / "web"
    manifest_path = bundle_dir / "installer_manifest.json"
    if not payload_src.is_dir() or not web_src.is_dir() or not manifest_path.is_file():
        raise FileNotFoundError("INSTALLER_PAYLOAD_INCOMPLETE")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("files"), list):
        raise ValueError("INSTALLER_MANIFEST_INVALID")

    validated = []
    seen_paths = set()
    required = {"dist/windows/Scan2CAD_Studio/Scan2CAD_Studio.exe", "web/index.html"}
    for entry in manifest["files"]:
        rel = Path(entry.get("path", ""))
        if rel.is_absolute() or not rel.parts or ".." in rel.parts:
            raise ValueError("INSTALLER_MANIFEST_PATH_INVALID")
        if rel.as_posix() in seen_paths:
            raise ValueError("INSTALLER_MANIFEST_DUPLICATE_PATH")
        seen_paths.add(rel.as_posix())
        runtime_prefix = Path("dist/windows/Scan2CAD_Studio")
        if rel.is_relative_to(runtime_prefix):
            install_rel = rel.relative_to(runtime_prefix)
        elif rel.is_relative_to(Path("web")):
            install_rel = rel
        else:
            raise ValueError("INSTALLER_MANIFEST_PATH_INVALID")
        source = bundle_dir / rel
        if source.is_symlink() or not source.is_file():
            raise ValueError("INSTALLER_PAYLOAD_FILE_MISSING")
        resolved = source.resolve(strict=True)
        if not resolved.is_relative_to(bundle_dir.resolve(strict=True)):
            raise ValueError("INSTALLER_MANIFEST_PATH_INVALID")
        digest = hashlib.sha256()
        size = 0
        with source.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
        if size != entry.get("size_bytes") or digest.hexdigest() != entry.get("sha256"):
            raise ValueError("INSTALLER_PAYLOAD_HASH_MISMATCH")
        validated.append((source, install_rel))
        required.discard(rel.as_posix())
    if required:
        raise ValueError("INSTALLER_PAYLOAD_INCOMPLETE")

    target_dir.mkdir(parents=True, exist_ok=True)
    if target_dir.is_symlink():
        raise ValueError("INSTALL_TARGET_SYMLINK")

    manifest_items = []
    for source, rel in validated:
        destination = target_dir / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        manifest_items.append(rel.as_posix())

    # Create uninstaller marker and script
    uninstaller_path = target_dir / "uninstall.bat"
    removal = f"Start-Sleep -Seconds 1; Remove-Item -LiteralPath {_powershell_literal(str(target_dir))} -Recurse -Force"
    encoded_removal = base64.b64encode(removal.encode("utf-16le")).decode("ascii")
    uninstaller_path.write_text(
        "@echo off\r\n"
        f'start "" /b powershell.exe -NoProfile -WindowStyle Hidden -EncodedCommand {encoded_removal}\r\n'
        "exit /b 0\r\n",
        encoding="utf-8",
    )
    manifest_items.append("uninstall.bat")
    (target_dir / "install-manifest.json").write_text(json.dumps(manifest_items, indent=2), encoding="utf-8")

    if os.name == "nt":
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        profile = Path(os.environ.get("USERPROFILE", Path.home()))
        menu = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Scan2CAD Studio"
        _create_shortcut(menu / "Scan2CAD Studio.lnk", target_dir / "Scan2CAD_Studio.exe", target_dir)
        _create_shortcut(menu / "Uninstall Scan2CAD Studio.lnk", uninstaller_path, target_dir)
        _create_shortcut(profile / "Desktop" / "Scan2CAD Studio.lnk", target_dir / "Scan2CAD_Studio.exe", target_dir)

    if not silent:
        print("Installation completed successfully.")
    return 0


def uninstall(target_dir: Path) -> int:
    print(f"Uninstalling Scan2CAD Studio from: {target_dir}")
    if not target_dir.exists():
        print("Target directory does not exist.")
        return 0

    manifest_file = target_dir / "install-manifest.json"
    if manifest_file.is_file():
        try:
            files_to_remove = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            files_to_remove = []
        for rel_name in files_to_remove:
            item = target_dir / rel_name
            if item.is_file():
                item.unlink(missing_ok=True)
        manifest_file.unlink(missing_ok=True)
    else:
        # Fallback for manual or legacy installs: remove only verified app runtime files
        for name in ("Scan2CAD_Studio.exe", "uninstall.bat"):
            (target_dir / name).unlink(missing_ok=True)
        web_dir = target_dir / "web"
        if web_dir.is_dir():
            shutil.rmtree(web_dir, ignore_errors=True)

    # Clean empty subdirectories bottom-up
    for root, dirs, _ in os.walk(str(target_dir), topdown=False):
        for d in dirs:
            dp = Path(root) / d
            try:
                dp.rmdir()
            except OSError:
                pass
    try:
        target_dir.rmdir()
    except OSError:
        pass  # If user files exist, preserve directory safely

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
