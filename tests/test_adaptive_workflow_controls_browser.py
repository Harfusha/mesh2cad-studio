"""Adaptive workflow controls through Chromium and the real local API."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from conftest import PLY
from scan2cad_recovery.store import Store, utc
from test_guided_studio_browser import guided_page
from conftest import select_saved_project_in_browser

pytestmark = pytest.mark.browser


def test_adaptive_workflow_controls_identify_jobs_lock_requests_and_report_errors(
    guided_page: Any, tmp_path: Path
) -> None:
    page, client, errors = guided_page
    origin = str(client.base_url).rstrip("/")
    created = client.post("/api/v1/projects", json={"name": "Adaptive controls"}, headers={"Origin": origin})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    uploaded = client.post(
        f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=left-bracket.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream", "Origin": origin},
    )
    assert uploaded.status_code == 201, uploaded.text
    asset_id = uploaded.json()["asset_id"]
    now = utc()
    workflow_ids = (
        "workflow-111111111111111111111111",
        "workflow-222222222222222222222222",
    )
    with Store(tmp_path / "workspace").transaction() as connection:
        for workflow_id, status in zip(workflow_ids, ("RUNNING", "PAUSED"), strict=True):
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    workflow_id,
                    project_id,
                    "DESIGN_AROUND",
                    status,
                    "ADAPTIVE_RECONSTRUCTION",
                    json.dumps({"mode": "ADAPTIVE_RECONSTRUCTION", "primary_asset_id": asset_id}),
                    now,
                    now,
                ),
            )

    page.reload(wait_until="domcontentloaded")
    select_saved_project_in_browser(page, project_id)  # type: ignore[no-untyped-call]  # Shared test helper is not typed yet.
    page.locator("#step-node-1").click()
    page.locator("#wizard-saved-projects > summary").click()
    page.locator("#wizard-resume").wait_for(state="visible")
    running_id, paused_id = workflow_ids
    running_group = page.locator(f'[role="group"][data-adaptive-workflow-id="{running_id}"]')
    paused_group = page.locator(f'[role="group"][data-adaptive-workflow-id="{paused_id}"]')
    running_identity = running_group.locator("[data-adaptive-workflow-identity]")
    paused_identity = paused_group.locator("[data-adaptive-workflow-identity]")
    assert "Adaptive reconstruction" in running_identity.inner_text()
    assert "left-bracket.ply" in running_identity.inner_text()
    assert "Running" in running_identity.inner_text()
    assert running_id[-8:] in running_identity.inner_text()
    assert "Paused" in paused_identity.inner_text()

    page.locator("#studio-language").select_option("cs")
    assert "Adaptivní rekonstrukce" in running_identity.inner_text()
    assert "Běží" in running_identity.inner_text()
    page.locator("#studio-language").select_option("en")

    pause = running_group.locator('button[data-workflow-action="pause"]')
    held_requests: list[Any] = []
    page.route(
        f"**/api/v1/projects/{project_id}/workflows/{running_id}/pause",
        lambda route: held_requests.append(route),
    )
    pause.click()
    deadline = time.monotonic() + 5
    while not held_requests and time.monotonic() < deadline:
        time.sleep(0.02)
    assert len(held_requests) == 1
    pending_group = page.locator(f'[role="group"][data-adaptive-workflow-id="{running_id}"]')
    assert pending_group.get_attribute("aria-busy") == "true"
    assert all(button.is_disabled() for button in pending_group.locator("button").all())
    assert paused_group.locator('button[data-workflow-action="resume"]').is_enabled()
    pause.evaluate("button => button.dispatchEvent(new MouseEvent('click', { bubbles: true }))")
    assert len(held_requests) == 1
    assert page.evaluate("document.activeElement?.matches('[data-adaptive-workflow-identity]')")
    held_requests[0].fulfill(status=200, json={"status": "PAUSE_REQUESTED"})
    page.locator(f'[role="group"][data-adaptive-workflow-id="{running_id}"] button[data-workflow-action="pause"]:not(:disabled)').wait_for()
    assert page.evaluate("document.activeElement?.dataset.workflowAction") == "pause"
    page.unroute(f"**/api/v1/projects/{project_id}/workflows/{running_id}/pause")

    cancel_pattern = f"**/api/v1/projects/{project_id}/workflows/{running_id}/cancel"
    page.route(cancel_pattern, lambda route: route.fulfill(status=503, json={"detail": {"code": "TEST_CONTROL_FAILURE"}}))
    page.locator(f'[role="group"][data-adaptive-workflow-id="{running_id}"] button[data-workflow-action="cancel"]').click()
    feedback = page.locator("#workflow-feedback")
    feedback.wait_for(state="visible")
    assert feedback.get_attribute("role") == "alert"
    assert feedback.get_attribute("aria-live") == "polite"
    assert feedback.get_attribute("data-kind") == "error"
    assert feedback.inner_text().strip()
    assert not page.locator(f'[role="group"][data-adaptive-workflow-id="{running_id}"] button').first.is_disabled()
    assert errors == []
