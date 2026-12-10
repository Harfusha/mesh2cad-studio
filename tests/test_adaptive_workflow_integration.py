"""Integration tests for Wave W1 store-backed adaptive workflow, API resume, CAS checks, ActionKinds & parity."""
from __future__ import annotations

import json
from pathlib import Path
import socket
import threading
import time
from typing import Any, Literal, NoReturn

import cadquery as cq
import httpx
from fastapi.testclient import TestClient
import numpy as np
import pytest
import trimesh
import uvicorn

from scan2cad_recovery import mcp_server
from scan2cad_recovery.adaptive.contracts import (
    ActionKind,
    Candidate,
    CandidateRepresentation,
    BackendResult,
    ReconstructionRequest,
    TargetProfile,
    compute_geometry_hash,
)
from scan2cad_recovery.adaptive.decision.decision_engine import DecisionResponse
from scan2cad_recovery.adaptive.pipeline import AdaptiveReconstructionPipeline, _CLARIFICATION_SPECS
from scan2cad_recovery.adaptive.workflow_service import get_adaptive_workflow_status
from scan2cad_recovery.adaptive import workflow_service
from scan2cad_recovery.api import create_app
from scan2cad_recovery.cli import main as cli_main
from scan2cad_recovery.store import Store, ident, utc
from scan2cad_recovery.workflow_cli import main as workflow_cli_main

pytestmark = pytest.mark.integration

_PLATE_FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "synthetic_four_hole_plate.ply"
_TOKEN = "w1-adaptive-integration-token-32ch-min"
_AUTH_HEADERS = {"Authorization": f"Bearer {_TOKEN}", "Origin": "http://127.0.0.1:8000"}


