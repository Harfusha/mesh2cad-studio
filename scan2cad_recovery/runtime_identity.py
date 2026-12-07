"""Small, non-secret identity record for the loaded Scan2CAD MCP module."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


def _build_metadata() -> dict[str, Any]:
    frozen_root = getattr(sys, "_MEIPASS", None)
    roots = [Path(frozen_root)] if isinstance(frozen_root, str) else []
    roots.append(Path(sys.prefix) / "share" / "scan2cad")
    module_path = Path(__file__).resolve()
    roots.extend((module_path.parent, module_path.parent.parent))
    for root in roots:
        if not str(root):
            continue
        try:
            value = json.loads((root / "scan2cad-build-metadata.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(value, dict) and value.get("schema_version") == 1:
            return value
    return {}


def runtime_identity(
    module_source: Path, *, build_id: str | None = None
) -> dict[str, str | bool | None]:
    """Return comparable build/source identity without exposing local paths or tokens."""
    metadata = _build_metadata()
    if build_id is None:
        build_id = os.environ.get("SCAN2CAD_BUILD_ID") or metadata.get("build_sha")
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
        "product_version": metadata.get("product_version", "1.0.0"),
        "engine_version": metadata.get("engine_version", "0.6.0"),
        "source_dirty": metadata.get("source_dirty"),
        "geometry_core_sha256": metadata.get("geometry_core_sha256"),
        "adaptive_pipeline_sha256": metadata.get("adaptive_pipeline_sha256"),
        "source_sha256": source_digest,
    }
