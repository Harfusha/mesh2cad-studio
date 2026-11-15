from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from generate_dependency_manifest import build_manifest


def test_manifest_reports_current_tauri_v1_sidecar_strategy(tmp_path: Path) -> None:
    (tmp_path / "src-tauri").mkdir()
    (tmp_path / "src-tauri" / "Cargo.lock").write_text(
        'version = 3\n\n[[package]]\nname = "tauri"\nversion = "1.8.3"\n',
        encoding="utf-8",
    )

    build_manifest(tmp_path)

    manifest = json.loads(
        (tmp_path / "docs" / "DEPENDENCY_MANIFEST.json").read_text(encoding="utf-8")
    )
    tauri = next(item for item in manifest["dependencies"] if item["package"] == "tauri")
    assert tauri["name"] == "Tauri 1.x"
    assert tauri["version"] == "1.8.3 (Cargo.lock)"
    assert "bundled Python sidecar" in tauri["notes"]
    assert "Tauri 2" not in tauri["name"]