def _wait_workflow_settled(
    client: TestClient | httpx.Client,
    pid: str,
    wid: str,
    timeout_s: float = 20.0,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    deadline = time.time() + timeout_s
    last: dict[str, Any] = {}
    while time.time() < deadline:
        resp = client.get(
            f"/api/v1/projects/{pid}/workflows/{wid}",
            headers=headers if headers is not None else _AUTH_HEADERS,
        )
        assert resp.status_code == 200, resp.text
        last = resp.json()
        if last.get("status") not in ("RUNNING",):
            return last
        time.sleep(0.15)
    raise AssertionError(f"Workflow {wid} did not settle within {timeout_s}s: {last}")


def _stop_decision(**_kwargs: Any) -> DecisionResponse:
    return DecisionResponse(
        selected_option=ActionKind.STOP.value, action_id="stop", backend_id="system",
    )


def test_adaptive_pipeline_applies_per_scan_scale_before_confirmed_registration() -> None:
    from scan2cad_recovery.adaptive.contracts import sha256_of_array

    primary = np.asarray([
        [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0],
        [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1], [.5, .5, .5], [.2, .3, .7],
    ], dtype=np.float32)
    extra = primary + np.asarray([2, 3, 4], dtype=np.float32)
    primary_transform = np.eye(4)
    primary_transform[:3, 3] = [100, 0, 0]
    extra_transform = np.eye(4)
    extra_transform[:3, 3] = [0, 200, 0]
    pipeline = AdaptiveReconstructionPipeline()
    setattr(pipeline.decision_engine, "decide_next_step", _stop_decision)
    result = pipeline.run(
        primary,
        scale_receipt={
            "asset_hash": sha256_of_array(primary), "scale": 10.0,
            "units": "mm", "status": "USER_CONFIRMED",
            "reference_id": "primary-mm", "verified": True,
        },
        primary_transform_to_part=primary_transform,
        primary_source_sha256="a" * 64,
        registration_workflow_id="registration-1",
        extra_scan_clouds=[extra * 2],
        extra_scan_transforms=[extra_transform],
        extra_scan_calibration_ids=["extra-mm"],
        extra_scan_source_hashes=["b" * 64],
        extra_scan_scale_mm=[20.0],
        max_steps=1,
    )

    assert result.evidence_map is not None
    measured = list(result.evidence_map.observations.values())
    np.testing.assert_allclose(
        measured[0].samples, primary * 10 + np.asarray([100, 0, 0], dtype=np.float32),
    )
    np.testing.assert_allclose(
        measured[1].samples, extra * 20 + np.asarray([0, 200, 0], dtype=np.float32),
    )
    assert measured[0].metadata["registration_workflow_id"] == "registration-1"
    assert measured[1].metadata["source_asset_sha256"] == "b" * 64


def test_adaptive_pipeline_preserves_float64_scan_precision_through_calibration() -> None:
    from scan2cad_recovery.adaptive.contracts import sha256_of_array

    offsets = np.arange(12, dtype=np.float64)[:, None] * [0.000123, 0.000234, 0.000345]
    points = np.asarray([1000.0, 2000.0, 3000.0]) + offsets
    transform = np.eye(4)
    transform[:3, 3] = [10.0, 20.0, 30.0]
    pipeline = AdaptiveReconstructionPipeline()
    setattr(pipeline.decision_engine, "decide_next_step", _stop_decision)

    result = pipeline.run(
        points,
        scale_receipt={
            "asset_hash": sha256_of_array(points), "scale": 1.5,
            "units": "mm", "status": "USER_CONFIRMED",
            "reference_id": "precision-mm", "verified": True,
        },
        primary_transform_to_part=transform,
        max_steps=1,
    )

    assert result.evidence_map is not None
    measured = result.evidence_map.observations[f"raw_scan_{sha256_of_array(points)[:12]}"]
    assert measured.samples.dtype == np.float64
    np.testing.assert_array_equal(measured.samples, points * 1.5 + transform[:3, 3])


def test_fallback_icp_preserves_precision_and_reports_applied_transform() -> None:
    from scan2cad_recovery.adaptive.pipeline import _icp_align_clouds

    target = np.random.default_rng(42).uniform(30_000, 30_005, size=(30, 3))
    angle = 0.015
    rotation = np.array([
        [np.cos(angle), -np.sin(angle), 0],
        [np.sin(angle), np.cos(angle), 0],
        [0, 0, 1],
    ])
    source = (target - target.mean(axis=0)) @ rotation.T + target.mean(axis=0) + 10
    aligned, transform, before, after = _icp_align_clouds(source, target)

    assert aligned.dtype == np.float64
    assert before > 1 and after < 1e-8
    np.testing.assert_allclose(
        aligned, source @ transform[:3, :3].T + transform[:3, 3], rtol=0, atol=1e-8,
    )


def test_adaptive_pipeline_checks_dimension_range_after_scale() -> None:
    from scan2cad_recovery.adaptive.contracts import sha256_of_array

    points = np.asarray(
        [[x, y, z] for x in np.linspace(0, 100_000, 10)
         for y in np.linspace(0, 80_000, 10) for z in (0, 10_000)],
        dtype=np.float32,
    )
    pipeline = AdaptiveReconstructionPipeline()
    setattr(pipeline.decision_engine, "decide_next_step", _stop_decision)

    result = pipeline.run(
        points,
        scale_receipt={
            "asset_hash": sha256_of_array(points), "scale": 0.001,
            "units": "mm", "status": "USER_CONFIRMED", "reference_id": "mm",
            "verified": True,
        },
        max_steps=1,
    )

    assert result.status != "FAILED"
    assert result.evidence_map is not None
    measured = next(iter(result.evidence_map.observations.values())).samples
    np.testing.assert_allclose(measured.max(axis=0) - measured.min(axis=0), [100, 80, 10])


def test_adaptive_pipeline_keeps_unconsumed_object_intent_in_review() -> None:
    from scan2cad_recovery.adaptive.contracts import sha256_of_array

    points = np.random.default_rng(7).uniform(-5, 5, size=(100, 3)).astype(np.float32)
    pipeline = AdaptiveReconstructionPipeline()

    def request_intent(**_kwargs: Any) -> DecisionResponse:
        return DecisionResponse(
            selected_option=ActionKind.REQUEST_INTENT.value,
            action_id="intent", backend_id="question_engine",
        )

    setattr(pipeline.decision_engine, "decide_next_step", request_intent)
    result = pipeline.run(
        points,
        scale_receipt={
            "asset_hash": sha256_of_array(points), "scale": 1.0,
            "units": "mm", "status": "USER_CONFIRMED",
            "reference_id": "test-mm", "verified": True,
        },
        max_steps=1,
    )
    assert result.status == "REVIEW_REQUIRED"
    assert result.clarification_request is None
    assert result.diagnostics["unsupported_action"] == (
        "OBJECT_INTENT_UNSUPPORTED_NO_GEOMETRY_CONSUMER"
    )


def test_f011_f012_f023_f057_http_workflow_question_cas_and_resume(
    tmp_path: Path, adaptive_reconstruction_ram: None
) -> None:
    """F-011, F-012, F-023, F-057: Real worker execution, DB calibration gate, CAS & non-skip enforcement."""
    data_dir = tmp_path / "data"
    app = create_app(data_dir, token=_TOKEN)

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        # 1. Create project
        p_resp = client.post("/api/v1/projects", json={"name": "Adaptive W1 Part"}, headers=_AUTH_HEADERS)
        assert p_resp.status_code == 201
        pid = p_resp.json()["id"]
        rev = p_resp.json()["revision"]

        # 2. Start adaptive workflow WITHOUT scan -> must NOT query non-existent `scans` table; returns WAITING_FOR_INPUT
        wf_empty = client.post(
            f"/api/v1/projects/{pid}/workflows",
            json={"workflow_type": "ADAPTIVE_RECONSTRUCTION", "parameters": {"adaptive": True}},
            headers=_AUTH_HEADERS,
        )
        assert wf_empty.status_code == 201
        assert wf_empty.json()["status"] == "WAITING_FOR_INPUT"
        assert wf_empty.json()["next_action"] == "REQUEST_SCAN"

        # 3. Upload real scan fixture (uncalibrated!)
        up_resp = client.post(
            f"/api/v1/projects/{pid}/upload?expected_revision={rev}&filename=plate.ply",
            content=_PLATE_FIXTURE.read_bytes(),
            headers=_AUTH_HEADERS,
        )
        assert up_resp.status_code == 201
        rev = up_resp.json()["revision"]

        # 4. Launch real adaptive workflow -> F-012 uncalibrated asset halts in WAITING_FOR_INPUT (MARKER, can_skip=False)
        wf_resp = client.post(
            f"/api/v1/projects/{pid}/workflows",
            json={"workflow_type": "ADAPTIVE_RECONSTRUCTION", "parameters": {"profile": "QUICK", "max_steps": 3}},
            headers=_AUTH_HEADERS,
        )
        assert wf_resp.status_code == 201
        wid = wf_resp.json()["id"]

        settled = _wait_workflow_settled(client, pid, wid)
        assert settled["status"] == "WAITING_FOR_INPUT"
        assert settled["quality_metrics"]["residuals_rms_mm"] is None
        assert len(settled["pending_questions"]) == 1
        q_item = settled["pending_questions"][0]
        qid = q_item["id"]
        assert q_item["options"]["accepted_input_kind"] == "MARKER"
        assert q_item["options"]["can_skip"] is False

        # 5. F-057: Skip attempt on can_skip=False MUST fail with 409 Conflict
        skip_resp = client.post(
            f"/api/v1/questions/{qid}/resolve",
            json={"answer": "__SKIP__", "expected_revision": rev},
            headers=_AUTH_HEADERS,
        )
        assert skip_resp.status_code == 409

        # 6. F-023: Stale expected_revision MUST fail with 409 Conflict
        stale_resp = client.post(
            f"/api/v1/questions/{qid}/resolve",
            json={
                "answer": json.dumps({"scale": 1.0, "reference_id": "caliper_01", "units": "mm"}),
                "expected_revision": max(0, rev - 1),
            },
            headers=_AUTH_HEADERS,
        )
        assert stale_resp.status_code == 409

        # 7. Resolve with current revision -> resumes background worker & produces verified artifacts
        ok_resp = client.post(
            f"/api/v1/projects/{pid}/questions/{qid}/resolve" if False else f"/api/v1/questions/{qid}/resolve",
            json={
                "answer": json.dumps({"scale": 1.0, "reference_id": "caliper_01", "units": "mm"}),
                "expected_revision": rev,
            },
            headers=_AUTH_HEADERS,
        )
        assert ok_resp.status_code == 200
        resumed = _wait_workflow_settled(client, pid, wid, timeout_s=30.0)
        assert resumed["status"] in ("COMPLETED", "REVIEW_REQUIRED")
        assert resumed["candidate_id"] and resumed["candidate_id"].startswith("cad-")
        assert resumed["action_trace"]

        # Verify artifacts stored & accessible via canonical /cad/candidates endpoint
        cands_resp = client.get(f"/api/v1/projects/{pid}/cad/candidates", headers=_AUTH_HEADERS)
        assert cands_resp.status_code == 200
        rows = cands_resp.json()
        assert any(r["candidate_id"] == resumed["candidate_id"] for r in rows)

        # Verify checkpoints persisted on disk
        ckpt_dir = data_dir / "adaptive-jobs" / pid / wid
        assert any(ckpt_dir.rglob("*.s2ccp")) or any(ckpt_dir.rglob("*.jsonl"))


@pytest.mark.parametrize(
    ("resume_via", "expected_mode"),
    [
        ("rest", "REUSED_CANDIDATE"),
        ("mcp", "REUSED_CANDIDATE"),
        ("cli", "REUSED_CANDIDATE"),
        ("mcp_checkpoint", "RESUME_FROM_CHECKPOINT"),
        ("mcp_no_checkpoint", "RESTART_FROM_SOURCE"),
    ],
)
def test_f067_restart_recovery_and_no_duplicate_candidates(
    tmp_path: Path,
    adaptive_reconstruction_ram: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    resume_via: Literal["rest", "mcp", "cli", "mcp_checkpoint", "mcp_no_checkpoint"],
    expected_mode: Literal["REUSED_CANDIDATE", "RESUME_FROM_CHECKPOINT", "RESTART_FROM_SOURCE"],
) -> None:
    """F-067: REST/MCP/CLI report candidate reuse, checkpoint resume, and source restart accurately."""
    data_dir = tmp_path / "data_restart"
    app1 = create_app(data_dir, token=_TOKEN)
    with TestClient(app1, base_url="http://127.0.0.1:8000") as client1:
        p_data = client1.post("/api/v1/projects", json={"name": "Restart Test"}, headers=_AUTH_HEADERS).json()
        pid = p_data["id"]
        rev = p_data["revision"]
        up_resp = client1.post(
            f"/api/v1/projects/{pid}/upload?expected_revision={rev}&filename=plate.ply",
            content=_PLATE_FIXTURE.read_bytes(),
            headers=_AUTH_HEADERS,
        )
        assert up_resp.status_code == 201
        up = up_resp.json()
        aid = up["asset_id"]
        rev = up["revision"]
        cal = client1.post(
            f"/api/v1/projects/{pid}/calibrate",
            json={
                "asset_id": aid,
                "expected_revision": rev,
                "scale_mm_per_source_unit": 1.0,
                "reference_id": "cmm_bar_01",
                "user_confirmed": True,
            },
            headers=_AUTH_HEADERS,
        )
        assert cal.status_code == 200
        interrupted_before_publish = resume_via in ("mcp_checkpoint", "mcp_no_checkpoint")
        original_export = workflow_service._export_candidate_to_files
        if interrupted_before_publish:
            def fail_candidate_export(*_args: Any, **_kwargs: Any) -> NoReturn:
                raise RuntimeError("simulated interruption before candidate publication")

            monkeypatch.setattr(workflow_service, "_export_candidate_to_files", fail_candidate_export)
        wf = client1.post(
            f"/api/v1/projects/{pid}/workflows",
            json={"workflow_type": "ADAPTIVE_RECONSTRUCTION", "parameters": {"max_steps": 3}},
            headers=_AUTH_HEADERS,
        ).json()
        wid = wf["id"]
        first_res = _wait_workflow_settled(client1, pid, wid, timeout_s=30.0)
        if interrupted_before_publish:
            assert first_res["status"] == "FAILED_TERMINAL"
            monkeypatch.setattr(workflow_service, "_export_candidate_to_files", original_export)
        else:
            assert first_res["candidate_id"]

    ckpt_dir = data_dir / "adaptive-jobs" / pid / wid
    assert any(ckpt_dir.rglob("*.s2ccp")) or any(ckpt_dir.rglob("*.jsonl"))

    # Inject simulated mid-run RUNNING status before creating restarted FastAPI app
    store = Store(data_dir)
    with store.transaction() as c:
        row = c.execute("SELECT payload FROM workflows WHERE id=?", (wid,)).fetchone()
        payload = json.loads(row["payload"])
        payload["resume_mode"] = "PENDING"
        c.execute(
            "UPDATE workflows SET status='RUNNING', payload=? WHERE id=?",
            (json.dumps(payload, sort_keys=True), wid),
        )

    app2 = create_app(data_dir, token=_TOKEN)
    server: uvicorn.Server | None = None
    listener: socket.socket | None = None
    thread: threading.Thread | None = None
    if resume_via == "cli":
        server = uvicorn.Server(uvicorn.Config(app2, log_level="error", access_log=False))
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(16)
        endpoint = f"http://127.0.0.1:{listener.getsockname()[1]}"
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        client_context = httpx.Client(base_url=endpoint, timeout=10, trust_env=False)
    else:
        client_context = TestClient(app2, base_url="http://127.0.0.1:8000")
    try:
        if server is not None:
            deadline = time.monotonic() + 10
            assert thread is not None
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
        with client_context as client2:
            headers = {**_AUTH_HEADERS, "Origin": str(client2.base_url).rstrip("/")}
            st_response = client2.get(f"/api/v1/projects/{pid}/workflows/{wid}", headers=headers)
            assert st_response.status_code == 200, st_response.text
            st_after_restart = st_response.json()
            assert st_after_restart["status"] == "INTERRUPTED"
            assert st_after_restart["resume_mode"] is None

            before_cids = {
                r["candidate_id"]
                for r in client2.get(f"/api/v1/projects/{pid}/cad/candidates", headers=headers).json()
            }
            if resume_via == "cli":
                monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", _TOKEN)
                assert workflow_cli_main([
                    "resume", wid, "--endpoint", endpoint, "--project", pid,
                ]) == 0
                resume_result = json.loads(capsys.readouterr().out)
                assert resume_result["http_status"] == 200
                assert resume_result["body"]["resume_mode"] == "PENDING"
            elif resume_via == "rest":
                res_btn = client2.post(f"/api/v1/projects/{pid}/workflows/{wid}/resume", headers=headers)
                assert res_btn.status_code == 200
                resume_result = res_btn.json()
                assert resume_result["resume_mode"] == "PENDING"
            else:
                if resume_via == "mcp_no_checkpoint":
                    for checkpoint in ckpt_dir.rglob("*"):
                        if checkpoint.is_file():
                            checkpoint.unlink()
                old_data_dir, old_store_inst = mcp_server._data_dir, mcp_server._store_instance
                try:
                    mcp_server._data_dir = data_dir
                    mcp_server._store_instance = store
                    resume_result = mcp_server.adaptive_workflow_resume(pid, wid)
                finally:
                    mcp_server._data_dir = old_data_dir
                    mcp_server._store_instance = old_store_inst
            resumed = _wait_workflow_settled(client2, pid, wid, timeout_s=30.0, headers=headers)
            after_cids = {
                r["candidate_id"]
                for r in client2.get(f"/api/v1/projects/{pid}/cad/candidates", headers=headers).json()
            }
    finally:
        if server is not None:
            server.should_exit = True
            assert thread is not None and listener is not None
            thread.join(timeout=10)
            listener.close()
            assert not thread.is_alive(), "CLI test Uvicorn server did not stop within 10 seconds"
        if interrupted_before_publish:
            assert resumed["candidate_id"] in after_cids
            assert len(after_cids - before_cids) == 1
        else:
            assert resumed["candidate_id"] == first_res["candidate_id"]
            assert before_cids == after_cids
        assert resumed["resume_mode"] == expected_mode
        if resume_via in ("mcp", "mcp_checkpoint", "mcp_no_checkpoint"):
            assert resume_result["resume_mode"] == expected_mode


@pytest.mark.parametrize("run_async", [False, True])
def test_adaptive_resume_failure_clears_pending_mode_and_fails_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run_async: bool
) -> None:
    now = utc()
    store = Store(tmp_path / "resume_failure")
    with store.transaction() as c:
        c.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-resume-failure", "Resume failure", 1, now),
        )
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "workflow-resume-failure", "project-resume-failure", "ADAPTIVE_RECONSTRUCTION",
                "INTERRUPTED", "INTERRUPTED", "{}", now, now,
            ),
        )

    def fail_worker(*_args: Any, **_kwargs: Any) -> NoReturn:
        raise RuntimeError("simulated resume failure")

    monkeypatch.setattr(workflow_service, "run_adaptive_workflow_worker", fail_worker)
    if run_async:
        result = workflow_service.resume_adaptive_workflow(
            store, "project-resume-failure", "workflow-resume-failure", run_async=True,
            reconstruction_threads={},
        )
        assert result["resume_mode"] == "PENDING"
        deadline = time.time() + 5
        while time.time() < deadline:
            status = get_adaptive_workflow_status(store, "project-resume-failure", "workflow-resume-failure")
            if status["status"] == "FAILED_TERMINAL":
                break
            time.sleep(0.01)
    else:
        with pytest.raises(RuntimeError, match="simulated resume failure"):
            workflow_service.resume_adaptive_workflow(
                store, "project-resume-failure", "workflow-resume-failure", run_async=False,
            )
        status = get_adaptive_workflow_status(store, "project-resume-failure", "workflow-resume-failure")

    assert status["status"] == "FAILED_TERMINAL"
    assert status["current_step"] == "FAILED_TERMINAL"
    assert status["resume_mode"] is None


