"""Integration tests for Worker Protocol, Workflow Orchestrator, and API endpoints (§29, §30, §31)."""
from __future__ import annotations
import json, os, subprocess, sys, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from conftest import ROOT
from scan2cad_recovery.api import create_app
from scan2cad_recovery.worker_protocol import (
    JobManifest, JobLimits, ActiveJob, JobExecutionError, JobCancelledError
)
from scan2cad_recovery.orchestrator import (
    WorkflowState, ALLOWED_TRANSITIONS, WorkflowContext, choose_next_action, WorkflowInstance
)
pytestmark = pytest.mark.integration


def _assert_workflow_state(wf: WorkflowInstance, expected: WorkflowState) -> None:
    assert wf.state == expected


def test_job_manifest_roundtrip() -> None:
    lim = JobLimits(timeout_seconds=60, memory_budget_mb=2048, cpu_threads=2, can_cancel=True)
    m = JobManifest(
        job_id="job-test-01",
        project_id="proj-01",
        project_revision=3,
        tool="geometry.fit_cylinder",
        parameters={"radius": 15.0},
        limits=lim,
        output_directory="out/dir",
    )
    d = m.to_dict()
    assert d["schema_version"] == 1
    assert d["tool"] == "geometry.fit_cylinder"
    assert d["limits"]["timeout_seconds"] == 60
    assert d["limits"]["can_cancel"] is True

    m2 = JobManifest.from_dict(d)
    assert m2.job_id == m.job_id
    assert m2.limits.memory_budget_mb == 2048


