from __future__ import annotations

import logging
import time

import pytest

from conftest import project_and_import
from scan2cad_recovery import api

pytestmark = pytest.mark.integration


def test_failed_reconstruction_job_logs_exception_with_workflow_id(
    fixture_client, monkeypatch, caplog
):
    client, _ = fixture_client
    project_id, asset_id = project_and_import(client)
    calibrated = client.post(
        f"/api/v1/projects/{project_id}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "independent-measurement",
            "user_confirmed": True,
        },
    )
    assert calibrated.status_code == 200, calibrated.text

    class FailingEngine:
        def process_and_reconstruct(self, *_args, **_kwargs):
            raise RuntimeError("controlled diagnostic failure")

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(api, "_new_smart_gpu_engine", FailingEngine)
    caplog.set_level(logging.ERROR, logger=api.__name__)

    created = client.post(
        f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs",
        json={
            "expected_revision": 2,
            "asset_id": asset_id,
            "user_confirmed": True,
        },
    )
    assert created.status_code == 202, created.text
    workflow_id = created.json()["id"]
    url = f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}"

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(url).json()
        if status["status"] == "FAILED_TERMINAL":
            break
        time.sleep(0.01)

    assert status["status"] == "FAILED_TERMINAL"
    assert status["error"] == {"code": "RuntimeError"}
    records = [
        record
        for record in caplog.records
        if record.name == api.__name__
        and "SMART reconstruction job failed" in record.getMessage()
    ]
    assert len(records) == 1
    assert workflow_id in records[0].getMessage()
    assert records[0].exc_info is not None
    assert records[0].exc_info[0] is RuntimeError
    assert str(records[0].exc_info[1]) == "controlled diagnostic failure"