@pytest.mark.parametrize(
    "action,requested_status,settled_status",
    [
        ("pause", "PAUSE_REQUESTED", "PAUSED"),
        ("cancel", "CANCEL_REQUESTED", "CANCELLED"),
    ],
)
def test_project_scoped_adaptive_control_stops_worker_at_checkpoint(
    fixture_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
    action: Literal["pause", "cancel"],
    requested_status: Literal["PAUSE_REQUESTED", "CANCEL_REQUESTED"],
    settled_status: Literal["PAUSED", "CANCELLED"],
) -> None:
    from test_quest_capture import _project

    from scan2cad_recovery.adaptive.pipeline import AdaptivePipelineResult

    client, _ = fixture_client
    _, project_id, _ = _project(fixture_client)
    entered_pipeline = threading.Event()
    release_pipeline = threading.Event()
    resume_values: list[bool] = []

    def controlled_run(
        _pipeline: AdaptiveReconstructionPipeline, **kwargs: Any
    ) -> AdaptivePipelineResult:
        resume_values.append(kwargs["resume_from_checkpoint"])
        if not kwargs["resume_from_checkpoint"]:
            entered_pipeline.set()
            assert release_pipeline.wait(5)
            kwargs["on_step_checkpoint"](1, "TEST_CHECKPOINT", [], None)
            raise AssertionError("checkpoint callback should stop the worker")
        return AdaptivePipelineResult(
            status="REVIEW_REQUIRED",
            action_trace=["TEST_RESUMED"],
            diagnostics={"checkpoint_resumed": True},
        )

    monkeypatch.setattr(AdaptiveReconstructionPipeline, "run", controlled_run)
    created = client.post(
        f"/api/v1/projects/{project_id}/workflows",
        json={"workflow_type": "ADAPTIVE_RECONSTRUCTION", "parameters": {}},
    )
    assert created.status_code == 201, created.text
    workflow_id = created.json()["id"]
    assert entered_pipeline.wait(5)
    try:
        response = client.post(
            f"/api/v1/projects/{project_id}/workflows/{workflow_id}/{action}"
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == requested_status
    finally:
        release_pipeline.set()

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(
            f"/api/v1/projects/{project_id}/workflows/{workflow_id}"
        ).json()["status"]
        if status == settled_status:
            break
        time.sleep(0.01)
    assert status == settled_status
    candidates = client.get(
        f"/api/v1/projects/{project_id}/cad/candidates"
    ).json()
    assert candidates == []

    if action == "pause":
        response = client.post(
            f"/api/v1/projects/{project_id}/workflows/{workflow_id}/resume"
        )
        assert response.status_code == 200, response.text
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get(
                f"/api/v1/projects/{project_id}/workflows/{workflow_id}"
            ).json()["status"]
            if status == "REVIEW_REQUIRED":
                break
            time.sleep(0.01)
        assert status == "REVIEW_REQUIRED"
        assert resume_values == [False, True]


def test_adaptive_resume_waits_for_previous_checkpoint_worker_to_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = utc()
    store = Store(tmp_path / "resume_after_pause")
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-paused", "Paused", 1, now),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "workflow-paused", "project-paused", "ADAPTIVE_RECONSTRUCTION",
                "PAUSED", "PAUSED_AT_CHECKPOINT", '{"mode":"ADAPTIVE_RECONSTRUCTION"}', now, now,
            ),
        )
    worker_stopped = threading.Event()

    def stop_previous_worker() -> None:
        time.sleep(0.1)
        worker_stopped.set()

    previous_worker = threading.Thread(target=stop_previous_worker)
    previous_worker.start()
    worker_observations: list[bool] = []

    def run_worker(*_args: Any, **_kwargs: Any) -> dict[str, str]:
        worker_observations.append(previous_worker.is_alive())
        return {"workflow_id": "workflow-paused", "status": "REVIEW_REQUIRED"}

    monkeypatch.setattr(workflow_service, "run_adaptive_workflow_worker", run_worker)

    result = workflow_service.resume_adaptive_workflow(
        store,
        "project-paused",
        "workflow-paused",
        reconstruction_threads={"workflow-paused": previous_worker},
        run_async=False,
    )

    assert worker_stopped.is_set()
    assert worker_observations == [False]
    assert result["status"] == "REVIEW_REQUIRED"


