from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.generate_build_metadata import generate

pytestmark = pytest.mark.unit


def test_build_metadata_without_git_keeps_identity_unverified(tmp_path: Path) -> None:
    adaptive = tmp_path / "scan2cad_recovery" / "adaptive"
    adaptive.mkdir(parents=True)
    (adaptive / "pipeline.py").write_bytes(b"value = 1\n")
    output = tmp_path / "out" / "scan2cad-build-metadata.json"

    metadata = generate(tmp_path, output)

    assert json.loads(output.read_text(encoding="utf-8")) == metadata
    assert metadata["build_sha"] is None
    assert metadata["source_dirty"] is True
    assert metadata["geometry_core_sha256"] is None
    assert metadata["adaptive_pipeline_sha256"] == hashlib.sha256(
        b"adaptive/pipeline.py:"
        + hashlib.sha256(b"value = 1\n").hexdigest().encode("ascii")
        + b"\ngeometry_core_sha256:unavailable"
    ).hexdigest()


def test_windows_release_binds_geometry_before_packaging() -> None:
    root = Path(__file__).resolve().parents[1]
    build_script = (root / "scripts" / "build_windows_dist.ps1").read_text(encoding="utf-8")
    metadata_call = build_script.index(
        "--geometry-runtime $geometryDll"
    )
    hash_binding = build_script.index(
        "$buildMetadata.geometry_core_sha256 -ne $geometrySourceHash"
    )
    package_geometry = build_script.index(
        "$env:SCAN2CAD_BUILD_GEOMETRY_DLL = $geometryDll"
    )
    root_metadata_guard = build_script.index(
        'if (Test-Path -LiteralPath $rootBuildMetadataPath) { throw "Refusing to overwrite existing build metadata:'
    )

    assert metadata_call < hash_binding < root_metadata_guard < package_geometry
    assert package_geometry < build_script.index("-m build --no-isolation --wheel")
    assert package_geometry < build_script.index("-m PyInstaller")
    assert "Copy-Item -LiteralPath $geometryDll" not in build_script
    assert 'git", "status", "--porcelain' in (
        root / "scripts" / "generate_build_metadata.py"
    ).read_text(encoding="utf-8")
