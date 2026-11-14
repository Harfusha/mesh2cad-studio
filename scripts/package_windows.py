"""Legacy standalone bootstrap-payload helper; not the §37 release entrypoint.

The supported desktop release path is scripts/build_windows_dist.ps1 (Tauri 1
with a bundled Python sidecar). This module remains for isolated bootstrap tests.
"""
from __future__ import annotations
import hashlib, json, os, shutil, subprocess, sys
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
        manifest = write_payload_manifest(r, r / "dist" / "windows" / "installer_manifest.json")
        subprocess.check_call(_installer_pyinstaller_command(r, nsis_dir, manifest))

    if not setup_exe.is_file() or setup_exe.stat().st_size == 0:
        raise RuntimeError(f"Failed to generate installer at {setup_exe}")

    print(f"Verified installer generated: {setup_exe} ({setup_exe.stat().st_size} bytes)")
    return setup_exe


def write_payload_manifest(root: Path, manifest_path: Path) -> Path:
    """Write hashes for the runtime and UI that the bootstrap installer must copy."""
    runtime = root / "dist" / "windows" / "Scan2CAD_Studio"
    web = root / "web"
    required = (runtime / "Scan2CAD_Studio.exe", web / "index.html")
    if not runtime.is_dir() or not web.is_dir() or any(not item.is_file() for item in required):
        raise RuntimeError("INSTALLER_PAYLOAD_INCOMPLETE")

    files = []
    for source in sorted((*runtime.rglob("*"), *web.rglob("*"))):
        if source.is_symlink():
            raise RuntimeError("INSTALLER_PAYLOAD_SYMLINK")
        if not source.is_file():
            continue
        digest = hashlib.sha256()
        with source.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        files.append({
            "path": source.relative_to(root).as_posix(),
            "size_bytes": source.stat().st_size,
            "sha256": digest.hexdigest(),
        })
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({"schema_version": 1, "files": files}, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def _installer_pyinstaller_command(root: Path, dist_dir: Path, manifest_path: Path | None = None) -> list[str]:
    """Bundle the complete onedir runtime and web UI into the one-file installer."""
    runtime = root / "dist" / "windows" / "Scan2CAD_Studio"
    web = root / "web"
    manifest_path = manifest_path or root / "dist" / "windows" / "installer_manifest.json"
    separator = os.pathsep
    return [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
        "--name", "Scan2CAD_Studio_Setup",
        "--add-data", f"{runtime}{separator}dist/windows/Scan2CAD_Studio",
        "--add-data", f"{web}{separator}web",
        "--add-data", f"{manifest_path}{separator}installer_manifest.json",
        str(root / "scripts" / "installer_bootstrap.py"),
        "--distpath", str(dist_dir),
    ]


if __name__ == "__main__":
    package()
