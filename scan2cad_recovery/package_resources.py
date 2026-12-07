"""Locate Studio assets in source, frozen, and installed package layouts."""

from __future__ import annotations

from pathlib import Path


def _complete_web_root(path: Path) -> Path | None:
    try:
        root = path.resolve(strict=True)
    except OSError:
        return None
    if (
        root.is_dir()
        and (root / "index.html").is_file()
        and (root / "dist" / "app.js").is_file()
    ):
        return root
    return None


def resolve_studio_web_root(
    repo_root: Path,
    package_root: Path,
    prefix: Path,
    frozen_root: Path | None,
) -> Path:
    """Return the first complete Studio asset directory for this runtime."""
    candidates = []
    if frozen_root is not None:
        candidates.append(frozen_root / "web")
    candidates.extend((repo_root / "web", prefix / "share" / "scan2cad" / "web"))
    for candidate in candidates:
        resolved = _complete_web_root(candidate)
        if resolved is not None:
            return resolved
    raise FileNotFoundError("STUDIO_ASSETS_NOT_FOUND")
