from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery.api import create_app
from scan2cad_recovery.routes import scans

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