@pytest.mark.parametrize(
    "requested_status,expected_status",
    [("PAUSE_REQUESTED", "PAUSED"), ("CANCEL_REQUESTED", "CANCELLED")],
)
def test_adaptive_worker_failure_settles_pending_stop_request(
    tmp_path: Path,
    requested_status: Literal["PAUSE_REQUESTED", "CANCEL_REQUESTED"],
    expected_status: Literal["PAUSED", "CANCELLED"],
) -> None:
    now = utc()
    store = Store(tmp_path / "stop_failure")
    payload = {
        "mode": "ADAPTIVE_RECONSTRUCTION",
        "pause_requested": requested_status == "PAUSE_REQUESTED",
        "cancel_requested": requested_status == "CANCEL_REQUESTED",
    }
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-stop", "Stop", 1, now),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "workflow-stop", "project-stop", "ADAPTIVE_RECONSTRUCTION",
                requested_status, "EXECUTE_ADAPTIVE_PIPELINE",
                json.dumps(payload), now, now,
            ),
        )

    workflow_service._record_adaptive_worker_failure(
        store, "project-stop", "workflow-stop", RuntimeError("failed step")
    )

    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", ("workflow-stop",)
        ).fetchone()
    assert row["status"] == expected_status
    assert "pause_requested" not in json.loads(row["payload"])
    assert "cancel_requested" not in json.loads(row["payload"])


