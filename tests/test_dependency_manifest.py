from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from generate_dependency_manifest import build_manifest


def _repository(tmp_path: Path, *, omit_uv: str | None = None) -> Path:
    (tmp_path / "src-tauri").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        """[build-system]
requires = ["setuptools>=84"]
[project]
name = "scan2cad-recovery-module"
version = "0.6.0"
requires-python = ">=3.11"
dependencies = ["cadquery>=2.4", "NumPy>=1.24", "Pillow>=10", "pywinpty==3.1.2; sys_platform == 'win32'"]
[project.optional-dependencies]
gpu = ["torch==2.13.0+cu130"]
test = ["pytest>=8"]
quality = ["ruff==0.17.5"]
release = ["setuptools>=84"]
[tool.uv]
required-version = "==0.11.30"
environments = ["sys_platform == 'win32' and platform_machine == 'AMD64' and python_version == '3.11'"]
""",
        encoding="utf-8",
    )
    versions = {
        "scan2cad-recovery-module": "0.6.0",
        "cadquery": "2.8.0",
        "cadquery-ocp": "7.9.3.1.1",
        "numpy": "2.4.6",
        "pillow": "12.3.0",
        "pywinpty": "3.1.2",
        "torch": "2.13.0+cu130",
        "pytest": "9.0.0",
        "ruff": "0.17.5",
        "setuptools": "84.1.0",
    }
    chunks = ["version = 1\n"]
    for name, version in versions.items():
        if name == omit_uv:
            continue
        chunks.append(f'[[package]]\nname = "{name}"\nversion = "{version}"\n')
        if name == "cadquery":
            chunks.append('dependencies = [{ name = "cadquery-ocp" }]\n')
    (tmp_path / "uv.lock").write_text("\n".join(chunks), encoding="utf-8")
    (tmp_path / "src-tauri/Cargo.toml").write_text(
        """[package]
name = "scan2cad-studio"
version = "1.0.0"
license = "UNREVIEWED DECLARATION"
[dependencies]
tauri = "1.5"
getrandom = "0.2"
[build-dependencies]
tauri-build = "1.5"
""",
        encoding="utf-8",
    )
    (tmp_path / "src-tauri/Cargo.lock").write_text(
        """version = 3
[[package]]
name = "scan2cad-studio"
version = "1.0.0"
dependencies = ["tauri", "getrandom 0.2.17", "tauri-build"]
[[package]]
name = "tauri"
version = "1.8.3"
[[package]]
name = "getrandom"
version = "0.4.3"
[[package]]
name = "getrandom"
version = "0.2.17"
[[package]]
name = "tauri-build"
version = "1.5.6"
""",
        encoding="utf-8",
    )
    return tmp_path


