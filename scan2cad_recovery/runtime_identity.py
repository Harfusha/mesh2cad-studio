"""Small, non-secret identity record for the loaded Scan2CAD MCP module."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path


def runtime_identity(
    module_source: Path, *, build_id: str | None = None
) -> dict[str, str | None]:
    """Return comparable build/source identity without exposing local paths or tokens."""
    if build_id is None:
        build_id = os.environ.get("SCAN2CAD_BUILD_ID")
    normalized_build_id = build_id.strip() if isinstance(build_id, str) else ""
    try:
        source_digest = hashlib.sha256(module_source.read_bytes()).hexdigest()
    except OSError:
        source_digest = None
    return {
        "status": "OK",
        "server": "scan2cad-studio",
        "protocol_version": "scan2cad.mcp.v1",
        "build_id": normalized_build_id or None,
        "source_sha256": source_digest,
    }
