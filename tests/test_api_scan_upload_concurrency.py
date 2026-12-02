import errno
import hashlib
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event

import anyio
import pytest
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery.api import create_app
from scan2cad_recovery.routes import scans
from scan2cad_recovery.store import Store
from scripts.benchmark_large_scan_http import build_payload

pytestmark = pytest.mark.integration


def test_health_responds_while_scan_intake_is_processing(tmp_path, monkeypatch):
    intake_started = Event()
    release_intake = Event()
    barriers = []
    load_scan = scans.load_scan

    def waiting_load(*args, **kwargs):
        intake_started.set()
        barriers.append(release_intake.wait(timeout=5))
        return load_scan(*args, **kwargs)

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


def test_concurrent_large_uploads_publish_once_at_the_same_revision(fixture_client, monkeypatch):
    client, workspace = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Large scan revision"})
    project.raise_for_status()
    project_id = project.json()["id"]
    route = f"/api/v1/projects/{project_id}"
    payload = build_payload(500_000)
    content_type = {"Content-Type": "application/octet-stream"}
    load_scan = scans.load_scan
    loaded = []

    def observe_load(path, kind):
        loaded.append(path)
        return load_scan(path, kind)

    monkeypatch.setattr(scans, "load_scan", observe_load)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [
            pool.submit(client.post, f"{route}/upload?expected_revision=0&filename={name}.ply",
                        headers=content_type, content=payload)
            for name in ("first", "second")
        ]
        results = [attempt.result(timeout=30) for attempt in attempts]

    assert sorted(result.status_code for result in results) == [201, 409]
    assert len(loaded) == 1, "A stale upload must skip geometry processing"
    digest = hashlib.sha256(payload).hexdigest()
    uploaded = next(result.json() for result in results if result.status_code == 201)
    assert uploaded["revision"] == 1
    assert uploaded["sha256"] == digest
    assert uploaded["point_count"] == 500_000
    raw = workspace / "project_files" / project_id / "raw"
    assert [path.name for path in raw.iterdir()] == [f"{uploaded['asset_id']}.ply"]
    assert hashlib.sha256(next(raw.iterdir()).read_bytes()).hexdigest() == digest

    retry = client.post(f"{route}/upload?expected_revision=1&filename=retry.ply",
                        headers=content_type, content=payload)
    assert retry.status_code == 201, retry.text
    assert retry.json()["revision"] == 2
    assert retry.json()["sha256"] == digest


def test_interrupted_upload_does_not_publish_and_retry_works_after_restart(tmp_path):
    workspace = tmp_path / "workspace"
    token = "scan-upload-disconnect-test-" + "x" * 32
    headers = {"Authorization": f"Bearer {token}"}
    upload_headers = {**headers, "Content-Type": "application/octet-stream"}
    app = create_app(workspace, token)
    payload = build_payload(100_000)

    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        project = client.post("/api/v1/projects", json={"name": "Disconnected upload"})
        project.raise_for_status()
        project_id = project.json()["id"]
        route = f"/api/v1/projects/{project_id}"
        events = iter([
            {"type": "http.request", "body": payload[:1024 * 1024], "more_body": True},
            {"type": "http.disconnect"},
        ])
        sent = []

        async def receive():
            return next(events)

        async def send(message):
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
        assert result.json()["sha256"] == hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize("failure_stage", ["raw-fsync", "sqlite-commit"])
def test_disk_full_during_upload_publication_preserves_previous_scan(fixture_client, monkeypatch, failure_stage):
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
    payload = build_payload(100_000)

    def full_disk(_fd):
        raise OSError(errno.ENOSPC, "injected disk capacity failure")

    transaction = Store.transaction

    @contextmanager
    def full_disk_at_commit(store):
        with transaction(store) as connection:
            yield connection
            error = sqlite3.OperationalError("database or disk is full")
            error.sqlite_errorcode = sqlite3.SQLITE_FULL
            raise error

    with monkeypatch.context() as patch:
        if failure_stage == "raw-fsync":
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

    retry = client.post(f"{route}/upload?expected_revision=1&filename=after.ply",
                        headers=headers, content=payload)
    assert retry.status_code == 201, retry.text
    assert retry.json()["revision"] == 2