def test_adaptive_workflow_does_not_publish_after_project_revision_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    adaptive_reconstruction_ram: None,
) -> None:
    data_dir = tmp_path / "stale_inputs"
    exported = threading.Event()
    continue_publish = threading.Event()
    real_export = workflow_service._export_candidate_to_files

    def pause_after_export(*args: Any, **kwargs: Any) -> Any:
        result = real_export(*args, **kwargs)
        exported.set()
        assert continue_publish.wait(30), "test did not release candidate publication"
        return result

    monkeypatch.setattr(workflow_service, "_export_candidate_to_files", pause_after_export)
    app = create_app(data_dir, token=_TOKEN)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        project = client.post("/api/v1/projects", json={"name": "Stale Inputs"}, headers=_AUTH_HEADERS).json()
        pid, revision = project["id"], project["revision"]
        upload = client.post(
            f"/api/v1/projects/{pid}/upload?expected_revision={revision}&filename=plate.ply",
            content=_PLATE_FIXTURE.read_bytes(), headers=_AUTH_HEADERS,
        )
        assert upload.status_code == 201
        asset_id, revision = upload.json()["asset_id"], upload.json()["revision"]
        calibration = client.post(
            f"/api/v1/projects/{pid}/calibrate",
            json={"asset_id": asset_id, "expected_revision": revision,
                  "scale_mm_per_source_unit": 1.0, "reference_id": "cmm_bar_01",
                  "user_confirmed": True},
            headers=_AUTH_HEADERS,
        )
        assert calibration.status_code == 200
        revision = calibration.json()["revision"]
        workflow = client.post(
            f"/api/v1/projects/{pid}/workflows",
            json={"workflow_type": "ADAPTIVE_RECONSTRUCTION", "parameters": {"max_steps": 3}},
            headers=_AUTH_HEADERS,
        ).json()
        assert exported.wait(30), "workflow did not reach candidate publication"

        changed = client.post(
            f"/api/v1/projects/{pid}/constraints",
            json={"expected_revision": revision, "type": "HARD", "target": "extent_x_mm",
                  "operator": "==", "value": 50},
            headers=_AUTH_HEADERS,
        )
        assert changed.status_code == 201
        continue_publish.set()

        status = _wait_workflow_settled(client, pid, workflow["id"], timeout_s=30.0)
        assert status["status"] == "FAILED_TERMINAL"
        assert client.get(f"/api/v1/projects/{pid}/cad/candidates", headers=_AUTH_HEADERS).json() == []


