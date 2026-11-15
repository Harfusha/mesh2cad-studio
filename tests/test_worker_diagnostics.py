from __future__ import annotations

import subprocess

from conftest import PLY
from scan2cad_recovery.api import create_app
import pytest
pytestmark = pytest.mark.integration


def test_analysis_worker_failure_reports_utf8_stderr(tmp_path, monkeypatch):
    token = "W" * 48
    app = create_app(tmp_path / "workspace", token=token)
    from fastapi.testclient import TestClient

    def failed_worker(command, **kwargs):
        assert kwargs.get("encoding") == "utf-8"
        assert kwargs.get("errors") == "replace"
        return subprocess.CompletedProcess(
            command, 1, stdout="", stderr="worker diagnostic: caf\ufffd"
        )

    monkeypatch.setattr("scan2cad_recovery.api.subprocess.run", failed_worker)
    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {token}"}) as client:
        project = client.post("/api/v1/projects", json={"name": "Worker diagnostics"})
        project_id = project.json()["id"]
        upload = client.post(
            f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=scan.ply",
            content=PLY.read_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        asset_id = upload.json()["asset_id"]
        calibration = client.post(
            f"/api/v1/projects/{project_id}/calibrate",
            json={
                "expected_revision": 1,
                "asset_id": asset_id,
                "scale_mm_per_source_unit": 1.0,
                "reference_id": "measured fixture units",
                "user_confirmed": True,
            },
        )
        assert calibration.status_code == 200, calibration.text
        response = client.post(
            f"/api/v1/projects/{project_id}/analyze",
            json={
                "expected_revision": 2,
                "asset_id": asset_id,
                "family": "GENERAL_ARBITRARY",
            },
        )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "GEOMETRY_WORKER_REFUSED"
    assert "worker diagnostic: caf\ufffd" in detail["message"]