def test_active_job_execution_and_events(tmp_path: Path) -> None:
    script = tmp_path / "dummy_worker.py"
    script.write_text(
        "import json, sys\n"
        "sys.stdout.write(json.dumps({'type':'STARTED','job_id':'j1'}) + '\\n')\n"
        "sys.stdout.write(json.dumps({'type':'PROGRESS','completed':1,'total':2}) + '\\n')\n"
        "sys.stdout.write(json.dumps({'type':'SUCCEEDED','manifest':'ok.json'}) + '\\n')\n"
        "sys.stdout.flush()\n"
    )
    manifest = JobManifest(
        job_id="j1",
        project_id="p1",
        project_revision=1,
        tool="dummy.tool",
        limits=JobLimits(timeout_seconds=10, can_cancel=True),
    )
    job = ActiveJob(manifest, [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    code = job.wait(timeout=5)
    assert code == 0
    assert job.status == "COMPLETED"
    types = [e["type"] for e in job.events]
    assert "STARTED" in types
    assert "PROGRESS" in types
    assert "SUCCEEDED" in types


def test_active_job_cancellation(tmp_path: Path) -> None:
    script = tmp_path / "long_worker.py"
    script.write_text(
        "import time, sys\n"
        "sys.stdout.write('STARTED\\n')\n"
        "sys.stdout.flush()\n"
        "time.sleep(30)\n"
    )
    manifest = JobManifest(
        job_id="j_cancel",
        project_id="p1",
        project_revision=1,
        tool="long.tool",
        limits=JobLimits(timeout_seconds=20, can_cancel=True),
    )
    job = ActiveJob(manifest, [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    time.sleep(0.3)
    job.cancel()
    assert job.status == "CANCELLED"
    with pytest.raises(JobCancelledError):
        job.wait()


def test_orchestrator_state_transitions() -> None:
    wf = WorkflowInstance("wf-001", "p-001", "CREATED")
    wf.transition_to("RUNNING")
    _assert_workflow_state(wf, "RUNNING")
    wf.transition_to("PAUSING")
    wf.transition_to("PAUSED")
    wf.transition_to("RESUMING")
    wf.transition_to("RUNNING")
    wf.transition_to("COMPLETED")
    _assert_workflow_state(wf, "COMPLETED")

    # Illegal transition from terminal COMPLETED
    with pytest.raises(ValueError, match="ILLEGAL_WORKFLOW_TRANSITION"):
        wf.transition_to("RUNNING")


def test_orchestrator_decision_logic() -> None:
    # 1. Uncalibrated
    c1 = WorkflowContext(project_id="p", scale_verified=False)
    assert choose_next_action(c1) == "REQUEST_CALIBRATION"

    # 2. Hard constraint conflicts
    c2 = WorkflowContext(project_id="p", scale_verified=True, has_hard_constraint_conflicts=True)
    assert choose_next_action(c2) == "RESOLVE_CONSTRAINTS"

    # 3. Unresolved critical geometry with analysis available
    c3 = WorkflowContext(project_id="p", scale_verified=True, has_unresolved_critical_geometry=True, has_useful_untried_analysis=True)
    assert choose_next_action(c3) == "RUN_GEOMETRY_ANALYSIS"

    # 4. Unresolved critical geometry without analysis -> Ask user
    c4 = WorkflowContext(project_id="p", scale_verified=True, has_unresolved_critical_geometry=True, has_useful_untried_analysis=False)
    assert choose_next_action(c4) == "ASK_USER"

    # 5. Missing hypotheses
    c5 = WorkflowContext(project_id="p", scale_verified=True, hypotheses=[])
    assert choose_next_action(c5) == "GENERATE_HYPOTHESES"

    # 6. Missing CAD candidates
    c6 = WorkflowContext(project_id="p", scale_verified=True, hypotheses=[{"id": "h1"}], cad_candidates=[])
    assert choose_next_action(c6) == "BUILD_CAD_CANDIDATES"

    # 7. Unoptimized candidates
    c7 = WorkflowContext(project_id="p", scale_verified=True, hypotheses=[{"id": "h1"}], cad_candidates=[{"id": "c1"}], has_unoptimized_candidates=True)
    assert choose_next_action(c7) == "OPTIMIZE_CANDIDATES"

    # 8. Unvalidated candidates
    c8 = WorkflowContext(project_id="p", scale_verified=True, hypotheses=[{"id": "h1"}], cad_candidates=[{"id": "c1"}], has_unvalidated_candidates=True)
    assert choose_next_action(c8) == "VALIDATE_CANDIDATES"

    # 9. Recoverable failures
    c9 = WorkflowContext(project_id="p", scale_verified=True, hypotheses=[{"id": "h1"}], cad_candidates=[{"id": "c1"}], has_recoverable_failures=True)
    assert choose_next_action(c9) == "DIAGNOSE_AND_REPAIR"

    # 10. All satisfied -> Final review
    c10 = WorkflowContext(project_id="p", scale_verified=True, hypotheses=[{"id": "h1"}], cad_candidates=[{"id": "c1"}])
    assert choose_next_action(c10) == "FINAL_REVIEW"


def test_api_workflow_lifecycle_and_events(tmp_path: Path) -> None:
    ws = tmp_path / "workspace"
    token = "wf-test-token-" + ("W" * 40)
    app = create_app(ws, token)
    c = TestClient(app, base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create project
    pr = c.post("/api/v1/projects", json={"name": "Workflow E2E Test"}, headers=headers)
    assert pr.status_code == 201, pr.text
    pid = pr.json()["id"]

    # 2. Check events
    evs = c.get(f"/api/v1/projects/{pid}/events", headers=headers)
    assert evs.status_code == 200
    assert len(evs.json()) >= 1
    assert evs.json()[0]["type"] == "PROJECT_CREATED"

    # 3. Create workflow (should start at REQUEST_CALIBRATION since no scale is confirmed)
    wf_res = c.post(f"/api/v1/projects/{pid}/workflows", json={"workflow_type": "REVERSE_ENGINEERING", "parameters": {}}, headers=headers)
    assert wf_res.status_code == 201, wf_res.text
    wf_data = wf_res.json()
    wid = wf_data["id"]
    assert wf_data["status"] == "RUNNING"
    assert wf_data["current_step"] == "REQUEST_CALIBRATION"

    # 4. List workflows
    wf_list = c.get(f"/api/v1/projects/{pid}/workflows", headers=headers)
    assert wf_list.status_code == 200
    assert len(wf_list.json()) == 1
    assert wf_list.json()[0]["id"] == wid

    # 5. Pause workflow
    pause_res = c.post(f"/api/v1/workflows/{wid}/pause", headers=headers)
    assert pause_res.status_code == 200
    assert pause_res.json()["status"] == "PAUSED"

    # 6. Resume workflow
    res_res = c.post(f"/api/v1/workflows/{wid}/resume", headers=headers)
    assert res_res.status_code == 200
    assert res_res.json()["status"] == "RUNNING"

    # 7. Cancel workflow
    cancel_res = c.post(f"/api/v1/workflows/{wid}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"

    # 8. Cancelling already terminal workflow returns 409
    cancel_again = c.post(f"/api/v1/workflows/{wid}/cancel", headers=headers)
    assert cancel_again.status_code == 409

    # 9. Test questions endpoint and resolution
    from scan2cad_recovery.store import Store
    st = Store(ws)
    with st.connect() as db_c:
        db_c.execute(
            "INSERT INTO questions(id, project_id, workflow_id, prompt, status, options, created_at) VALUES(?,?,?,?,?,?,?)",
            ("q-001", pid, wid, "Confirm coordinate system orientation", "PENDING", json.dumps(["PART_LOCAL", "SCAN_RAW"]), "2026-11-07T12:00:00Z")
        )

    q_list = c.get(f"/api/v1/projects/{pid}/questions", headers=headers)
    assert q_list.status_code == 200
    assert len(q_list.json()) == 1
    assert q_list.json()[0]["id"] == "q-001"

    q_res = c.post("/api/v1/questions/q-001/resolve", json={"answer": "PART_LOCAL"}, headers=headers)
    assert q_res.status_code == 200
    assert q_res.json()["status"] == "RESOLVED"
    assert q_res.json()["answer"] == "PART_LOCAL"


def test_job_object_guard_and_active_job(tmp_path: Path) -> None:
    import subprocess
    from scan2cad_recovery.job_objects import JobObjectGuard
    guard = JobObjectGuard(memory_budget_mb=1024)
    if sys.platform == "win32":
        assert guard.job_handle is not None
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        try:
            assert guard.assign_process(proc.pid) is True
        finally:
            guard.close()
            assert guard.job_handle is None
            if proc.poll() is None:
                proc.kill()
    else:
        assert guard.job_handle is None

    # Test ActiveJob assigns guard when memory_budget_mb > 0
    script = tmp_path / "simple_worker.py"
    script.write_text("import sys\nsys.exit(0)\n")
    manifest = JobManifest(
        job_id="j_guard_test",
        project_id="p1",
        project_revision=1,
        tool="test.tool",
        parameters={},
        limits=JobLimits(timeout_seconds=5, memory_budget_mb=512, cpu_threads=1, can_cancel=True),
        output_directory=str(tmp_path),
    )
    job = ActiveJob(manifest=manifest, cmd=[sys.executable, str(script)], cwd=tmp_path)
    job.start()
    if sys.platform == "win32":
        assert job.job_guard is not None
    exit_code = job.wait(timeout=5)
    assert exit_code == 0
    assert job.status == "COMPLETED"
    assert job.job_guard is None
    completed_event = [e for e in job.events if e.get("type") == "COMPLETED"]
    assert len(completed_event) == 1
    if sys.platform == "win32":
        proc2 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        guard2 = JobObjectGuard(memory_budget_mb=512)
        try:
            assert guard2.assign_process(proc2.pid) is True
            stats = guard2.query_stats()
            assert "peak_process_memory_bytes" in stats
            assert stats["current_process_memory_limit_bytes"] == 512 * 1024 * 1024
        finally:
            guard2.close()
            if proc2.poll() is None:
                proc2.kill()


