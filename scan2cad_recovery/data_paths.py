"""Shared persistent data-directory resolution for Studio and MCP."""

from __future__ import annotations

import os
import sys
from pathlib import Path


DEFAULT_DATA_DIR_NAME = ".scan2cad-recovery"


def _ensure_outside_frozen_install(data_dir: Path) -> Path:
    """Reject packaged data paths that an application uninstall could remove."""
    if not getattr(sys, "frozen", False):
        return data_dir
    install_dir = Path(sys.executable).resolve().parent
    try:
        data_dir.relative_to(install_dir)
    except ValueError:
        return data_dir
    raise ValueError(
        "DATA_DIR_INSIDE_INSTALL_DIR: choose a persistent data path outside the application install."
    )


def default_data_dir() -> Path:
    """Return the single per-user default used by every Scan2CAD process."""
    configured = os.environ.get("SCAN2CAD_DATA_DIR")
    path = (
        Path(configured).expanduser()
        if configured
        else Path.home() / DEFAULT_DATA_DIR_NAME
    )
    return _ensure_outside_frozen_install(path.resolve())


def resolve_data_dir(value: str | Path | None = None) -> Path:
    """Resolve an explicit override, or use the shared per-user default."""
    if value is None:
        return default_data_dir()
    return _ensure_outside_frozen_install(Path(value).expanduser().resolve())
