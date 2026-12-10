import errno
import hashlib
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from typing import Any, IO, Iterator, NoReturn

import anyio
import pytest
from fastapi.testclient import TestClient
from numpy import ndarray
from starlette.types import Message

from conftest import PLY
from scan2cad_recovery import api
from scan2cad_recovery.api import create_app
from scan2cad_recovery.importers import load_scan
from scan2cad_recovery.routes import scans
from scan2cad_recovery.store import Store
from scripts.benchmark_large_scan_http import _create_benchmark_app, build_payload

pytestmark = pytest.mark.integration


def test_large_scan_benchmark_app_does_not_require_built_studio_assets(tmp_path: Path) -> None:
    token = "large-scan-benchmark-test-" + "x" * 32
    app = _create_benchmark_app(tmp_path / "workspace", token, tmp_path / "web")
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        assert client.get("/health").status_code == 200


def test_health_responds_while_scan_intake_is_processing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    intake_started = Event()
    release_intake = Event()
    barriers: list[bool] = []

    def waiting_load(path: Path, kind: str) -> ndarray[Any, Any]:
        intake_started.set()
        barriers.append(release_intake.wait(timeout=5))
        return load_scan(path, kind)

    monkeypatch.setattr(scans, "load_scan", waiting_load)
    token = "scan-upload-concurrency-test-" + "x" * 32
    with TestClient(
        create_app(tmp_path / "workspace", token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    ) as client, ThreadPoolExecutor(max_workers=1) as pool:
        project = client.post("/api/v1/projects", json={"name": "Concurrent scan upload"})
        project.raise_for_status()
        project_id = project.json()["id"]
        request = pool.submit(
            client.post,
            f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=source.ply",
            headers={"Content-Type": "application/octet-stream"},
            content=PLY.read_bytes(),
        )
        try:
            assert intake_started.wait(timeout=5), "Upload did not enter scan intake"
            health = client.get("/health")
            assert health.status_code == 200
        finally:
            release_intake.set()
        assert request.result(timeout=15).status_code == 201

    assert barriers == [True], "Health was blocked until scan intake finished"


@pytest.mark.parametrize("point_count", [100_000, 500_000])
def test_concurrent_large_uploads_publish_once_at_the_same_revision(
    fixture_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
    point_count: int,
) -> None:
    client, workspace = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Large scan revision"})
    project.raise_for_status()
    project_id = project.json()["id"]
    route = f"/api/v1/projects/{project_id}"
    payload = build_payload(point_count)
    content_type = {"Content-Type": "application/octet-stream"}
    loaded: list[Path] = []
    intake_started = Event()
    release_intake = Event()

    def observe_load(path: Path, kind: str) -> ndarray[Any, Any]:
        loaded.append(path)
        intake_started.set()
        assert release_intake.wait(timeout=30), "Timed out waiting to release scan intake"
        return load_scan(path, kind)

    monkeypatch.setattr(scans, "load_scan", observe_load)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [
            pool.submit(client.post, f"{route}/upload?expected_revision=0&filename={name}.ply",
                        headers=content_type, content=payload)
            for name in ("first", "second")
        ]
        try:
            assert intake_started.wait(timeout=10), "Upload did not enter scan intake"
            staging_root = workspace / ".scan2cad-upload-staging"
            deadline = monotonic() + 15
            while monotonic() < deadline:
                staged_sizes = []
                for stage in staging_root.iterdir():
                    try:
                        staged_sizes.append((stage / "input.ply").stat().st_size)
                    except FileNotFoundError:
                        continue
                if staged_sizes.count(len(payload)) == 2:
                    break
                sleep(0.02)
            else:
                pytest.fail("Both uploads did not finish staging before intake was released")
        finally:
            release_intake.set()
        results = [attempt.result(timeout=30) for attempt in attempts]

    assert sorted(result.status_code for result in results) == [201, 409]
    assert len(loaded) == 1, "A stale upload must skip geometry processing"
    digest = hashlib.sha256(payload).hexdigest()
    uploaded = next(result.json() for result in results if result.status_code == 201)
    assert uploaded["revision"] == 1
    assert uploaded["sha256"] == digest
    assert uploaded["point_count"] == point_count
    raw = workspace / "project_files" / project_id / "raw"
    assert [path.name for path in raw.iterdir()] == [f"{uploaded['asset_id']}.ply"]
    assert hashlib.sha256(next(raw.iterdir()).read_bytes()).hexdigest() == digest

    retry = client.post(f"{route}/upload?expected_revision=1&filename=retry.ply",
                        headers=content_type, content=payload)
    assert retry.status_code == 201, retry.text
    assert retry.json()["revision"] == 2
    assert retry.json()["sha256"] == digest


def test_interrupted_upload_does_not_publish_and_retry_works_after_restart(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    token = "scan-upload-disconnect-test-" + "x" * 32
    headers = {"Authorization": f"Bearer {token}"}
    upload_headers = {**headers, "Content-Type": "application/octet-stream"}
    app = create_app(workspace, token)
    payload = build_payload(500_000)

    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        project = client.post("/api/v1/projects", json={"name": "Disconnected upload"})
        project.raise_for_status()
        project_id = project.json()["id"]
        route = f"/api/v1/projects/{project_id}"
        events: Iterator[Message] = iter([
            {"type": "http.request", "body": payload[:1024 * 1024], "more_body": True},
            {"type": "http.disconnect"},
        ])
        sent: list[Message] = []

        async def receive() -> Message:
            return next(events)

        async def send(message: Message) -> None:
            sent.append(message)

        anyio.run(app, {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "scheme": "http", "method": "POST", "root_path": "",
            "path": f"{route}/upload", "query_string": b"expected_revision=0&filename=source.ply",
            "headers": [(b"host", b"127.0.0.1"), *[(k.lower().encode(), v.encode()) for k, v in upload_headers.items()]],
            "client": ("127.0.0.1", 12345), "server": ("127.0.0.1", 80),
        }, receive, send)
        assert sent[0]["status"] == 400
        assert client.get(route).json()["revision"] == 0

    with TestClient(create_app(workspace, token), base_url="http://127.0.0.1", headers=headers) as restarted:
        result = restarted.post(f"{route}/upload?expected_revision=0&filename=source.ply",
                                headers=upload_headers, content=payload)
        assert result.status_code == 201, result.text
        assert result.json()["point_count"] == 500_000
        assert result.json()["sha256"] == hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize("failure_stage", ["octree-write", "raw-fsync", "sqlite-commit"])
def test_disk_full_during_upload_publication_preserves_previous_scan(
    fixture_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
    failure_stage: str,
) -> None:
    client, workspace = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Disk full during scan publication"})
    project.raise_for_status()
    project_id = project.json()["id"]
    route = f"/api/v1/projects/{project_id}"
    headers = {"Content-Type": "application/octet-stream"}
    original = client.post(f"{route}/upload?expected_revision=0&filename=before.ply",
                           headers=headers, content=PLY.read_bytes())
    original.raise_for_status()
    original_asset = original.json()["asset_id"]
    raw = workspace / "project_files" / project_id / "raw"
    point_count = 500_000
    payload = build_payload(point_count)

    def full_disk(_fd: int | None) -> NoReturn:
        raise OSError(errno.ENOSPC, "injected disk capacity failure")

    transaction = Store.transaction

    @contextmanager
    def full_disk_at_commit(store: Store) -> Iterator[sqlite3.Connection]:
        with transaction(store) as connection:
            yield connection
            page_limit = connection.execute("PRAGMA page_count").fetchone()[0]
            connection.execute(f"PRAGMA max_page_count = {page_limit}")
            with pytest.raises(sqlite3.OperationalError) as failure:
                connection.execute("CREATE TABLE capacity_probe (data BLOB)")
                connection.execute("INSERT INTO capacity_probe VALUES (zeroblob(1048576))")
            assert failure.value.sqlite_errorcode == sqlite3.SQLITE_FULL
            raise failure.value

    with monkeypatch.context() as patch:
        if failure_stage == "octree-write":
            from scan2cad_recovery.pointcloud_octree import PointCloudOctreeBuilder

            def partial_octree(
                builder: PointCloudOctreeBuilder, _points: ndarray[Any, Any]
            ) -> NoReturn:
                (builder.output_dir / "partial.bin").write_bytes(b"partial cache")
                full_disk(None)

            patch.setattr(PointCloudOctreeBuilder, "build", partial_octree)
        elif failure_stage == "raw-fsync":
            patch.setattr(os, "fsync", full_disk)
        else:
            patch.setattr(Store, "transaction", full_disk_at_commit)
        refused = client.post(f"{route}/upload?expected_revision=1&filename=after.ply",
                              headers=headers, content=payload)

    assert refused.status_code == 507
    assert refused.json()["detail"]["code"] == "INSUFFICIENT_STORAGE"
    assert client.get(route).json()["revision"] == 1
    assert [path.name for path in raw.iterdir()] == [f"{original_asset}.ply"]
    assert (raw / f"{original_asset}.ply").read_bytes() == PLY.read_bytes()
    assert client.get(f"{route}/octree/meta").json()["total_points"] == original.json()["point_count"]
    assert not list((workspace / ".scan2cad-upload-staging").iterdir())

    retry = client.post(f"{route}/upload?expected_revision=1&filename=after.ply",
                        headers=headers, content=payload)
    assert retry.status_code == 201, retry.text
    uploaded = retry.json()
    assert uploaded["revision"] == 2
    assert uploaded["point_count"] == point_count
    assert uploaded["sha256"] == hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize("failure_stage", ("open", "partial-write"))
def test_disk_full_while_staging_upload_cleans_up_and_allows_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_stage: str
) -> None:
    web_root = tmp_path / "web"
    (web_root / "dist").mkdir(parents=True)
    (web_root / "index.html").write_text("", encoding="utf-8")
    (web_root / "dist" / "app.js").write_text("", encoding="utf-8")
    monkeypatch.setattr(api, "resolve_studio_web_root", lambda *_args: web_root)
    workspace = tmp_path / "workspace"
    token = "scan-upload-disk-full-test-" + "x" * 32
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(create_app(workspace, token), base_url="http://127.0.0.1", headers=headers) as client:
        _assert_disk_full_upload_can_retry(client, workspace, monkeypatch, failure_stage)


def _assert_disk_full_upload_can_retry(
    client: TestClient, workspace: Path, monkeypatch: pytest.MonkeyPatch, failure_stage: str
) -> None:
    project = client.post("/api/v1/projects", json={"name": "Disk full during upload staging"})
    project.raise_for_status()
    project_id = project.json()["id"]
    route = f"/api/v1/projects/{project_id}"
    original_payload = PLY.read_bytes()
    payload = build_payload(1_000)
    upload_headers = {"Content-Type": "application/octet-stream"}
    original = client.post(
        f"{route}/upload?expected_revision=0&filename=before.ply",
        headers=upload_headers,
        content=original_payload,
    )
    original.raise_for_status()
    original_asset = original.json()["asset_id"]
    original_raw = workspace / "project_files" / project_id / "raw" / f"{original_asset}.ply"
    original_open = Path.open
    partial_files: list[Path] = []

    @contextmanager
    def open_with_partial_write(path: Path, mode: str, *args: Any, **kwargs: Any) -> Iterator[Any]:
        with original_open(path, mode, *args, **kwargs) as output:
            def partial_write(chunk: bytes) -> int:
                assert len(chunk) > 1
                accepted = len(chunk) // 2
                assert output.write(chunk[:accepted]) == accepted
                output.flush()
                assert path.stat().st_size == accepted
                partial_files.append(path)
                raise OSError(errno.ENOSPC, "injected capacity failure after a partial write")

            yield SimpleNamespace(write=partial_write)

    def full_disk(
        path: Path,
        mode: str = "r",
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> Any:
        if (
            path.name == "input.ply"
            and "w" in mode
            and path.parent.parent.name == ".scan2cad-upload-staging"
        ):
            if failure_stage == "partial-write":
                return open_with_partial_write(path, mode, buffering, encoding, errors, newline)
            raise OSError(errno.ENOSPC, "injected disk capacity failure")
        return original_open(path, mode, buffering, encoding, errors, newline)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", full_disk)
        refused = client.post(
            f"{route}/upload?expected_revision=1&filename=source.ply",
            headers=upload_headers,
            content=payload,
        )

    assert refused.status_code == 507
    assert refused.json()["detail"]["code"] == "INSUFFICIENT_STORAGE"
    assert len(partial_files) == int(failure_stage == "partial-write")
    assert all(not path.exists() for path in partial_files)
    assert client.get(route).json()["revision"] == 1
    staging = workspace / ".scan2cad-upload-staging"
    assert not list(staging.iterdir())
    assert [asset["asset_id"] for asset in client.get(f"{route}/assets").json()] == [original_asset]
    assert original_raw.read_bytes() == original_payload

    retry = client.post(
        f"{route}/upload?expected_revision=1&filename=source.ply",
        headers=upload_headers,
        content=payload,
    )
    assert retry.status_code == 201, retry.text
    assert retry.json()["revision"] == 2
    assert retry.json()["sha256"] == hashlib.sha256(payload).hexdigest()
    assert len(client.get(f"{route}/assets").json()) == 2


@pytest.mark.parametrize("committed", [False, True])
def test_restart_recovers_interrupted_upload_publication(tmp_path: Path, committed: bool) -> None:
    workspace = tmp_path / "workspace"
    token = "scan-upload-recovery-test-" + "x" * 32
    headers = {"Authorization": f"Bearer {token}"}
    upload_headers = {"Content-Type": "application/octet-stream"}
    payload = build_payload(100_000)
    with TestClient(create_app(workspace, token), base_url="http://127.0.0.1", headers=headers) as client:
        project = client.post("/api/v1/projects", json={"name": "Interrupted publication"}).json()
        pid = project["id"]
        route = f"/api/v1/projects/{pid}"
        first = client.post(f"{route}/upload?expected_revision=0&filename=first.ply",
                            headers=upload_headers, content=PLY.read_bytes()).json()
        project_dir = workspace / "project_files" / pid
        octree = project_dir / "octree"
        before = (octree / "octree.json").read_bytes()
        if committed:
            latest = client.post(f"{route}/upload?expected_revision=1&filename=second.ply",
                                 headers=upload_headers, content=payload).json()
            pending_id = latest["asset_id"]
            expected_metadata = (octree / "octree.json").read_bytes()
        else:
            pending_id = "asset-" + "a" * 24
            expected_metadata = before

    staging = workspace / ".scan2cad-upload-staging" / f"{pid}--{pending_id}.ply"
    staging.mkdir(parents=True, exist_ok=True)
    (staging / "input.ply").write_bytes(payload)
    (staging / "publish-octree").touch()
    raw = project_dir / "raw" / f"{pending_id}.ply"
    if committed:
        previous = staging / "previous-octree"
        previous.mkdir()
        (previous / "octree.json").write_bytes(before)
    else:
        # Match a process exit after both final paths became visible but before SQLite committed.
        os.link(staging / "input.ply", raw)
        octree.rename(staging / "previous-octree")
        octree.mkdir()
        (octree / "octree.json").write_text('{"total_points":100000}', encoding="utf-8")

    with TestClient(create_app(workspace, token), base_url="http://127.0.0.1", headers=headers) as restarted:
        assert restarted.get(route).json()["revision"] == (2 if committed else 1)
        assert (octree / "octree.json").read_bytes() == expected_metadata
        assert raw.is_file() == committed
        if committed:
            assert hashlib.sha256(raw.read_bytes()).hexdigest() == hashlib.sha256(payload).hexdigest()
        assert not staging.exists()
        assert (project_dir / "raw" / f"{first['asset_id']}.ply").read_bytes() == PLY.read_bytes()
