"""3D Print Slicer Launcher & Direct Slicer Dispatch Engine.

Enables one-click opening of reconstructed models (STEP, 3MF, STL) in standard slicers:
- Bambu Studio (bambustudio:// URI scheme or desktop executable)
- PrusaSlicer (prusa-slicer CLI or desktop shortcut)
- OrcaSlicer (orcaslicer:// URI scheme or desktop executable)
- UltiMaker Cura (cura CLI or desktop executable)
Cross-platform support for Windows, Linux, and macOS.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


class SlicerIntegrationError(ValueError):
    """Raised when slicer dispatch or detection fails."""

    pass


SUPPORTED_SLICERS = ("bambu", "prusa", "orca", "cura")


def find_slicer_executable(slicer_name: str) -> Path | None:
    """Discovers installed slicer executable across Windows, Linux, and macOS."""
    name = slicer_name.lower().strip()
    if name not in SUPPORTED_SLICERS:
        raise SlicerIntegrationError(
            f"Unsupported slicer: {slicer_name}. Must be one of {SUPPORTED_SLICERS}"
        )

    # Check system PATH first
    cli_names = {
        "bambu": ["bambu-studio", "bambustudio", "BambuStudio"],
        "prusa": ["prusa-slicer", "prusa-slicer-console", "PrusaSlicer"],
        "orca": ["orca-slicer", "orcaslicer", "OrcaSlicer"],
        "cura": ["cura", "UltiMaker-Cura"],
    }
    for alias in cli_names.get(name, []):
        found = shutil.which(alias)
        if found:
            return Path(found)

    # Operating system specific default install directories
    if sys.platform == "win32":
        prog_files = [
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local"),
        ]
        candidates = {
            "bambu": [
                r"Bambu Studio\bambu-studio.exe",
                r"Programs\Bambu Studio\bambu-studio.exe",
            ],
            "prusa": [
                r"Prusa3D\PrusaSlicer\prusa-slicer.exe",
                r"Prusa3D\PrusaSlicer\prusa-slicer-console.exe",
            ],
            "orca": [
                r"OrcaSlicer\orca-slicer.exe",
                r"Orca Slicer\orca-slicer.exe",
                r"Programs\OrcaSlicer\orca-slicer.exe",
            ],
            "cura": [
                r"UltiMaker Cura 5\UltiMaker-Cura.exe",
                r"Ultimaker Cura\Cura.exe",
            ],
        }
        for base in prog_files:
            if not base:
                continue
            base_path = Path(base)
            for rel in candidates.get(name, []):
                p = base_path / rel
                if p.is_file():
                    return p

    elif sys.platform == "darwin":  # macOS
        app_candidates = {
            "bambu": [Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")],
            "prusa": [Path("/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer")],
            "orca": [Path("/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer")],
            "cura": [Path("/Applications/UltiMaker Cura.app/Contents/MacOS/Cura")],
        }
        for p in app_candidates.get(name, []):
            if p.is_file():
                return p

    else:  # Linux
        linux_candidates = {
            "bambu": [
                Path("/usr/bin/bambu-studio"),
                Path("/usr/local/bin/bambu-studio"),
            ],
            "prusa": [
                Path("/usr/bin/prusa-slicer"),
                Path("/usr/local/bin/prusa-slicer"),
            ],
            "orca": [Path("/usr/bin/orca-slicer"), Path("/usr/local/bin/orca-slicer")],
            "cura": [Path("/usr/bin/cura"), Path("/usr/local/bin/cura")],
        }
        for p in linux_candidates.get(name, []):
            if p.is_file():
                return p

    return None


def open_in_slicer(
    model_path: Path | str,
    slicer_name: str = "bambu",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Launches the external 3D slicer with the specified model file."""
    p = Path(model_path).resolve()
    if not p.is_file():
        raise SlicerIntegrationError(f"Model file does not exist: {p}")

    slicer = slicer_name.lower().strip()
    if slicer not in SUPPORTED_SLICERS:
        raise SlicerIntegrationError(f"Unsupported slicer: {slicer}")

    exe = find_slicer_executable(slicer)
    cmd: list[str] = []
    protocol_uri: str | None = None

    if exe is not None:
        cmd = [str(exe), str(p)]
    else:
        # Fallback to URI scheme or system default handler
        if slicer == "bambu":
            protocol_uri = f"bambustudio://open?file={p.as_uri()}"
        elif slicer == "orca":
            protocol_uri = f"orcaslicer://open?file={p.as_uri()}"
        else:
            protocol_uri = None

    if not dry_run:
        if exe is not None:
            subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True if sys.platform != "win32" else False,
            )
        elif protocol_uri is not None and sys.platform == "win32":
            os.startfile(protocol_uri)  # type: ignore[attr-defined]
        elif sys.platform == "win32":
            os.startfile(str(p))  # type: ignore[attr-defined]

    return {
        "status": "DISPATCHED" if not dry_run else "DRY_RUN",
        "slicer": slicer,
        "executable_found": exe is not None,
        "executable_path": str(exe) if exe else None,
        "protocol_uri": protocol_uri,
        "command": cmd if exe else [],
        "model_file": str(p),
    }