def test_f031_f069_f070_action_handlers_prior_candidates_and_rollback() -> None:
    """F-031, F-069, F-070: Every ActionKind executable, ICP retry register works, REFINE_LOCAL rolls back regressions."""
    # F-031: Verify every ActionKind enum member has a defined dispatch path
    handled_non_backend = set(_CLARIFICATION_SPECS.keys()) | {
        ActionKind.RETRY_REGISTER.value,
        ActionKind.VALIDATE.value,
        ActionKind.EXPORT_REVIEW.value,
        ActionKind.STOP.value,
    }
    backend_dispatched = {
        ActionKind.RUN_BACKEND.value,
        ActionKind.GENERATE_HYPOTHESES.value,
        ActionKind.SEGMENT_FEATURES.value,
        ActionKind.REFINE_LOCAL.value,
    }
    explicitly_unsupported = {ActionKind.REQUEST_INTENT.value}
    assert {e.value for e in ActionKind}.issubset(
        handled_non_backend | backend_dispatched | explicitly_unsupported
    )
    assert ActionKind.REQUEST_INTENT.value not in _CLARIFICATION_SPECS

    # Test RETRY_REGISTER ICP alignment + REFINE_LOCAL rollback preserving best_validated (F-070)
    box_mesh = trimesh.creation.box(extents=[20.0, 20.0, 10.0])
    pts, _ = trimesh.sample.sample_surface_even(box_mesh, count=600)
    pts = np.asarray(pts, dtype=np.float32)
    shifted_pts = (pts + np.array([1.2, -0.8, 0.5], dtype=np.float32)).astype(np.float32)

    from scan2cad_recovery.adaptive.contracts import sha256_of_array
    sr = {
        "asset_hash": sha256_of_array(pts),
        "scale": 1.0,
        "units": "mm",
        "status": "USER_CONFIRMED",
        "reference_id": "test_ref",
        "verified": True,
    }
    good_cq = cq.Workplane("XY").box(20.0, 20.0, 10.0).val()
    good_seed = Candidate(
        id="seed_good_box",
        representation=CandidateRepresentation.BREP_SOLID,
        geometry_hash=compute_geometry_hash(good_cq),
        geometry_ref=good_cq,
        is_solid=True,
        confidence=0.9,
    )

    pipe = AdaptiveReconstructionPipeline()
    bad_refine_mesh = trimesh.creation.box(extents=[40.0, 40.0, 40.0])
    bad_refine_mesh.apply_translation([25.0, 0.0, 0.0])

    seq = iter([
        DecisionResponse(selected_option=ActionKind.RETRY_REGISTER.value, action_id="a_icp", backend_id="icp_registrar"),
        DecisionResponse(selected_option=ActionKind.REFINE_LOCAL.value, action_id="a_ref", backend_id="dual_contouring"),
        DecisionResponse(selected_option=ActionKind.STOP.value, action_id="a_stop", backend_id="system"),
    ])
    def next_action(*_args: Any, **_kwargs: Any) -> DecisionResponse:
        return next(seq)

    def bad_refine_backend(
        backend_id: str, request: ReconstructionRequest
    ) -> BackendResult:
        return BackendResult(
            backend_id=backend_id,
            status="SUCCESS",
            candidates=[
                Candidate(
                    id="cand_bad_regression",
                    region_ids=[region.id for region in request.target_regions],
                    representation=CandidateRepresentation.ORGANIC_MESH,
                    geometry_hash=compute_geometry_hash(bad_refine_mesh),
                    geometry_ref=bad_refine_mesh,
                    is_solid=True,
                    confidence=0.99,
                )
            ],
        )

    setattr(pipe.decision_engine, "decide_next_step", next_action)
    setattr(pipe.registry, "execute_backend", bad_refine_backend)

    res = pipe.run(
        scan_points=pts,
        scale_receipt=sr,
        profile=TargetProfile.BALANCED,
        max_steps=4,
        extra_scan_clouds=[shifted_pts],
        existing_candidates=[good_seed],
    )
    assert any(r.backend_id == "icp_registrar" and r.status == "SUCCESS" for r in res.execution_receipts)
    assert res.diagnostics.get("rollbacks", 0) >= 1
    assert res.active_candidate is not None
    assert res.active_candidate.id == "seed_good_box"


