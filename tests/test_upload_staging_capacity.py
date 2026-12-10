"""Exercise upload staging with kernel ENOSPC on a private 1 MiB tmpfs."""

from __future__ import annotations

import errno
import hashlib
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory, TemporaryFile

import pytest

from scan2cad_recovery.store import Store, ident, utc
from scan2cad_recovery.upload_staging import publish_scan_octree, stage_scan_upload


pytestmark = pytest.mark.integration


def test_real_disk_full_keeps_prior_scan_and_allows_staging_retry() -> None:
    mount_path = os.environ.get("SCAN2CAD_ENOSPC_TMPFS")
    if sys.platform != "linux" or not mount_path:
        pytest.skip("requires a private 1 MiB Linux mount")

    mount = Path(mount_path).resolve(strict=True)
    capacity = os.statvfs(mount)
    assert mount.is_mount() and capacity.f_blocks * capacity.f_frsize == 1024**2
    assert not any(mount.iterdir()), "capacity test requires an empty private mount"

    with TemporaryDirectory(dir=mount) as workspace:
        store = Store(Path(workspace))
        project_id = ident("project")
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,0,?)",
                (project_id, "Capacity test", utc()),
            )

        def publish_scan(asset_id: str, payload: bytes, revision: int) -> str:
            relative = f"raw/{asset_id}.ply"
            with stage_scan_upload(store, project_id, asset_id, "ply") as staged:
                staged.write_bytes(payload)
                with store.transaction() as connection:
                    store.check(connection, project_id, revision)
                    digest = store.publish(project_id, relative, staged, link_staged=True)
                    connection.execute(
                        "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                        "VALUES(?,?,'ply',?,?,'source.ply',?)",
                        (asset_id, project_id, relative, digest, utc()),
                    )
                    store.bump(connection, project_id, revision)
            return digest

        previous_id, retry_id = ident("asset"), ident("asset")
        previous, retry = b"previous scan bytes", b"retried scan bytes"
        original_digest = publish_scan(previous_id, previous, 0)
        block_bytes = capacity.f_frsize
        available = os.statvfs(mount).f_bavail * block_bytes
        remaining = block_bytes * 16
        assert available > remaining
        staging = store.root / ".scan2cad-upload-staging"
        with TemporaryFile(dir=mount) as filler:
            filler.write(b"\0" * (available - remaining))
            filler.flush()
            assert os.statvfs(mount).f_bavail * block_bytes == remaining
            with pytest.raises(OSError) as exhausted:
                with stage_scan_upload(store, project_id, retry_id, "ply") as staged:
                    try:
                        staged.write_bytes(b"x" * (remaining + block_bytes))
                    except OSError:
                        assert staged.stat().st_size == remaining
                        assert os.statvfs(mount).f_bavail == 0
                        raise
            assert exhausted.value.errno == errno.ENOSPC
            assert not any(staging.iterdir())

        with store.connect() as connection:
            assert store.project(connection, project_id)["revision"] == 1
            assert connection.execute("SELECT id FROM assets").fetchone()[0] == previous_id
            assert connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 1
        assert store.read_checked(project_id, f"raw/{previous_id}.ply", original_digest) == previous
        assert not store.path(project_id, f"raw/{retry_id}.ply").exists()

        digest = publish_scan(retry_id, retry, 1)
        assert digest == hashlib.sha256(retry).hexdigest()
        with store.connect() as connection:
            assert store.project(connection, project_id)["revision"] == 2
            assert connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 2
        assert store.read_checked(project_id, f"raw/{retry_id}.ply", digest) == retry
        assert not any(staging.iterdir())


def test_inode_exhaustion_after_raw_link_preserves_prior_scan_and_revision() -> None:
    mount_path = os.environ.get("SCAN2CAD_ENOSPC_TMPFS")
    if sys.platform != "linux" or not mount_path:
        pytest.skip("requires a private 1 MiB Linux mount with at most 64 inodes")

    mount = Path(mount_path).resolve(strict=True)
    capacity = os.statvfs(mount)
    assert mount.is_mount() and capacity.f_blocks * capacity.f_frsize == 1024**2
    assert capacity.f_files <= 64, "inode test requires the private 64-inode mount"
    assert not any(mount.iterdir()), "capacity test requires an empty private mount"

    with TemporaryDirectory(dir=mount) as workspace:
        store = Store(Path(workspace))
        project_id = ident("project")
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,0,?)",
                (project_id, "Inode capacity test", utc()),
            )

        previous_id, failed_id = ident("asset"), ident("asset")
        previous = b"previous scan bytes"
        previous_relative = f"raw/{previous_id}.ply"
        with stage_scan_upload(store, project_id, previous_id, "ply") as staged:
            staged.write_bytes(previous)
            with store.transaction() as connection:
                previous_digest = store.publish(
                    project_id, previous_relative, staged, link_staged=True
                )
                connection.execute(
                    "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                    "VALUES(?,?,'ply',?,?,'source.ply',?)",
                    (previous_id, project_id, previous_relative, previous_digest, utc()),
                )
                store.bump(connection, project_id, 0)

        failed_relative = f"raw/{failed_id}.ply"
        stage_root = store.root / ".scan2cad-upload-staging"
        failed_stage = stage_root / f"{project_id}--{failed_id}.ply"
        raw_path = store.path(project_id, failed_relative)
        filler_dir = Path(workspace) / "inode-filler"
        prior_octree = raw_path.parent.parent / "octree"
        prior_octree.mkdir()
        prior_metadata = prior_octree / "metadata.json"
        prior_metadata.write_bytes(b'{"previous": true}')

        with pytest.raises(OSError) as exhausted:
            with stage_scan_upload(store, project_id, failed_id, "ply") as staged:
                staged.write_bytes(b"new scan bytes")
                octree_stage = staged.parent / "octree"
                octree_stage.mkdir()
                (octree_stage / "metadata.json").write_text("{}", encoding="utf-8")
                with store.transaction() as connection:
                    store.check(connection, project_id, 1)
                    digest = store.publish(project_id, failed_relative, staged, link_staged=True)
                    assert raw_path.samefile(staged)
                    connection.execute(
                        "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                        "VALUES(?,?,'ply',?,?,'failed.ply',?)",
                        (failed_id, project_id, failed_relative, digest, utc()),
                    )
                    store.bump(connection, project_id, 1)

                    filler_dir.mkdir()
                    available_inodes = os.statvfs(mount).f_favail
                    assert 0 < available_inodes <= 64
                    for index in range(64):
                        if os.statvfs(mount).f_favail == 0:
                            break
                        (filler_dir / f"fill-{index:02d}").touch()
                    assert os.statvfs(mount).f_favail == 0
                    publish_scan_octree(raw_path, staged.parent)

        assert exhausted.value.errno == errno.ENOSPC
        assert exhausted.value.filename == str(failed_stage / "publish-octree")
        assert not raw_path.exists()
        assert not failed_stage.exists()
        assert not any(stage_root.iterdir())
        assert prior_metadata.read_bytes() == b'{"previous": true}'

        for filler in filler_dir.iterdir():
            filler.unlink()
        filler_dir.rmdir()

        with store.connect() as connection:
            assert store.project(connection, project_id)["revision"] == 1
            assert connection.execute("SELECT id FROM assets").fetchone()[0] == previous_id
            assert connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 1
        assert store.read_checked(project_id, previous_relative, previous_digest) == previous
