from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery import api


pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("action", "expected_status", "terminal_event"),
    [
        ("pause", "PAUSED", "RECONSTRUCTION_PAUSED"),
        ("cancel", "CANCELLED", "RECONSTRUCTION_CANCELLED"),
    ],
)
def test_smart_job_interrupt_during_worker_has_one_terminal_event(
    fixture_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    expected_status: str,
    terminal_event: str,
) -> None:
    client, _workspace = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Interrupt SMART worker"})
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    upload = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=fixture.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["asset_id"]
    calibrated = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "independent-measurement",
            "user_confirmed": True,
        },
    )
    assert calibrated.status_code == 200, calibrated.text

    entered_worker = threading.Event()
    release_worker = threading.Event()
    resumed_from = []

    class BlockedEngine:
        def process_and_reconstruct(
            self,
            _source: Any,
            _output: Any,
            *,
            checkpoint_store: Any,
            progress_callback: Callable[[dict[str, Any]], None],
            control_callback: Callable[[], None],
            **_kwargs: Any,
        ) -> None:
            latest = checkpoint_store.load_latest()
            resumed_from.append(latest[0] if latest else None)
            if len(resumed_from) > 1:
                raise RuntimeError("RESUME_REACHED_SAVED_CHECKPOINT")

            checkpoint_store.save(
                "scan_loaded", {"points": np.zeros((1, 3))}, {"kind": "ply"}
            )
            progress_callback(
                {
                    "type": "STAGE_COMPLETED",
                    "stage": "scan_loaded",
                    "completed_stages": 1,
                    "total_stages": 7,
                }
            )
            progress_callback(
                {
                    "type": "STAGE_STARTED",
                    "stage": "solid_exported",
                    "completed_stages": 5,
                    "total_stages": 7,
                }
            )
            entered_worker.set()
            while not release_worker.wait(0.01):
                control_callback()
            pytest.fail("control_callback should interrupt the blocked worker")

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(api, "_new_smart_gpu_engine", BlockedEngine)
    created = client.post(
        f"/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs",
        json={
            "expected_revision": 2,
            "asset_id": asset_id,
            "user_confirmed": True,
            "enable_design_intent": False,
        },
    )
    assert created.status_code == 202, created.text
    job = created.json()
    job_url = f"/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{job['id']}"

    try:
        assert entered_worker.wait(5), "SMART worker did not reach blocked stage"
        requested = client.post(f"/api/v1/workflows/{job['id']}/{action}")
        assert requested.status_code == 200, requested.text

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = client.get(job_url).json()
            if state["status"] == expected_status:
                break
            time.sleep(0.01)
        assert state["status"] == expected_status
        assert state["last_saved_stage"] == "scan_loaded"
        assert state["progress"]["stage"] == "solid_exported"

        events = client.get(job["events_url"]).json()
        assert sum(event["type"] == terminal_event for event in events) == 1
        solid_events = [
            event
            for event in events
            if event["type"] == "RECONSTRUCTION_PROGRESS"
            and event["payload"].get("stage") == "solid_exported"
        ]
        assert [event["payload"]["type"] for event in solid_events] == [
            "STAGE_STARTED"
        ]

        if action == "pause":
            resumed = client.post(f"/api/v1/workflows/{job['id']}/resume")
            assert resumed.status_code == 200, resumed.text
            assert resumed.json()["resumed_from_saved_stage"] is True
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                state = client.get(job_url).json()
                if state["status"] == "FAILED_TERMINAL":
                    break
                time.sleep(0.01)
            assert state["status"] == "FAILED_TERMINAL"
            assert resumed_from == [None, "scan_loaded"]
            events = client.get(job["events_url"]).json()
            assert sum(event["type"] == terminal_event for event in events) == 1
    finally:
        release_worker.set()