def test_f080_and_sec02_http_mcp_cli_feature_parity_and_audit_log(
    tmp_path: Path, adaptive_reconstruction_ram: None
) -> None:
    """F-080 & §0.2: CLI --adaptive and MCP adaptive_workflow_* share unified service & log local audit trail."""
    # 1. CLI --adaptive execution on same fixture
    cli_out = tmp_path / "cli_out"
    rc = cli_main([
        str(_PLATE_FIXTURE),
        "--output", str(cli_out),
        "--scale-mm-per-source-unit", "1.0",
        "--reference-id", "cli_ref_01",
        "--confirm-scale",
        "--confirm-cad",
        "--adaptive",
    ])
    assert rc == 0
    assert (cli_out / "model.step").is_file()
    assert b"ISO-10303-21;" in (cli_out / "model.step").read_bytes()
    assert (cli_out / "lineage.json").is_file()

    # 2. MCP scoped tools parity + local audit log check
    mcp_dir = tmp_path / "mcp_data"
    store = Store(mcp_dir)
    old_data_dir = mcp_server._data_dir
    old_store_inst = mcp_server._store_instance
    mcp_server._data_dir = mcp_dir
    mcp_server._store_instance = store
    try:
        pid = ident("project")
        aid = ident("asset")
        rel = f"raw/{aid}.ply"
        with store.transaction() as c:
            c.execute("INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)", (pid, "MCP Part", 1, utc()))
            dig = store.publish(pid, rel, _PLATE_FIXTURE)
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (aid, pid, "ply", rel, dig, _PLATE_FIXTURE.name, utc()),
            )
            c.execute(
                "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                (aid, pid, 1.0, "mcp_calib_01", utc(), json.dumps({"status": "USER_CONFIRMED"})),
            )
        start_out = mcp_server.adaptive_workflow_start(pid, profile="QUICK", max_steps=3, asset_id=aid)
        assert start_out["candidate_id"] and start_out["candidate_id"].startswith("cad-")
        wid = start_out["workflow_id"]
        status_out = mcp_server.adaptive_workflow_status(pid, wid)
        assert status_out["candidate_id"] == start_out["candidate_id"]
        audit_file = mcp_dir / "mcp_access_audit.jsonl"
        assert audit_file.is_file()
        lines = [json.loads(line) for line in audit_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert len(lines) >= 2
        assert lines[0]["scope"] == "structured_metadata"
    finally:
        mcp_server._data_dir = old_data_dir
        mcp_server._store_instance = old_store_inst
