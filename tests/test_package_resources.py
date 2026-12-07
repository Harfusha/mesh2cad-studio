from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def _assets(root: Path) -> Path:
    web = root / "web"
    web.mkdir(parents=True)
    (web / "index.html").write_text("<main>studio</main>", encoding="utf-8")
    app_bundle = web / "dist" / "app.js"
    app_bundle.parent.mkdir()
    app_bundle.write_text("export {};", encoding="utf-8")
    return web


def test_resolves_source_web_assets(tmp_path: Path) -> None:
    from scan2cad_recovery.package_resources import resolve_studio_web_root

    repo = tmp_path / "checkout"
    expected = _assets(repo)

    assert resolve_studio_web_root(repo, repo / "scan2cad_recovery", tmp_path, None) == expected


def test_resolves_frozen_web_assets_before_source_assets(tmp_path: Path) -> None:
    from scan2cad_recovery.package_resources import resolve_studio_web_root

    repo = tmp_path / "checkout"
    _assets(repo)
    frozen = tmp_path / "bundle"
    expected = _assets(frozen)

    assert resolve_studio_web_root(repo, repo / "scan2cad_recovery", tmp_path, frozen) == expected


def test_resolves_installed_wheel_web_assets(tmp_path: Path) -> None:
    from scan2cad_recovery.package_resources import resolve_studio_web_root

    prefix = tmp_path / "venv"
    expected = _assets(prefix / "share" / "scan2cad")

    assert resolve_studio_web_root(tmp_path / "site-packages", tmp_path / "package", prefix, None) == expected


def test_rejects_incomplete_web_assets(tmp_path: Path) -> None:
    from scan2cad_recovery.package_resources import resolve_studio_web_root

    _assets(tmp_path / "checkout")
    (tmp_path / "checkout" / "web" / "dist" / "app.js").unlink()

    with pytest.raises(FileNotFoundError, match="STUDIO_ASSETS_NOT_FOUND"):
        resolve_studio_web_root(tmp_path / "checkout", tmp_path / "package", tmp_path, None)
