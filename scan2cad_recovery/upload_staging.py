"""Recover interrupted HTTP scan uploads while holding the workspace lock."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import logging
from pathlib import Path
import re
import shutil

from .path_policy import _is_symlink_or_junction
from .store import Corrupt, Store


_STAGE_NAME = re.compile(r"(project-[a-f0-9]{24})--(asset-[a-f0-9]{24})\.(ply|obj|stl)")
_OCTREE_MARKER = "publish-octree"
_LOG = logging.getLogger(__name__)


def _staging_root(store: Store) -> Path:
    root = store.root / ".scan2cad-upload-staging"
    if _is_symlink_or_junction(root):
        raise Corrupt("UNSAFE_SCAN_UPLOAD_STAGING")
    return root


def _octree_paths(raw: Path, stage: Path) -> tuple[Path, Path, Path, Path]:
    paths = (raw.parent.parent / "octree", stage / "octree", stage / "previous-octree", stage / _OCTREE_MARKER)
    if any(_is_symlink_or_junction(path) for path in paths):
        raise Corrupt("UNSAFE_SCAN_UPLOAD_STAGING")
    return paths


def publish_scan_octree(raw: Path, stage: Path) -> None:
    target, prepared, previous, marker = _octree_paths(raw, stage)
    marker.touch(exist_ok=False)
    if target.exists():
        target.rename(previous)
    prepared.rename(target)


def _recover_stage(store: Store, stage: Path, project_id: str, asset_id: str, kind: str) -> None:
    if _is_symlink_or_junction(stage) or not stage.is_dir():
        raise Corrupt("UNSAFE_SCAN_UPLOAD_STAGING")
    relative = f"raw/{asset_id}.{kind}"
    raw = store.path(project_id, relative)
    marker = stage / _OCTREE_MARKER
    if not raw.exists() and not marker.exists() and not _is_symlink_or_junction(marker):
        # A failed intake has no publication to reconcile. SQLite may need to
        # allocate a WAL index before it can read, masking the original ENOSPC.
        shutil.rmtree(stage)
        return
    with store.connect() as connection:
        committed = connection.execute(
            "SELECT 1 FROM assets WHERE id=? AND project_id=? AND relative_path=?",
            (asset_id, project_id, relative),
        ).fetchone()

    if committed is None:
        target, prepared, previous, marker = _octree_paths(raw, stage)
        source = stage / f"input.{kind}"
        if raw.exists() and source.is_file() and not _is_symlink_or_junction(source) and raw.samefile(source):
            raw.unlink()
        if marker.is_file():
            # Move the new tree back first so restarting recovery cannot mistake the restored tree for it.
            if not prepared.exists() and target.exists():
                target.rename(prepared)
            if previous.exists():
                previous.rename(target)
            marker.unlink()
    shutil.rmtree(stage)


@contextmanager
def stage_scan_upload(
    store: Store, project_id: str, asset_id: str, kind: str
) -> Iterator[Path]:
    store.path(project_id, f"raw/{asset_id}.{kind}")
    root = _staging_root(store)
    root.mkdir(exist_ok=True)
    stage = root / f"{project_id}--{asset_id}.{kind}"
    stage.mkdir()
    try:
        yield stage / f"input.{kind}"
    except BaseException:
        _recover_stage(store, stage, project_id, asset_id, kind)
        raise
    else:
        try:
            shutil.rmtree(stage)
        except OSError:
            # Publication has committed. Startup can retry removing this private stage.
            _LOG.warning("Could not clean committed scan upload stage %s", stage.name, exc_info=True)


def recover_scan_uploads(store: Store) -> None:
    root = _staging_root(store)
    if root.exists():
        for stage in root.iterdir():
            match = _STAGE_NAME.fullmatch(stage.name)
            if match:
                _recover_stage(store, stage, *match.groups())