def test_manifest_uses_locks_and_separates_external_components(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repository(tmp_path)

    def installed_packages_are_not_evidence(*_args, **_kwargs):
        raise AssertionError("The source inventory must not inspect installed packages")

    monkeypatch.setattr(
        importlib.metadata, "distribution", installed_packages_are_not_evidence
    )
    manifest = build_manifest(root)
    entries = {item["package"]: item for item in manifest["dependencies"]}

    assert entries["scan2cad-recovery-module"]["version"] == "0.6.0"
    assert entries["scan2cad-studio"]["version"] == "1.0.0"
    assert entries["scan2cad-studio"]["declared_license"] == "UNREVIEWED DECLARATION"
    assert entries["tauri"]["name"] == "Tauri 1.x"
    assert entries["tauri"]["version"] == "1.8.3"
    assert entries["tauri"]["version_source"] == "src-tauri/Cargo.lock"
    assert entries["getrandom"]["version"] == "0.2.17"
    assert entries["cadquery-ocp"]["version"] == "7.9.3.1.1"
    assert "ocp" not in entries
    assert entries["pillow"]["version"] == "12.3.0"
    assert entries["pywinpty"]["version"] == "3.1.2"
    assert entries["pytest"]["scopes"] == ["extra:test"]
    assert entries["setuptools"]["scopes"] == ["build-system", "extra:release"]
    assert entries["ruff"]["scopes"] == ["extra:quality"]
    assert "CUDA 13.0" in manifest["target_gpu"]
    assert manifest["target_python"] == "3.11"
    assert manifest["uv_required_version"] == "==0.11.30"
    assert (
        entries["scan2cad-recovery-module"]["url"]
        == "https://github.com/Harfusha/mesh2cad-studio"
    )

    external = {item["package"] for item in manifest["external_components"]}
    assert {"llama.cpp", "ollama", "local-model-weights"} == external
    assert external.isdisjoint(entries)
    assert all(not item["compliance_checked"] for item in manifest["dependencies"])
    assert all(
        not item["compliance_checked"] for item in manifest["external_components"]
    )
    assert all(
        item["version"] == "NOT_PINNED" for item in manifest["external_components"]
    )
    inventory = (root / "docs/LICENSE_INVENTORY.md").read_text(encoding="utf-8")
    assert "not a complete transitive SBOM or a license audit" in inventory
    assert "scan2cad-release.cdx.json" in inventory
    assert "Compliance Attestation" not in inventory
    assert "Permitted Commercial Use" not in inventory


def test_generated_files_are_independent_of_host_package_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _repository(tmp_path)
    monkeypatch.setattr(
        importlib.metadata,
        "distribution",
        lambda *_: SimpleNamespace(version="999.0-host"),
    )
    build_manifest(root)
    first = [
        (root / "docs" / name).read_bytes()
        for name in ("DEPENDENCY_MANIFEST.json", "LICENSE_INVENTORY.md")
    ]

    def no_packages_installed(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "distribution", no_packages_installed)
    build_manifest(root)
    second = [
        (root / "docs" / name).read_bytes()
        for name in ("DEPENDENCY_MANIFEST.json", "LICENSE_INVENTORY.md")
    ]
    assert second == first
    assert all(b"999.0-host" not in content for content in second)


@pytest.mark.parametrize("missing", ["numpy", "cadquery-ocp", "torch"])
def test_missing_locked_dependency_refuses_to_replace_inventory(
    tmp_path: Path, missing: str
) -> None:
    root = _repository(tmp_path, omit_uv=missing)
    (root / "docs").mkdir()
    existing = root / "docs/DEPENDENCY_MANIFEST.json"
    existing.write_text("previous inventory\n", encoding="utf-8")
    with pytest.raises(ValueError, match=f"{missing} is missing from uv.lock"):
        build_manifest(root)
    assert existing.read_text(encoding="utf-8") == "previous inventory\n"
    assert not (root / "docs/LICENSE_INVENTORY.md").exists()


def test_missing_cargo_dependency_is_not_reported_as_bundled(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    lock = root / "src-tauri/Cargo.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace(
            'name = "tauri"', 'name = "unrelated-crate"'
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="tauri is missing from src-tauri/Cargo.lock"):
        build_manifest(root)
    assert not (root / "docs").exists()


def test_ambiguous_python_lock_entry_requires_resolution(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    with (root / "uv.lock").open("a", encoding="utf-8") as stream:
        stream.write('\n[[package]]\nname = "numpy"\nversion = "3.0.0"\n')
    with pytest.raises(ValueError, match="numpy is ambiguous in uv.lock"):
        build_manifest(root)


def test_checked_in_inventory_matches_repository_sources(tmp_path: Path) -> None:
    for name in (
        "pyproject.toml",
        "uv.lock",
        "src-tauri/Cargo.toml",
        "src-tauri/Cargo.lock",
    ):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    build_manifest(tmp_path)
    for name in ("DEPENDENCY_MANIFEST.json", "LICENSE_INVENTORY.md"):
        assert (tmp_path / "docs" / name).read_bytes() == (
            ROOT / "docs" / name
        ).read_bytes()
    manifest = json.loads(
        (tmp_path / "docs/DEPENDENCY_MANIFEST.json").read_text(encoding="utf-8")
    )
    assert all(item["version"] != "bundled" for item in manifest["dependencies"])
