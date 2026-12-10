from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from scan2cad_recovery.store import Store


pytestmark = pytest.mark.integration


def test_rest_lifecycle_routes_are_scoped_by_workflow_family(tmp_path: Path) -> None:
    from scan2cad_recovery.api import create_app

    app = create_app(tmp_path / "data", "lifecycle-contract-token-0123456789abcdef")
    paths = set(app.openapi()["paths"])

    assert "/api/v1/workflows/{wid}/pause" in paths
    assert "/api/v1/workflows/{wid}/resume" in paths
    assert "/api/v1/workflows/{wid}/cancel" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/resume" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/pause" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/cancel" in paths


@pytest.mark.parametrize(
    "action,expected_status,flag",
    [
        ("pause", "PAUSE_REQUESTED", "pause_requested"),
        ("cancel", "CANCEL_REQUESTED", "cancel_requested"),
    ],
)
@pytest.mark.parametrize(
    "workflow_id,workflow_type,payload",
    [
        ("wf-adaptive", "ADAPTIVE_RECONSTRUCTION", '{"mode":"ADAPTIVE_RECONSTRUCTION"}'),
        ("wf-adaptive-mode", "DESIGN_AROUND", '{"mode":"ADAPTIVE_RECONSTRUCTION"}'),
    ],
)
def test_project_scoped_adaptive_pause_and_cancel_request_safe_checkpoint(
    tmp_path: Path,
    workflow_id: str,
    workflow_type: str,
    payload: str,
    action: str,
    expected_status: str,
    flag: str,
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET type=?,payload=? WHERE id=?",
            (workflow_type, payload, workflow_id),
        )
    token = "lifecycle-contract-token-0123456789abcdef"
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )

    response = client.post(
        f"/api/v1/projects/{project_id}/workflows/{workflow_id}/{action}"
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == expected_status
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
    assert row["status"] == expected_status
    assert json.loads(row["payload"])[flag] is True
    assert _lifecycle_state(store, project_id)[1][-1][0] == f"WORKFLOW_{action.upper()}_REQUESTED"


def test_project_scoped_adaptive_lifecycle_checks_project_and_family(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    token = "lifecycle-contract-token-0123456789abcdef"
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )

    wrong_project = client.post(
        "/api/v1/projects/other-project/workflows/wf-adaptive/pause"
    )
    wrong_family = client.post(
        f"/api/v1/projects/{project_id}/workflows/wf-guided/cancel"
    )

    assert wrong_project.status_code == 404
    assert wrong_family.status_code == 409
    assert wrong_family.json()["error"]["code"] == "WORKFLOW_NOT_ADAPTIVE"
    assert _lifecycle_state(store, project_id)[1] == []


def test_project_scoped_adaptive_cancel_completes_paused_workflow(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='PAUSED' WHERE id=?", ("wf-adaptive",)
        )
    token = "lifecycle-contract-token-0123456789abcdef"
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )

    response = client.post(
        f"/api/v1/projects/{project_id}/workflows/wf-adaptive/cancel"
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"
    assert _lifecycle_state(store, project_id) == (
        {
            "wf-guided": "RUNNING",
            "wf-adaptive": "CANCELLED",
            "wf-adaptive-mode": "RUNNING",
            "wf-smart": "RUNNING",
            "wf-cleaning": "REVIEW_REQUIRED",
        },
        [("WORKFLOW_CANCELLED", {"workflow_id": "wf-adaptive"})],
    )

def test_app_startup_interrupts_mode_selected_adaptive_workflow(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    payload = {
        "mode": "ADAPTIVE_RECONSTRUCTION",
        "pause_requested": True,
        "cancel_requested": True,
    }
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET type='DESIGN_AROUND',status='CANCEL_REQUESTED',payload=? WHERE id=?",
            (json.dumps(payload), "wf-adaptive-mode"),
        )

    with TestClient(
        create_app(data_dir, "lifecycle-contract-token-0123456789abcdef")
    ):
        pass

    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", ("wf-adaptive-mode",)
        ).fetchone()
    assert row["status"] == "INTERRUPTED"
    recovered = json.loads(row["payload"])
    assert recovered["mode"] == "ADAPTIVE_RECONSTRUCTION"
    assert "pause_requested" not in recovered
    assert "cancel_requested" not in recovered
    assert (
        "RECONSTRUCTION_INTERRUPTED",
        {
            "workflow_id": "wf-adaptive-mode",
            "reason": "SERVER_RESTARTED",
            "last_saved_stage": None,
        },
    ) in _lifecycle_state(store, project_id)[1]


@pytest.mark.parametrize(
    "initial_status", ("RUNNING", "PAUSE_REQUESTED", "CANCEL_REQUESTED")
)
def test_app_startup_interrupts_active_smart_reconstruction(
    tmp_path: Path, initial_status: str
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    payload = {
        "pause_requested": True,
        "cancel_requested": True,
        "last_saved_stage": "mesh_cleanup",
    }
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status=?,payload=? WHERE id=?",
            (initial_status, json.dumps(payload), "wf-smart"),
        )

    app = create_app(data_dir, "lifecycle-contract-token-0123456789abcdef")
    with TestClient(app):
        pass

    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", ("wf-smart",)
        ).fetchone()
    assert row["status"] == "INTERRUPTED"
    recovered_payload = json.loads(row["payload"])
    assert "pause_requested" not in recovered_payload
    assert "cancel_requested" not in recovered_payload
    assert recovered_payload["last_saved_stage"] == "mesh_cleanup"

    _, events = _lifecycle_state(store, project_id)
    assert (
        "RECONSTRUCTION_INTERRUPTED",
        {
            "workflow_id": "wf-smart",
            "reason": "SERVER_RESTARTED",
            "last_saved_stage": "mesh_cleanup",
        },
    ) in events


def test_rest_lifecycle_invalidates_scan_to_cad_claim_and_preserves_payload(
    tmp_path: Path,
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    token = "lifecycle-contract-token-0123456789abcdef"
    retained = {
        "scan_to_cad": {"asset_id": "asset-retained", "attempt": 2},
        "operator_note": "keep me",
    }
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET current_step=?,payload=? WHERE id=?",
            (
                "RESUME_SCAN_TO_CAD",
                json.dumps(
                    {
                        **retained,
                        "_scan_to_cad_claim": {"token": "pause-token"},
                    }
                ),
                "wf-guided",
            ),
        )

    app = create_app(data_dir, token)
    client = TestClient(
        app,
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert client.post("/api/v1/workflows/wf-guided/pause").json()["status"] == "PAUSED"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", ("wf-guided",)
        ).fetchone()
    assert row["status"] == "PAUSED"
    assert json.loads(row["payload"]) == retained

    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET payload=? WHERE id=?",
            (
                json.dumps(
                    {**retained, "_scan_to_cad_claim": {"token": "resume-token"}}
                ),
                "wf-guided",
            ),
        )
    assert client.post("/api/v1/workflows/wf-guided/resume").json()["status"] == "RUNNING"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", ("wf-guided",)
        ).fetchone()
    assert row["status"] == "RUNNING"
    assert json.loads(row["payload"]) == retained

    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET payload=? WHERE id=?",
            (
                json.dumps(
                    {**retained, "_scan_to_cad_claim": {"token": "cancel-token"}}
                ),
                "wf-guided",
            ),
        )
    assert client.post("/api/v1/workflows/wf-guided/cancel").json()["status"] == "CANCELLED"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", ("wf-guided",)
        ).fetchone()
    assert row["status"] == "CANCELLED"
    assert json.loads(row["payload"]) == retained

    statuses, events = _lifecycle_state(store, project_id)
    assert statuses["wf-guided"] == "CANCELLED"
    assert [event for event, _ in events] == [
        "WORKFLOW_PAUSED",
        "WORKFLOW_RESUMED",
        "WORKFLOW_CANCELLED",
    ]


@pytest.mark.parametrize(
    "workflow_id,workflow_type,payload",
    [
        ("wf-adaptive", "ADAPTIVE_RECONSTRUCTION", '{"mode":"REVERSE_ENGINEERING"}'),
        ("wf-adaptive-mode", "REVERSE_ENGINEERING", '{"mode":"ADAPTIVE_RECONSTRUCTION"}'),
        ("wf-adaptive-mode", "DESIGN_AROUND", '{"mode":"ADAPTIVE_RECONSTRUCTION"}'),
        ("wf-adaptive-mode", "BATCH_REBUILD", '{"mode":"ADAPTIVE_RECONSTRUCTION"}'),
    ],
)
@pytest.mark.parametrize("action", ["pause", "cancel"])
def test_rest_lifecycle_rejects_adaptive_workflows_without_mutation(
    tmp_path: Path, workflow_id: str, workflow_type: str, payload: str, action: str
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET type=?,payload=? WHERE id=?",
            (workflow_type, payload, workflow_id),
        )
    token = "lifecycle-contract-token-0123456789abcdef"
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )
    response = client.post(f"/api/v1/workflows/{workflow_id}/{action}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "WORKFLOW_LIFECYCLE_UNSUPPORTED"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT type,status,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
    assert (row["type"], row["status"], row["payload"]) == (
        workflow_type,
        "RUNNING",
        payload,
    )
    assert _lifecycle_state(store, project_id)[1] == []


@pytest.mark.parametrize(
    "workflow_id,workflow_type",
    [
        ("wf-adaptive", "ADAPTIVE_RECONSTRUCTION"),
        ("wf-adaptive-mode", "REVERSE_ENGINEERING"),
        ("wf-adaptive-mode", "DESIGN_AROUND"),
        ("wf-adaptive-mode", "BATCH_REBUILD"),
    ],
)
def test_rest_generic_resume_rejects_adaptive_without_mutation(
    tmp_path: Path, workflow_id: str, workflow_type: str
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    payload = {
        "mode": "ADAPTIVE_RECONSTRUCTION",
        "operator_note": "keep me",
        "_scan_to_cad_claim": {"token": "stale-token"},
    }
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET type=?,status='PAUSED',payload=? WHERE id=?",
            (workflow_type, json.dumps(payload), workflow_id),
        )
    token = "lifecycle-contract-token-0123456789abcdef"
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )
    response = client.post(f"/api/v1/workflows/{workflow_id}/resume")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "WORKFLOW_LIFECYCLE_UNSUPPORTED"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
    assert row["status"] == "PAUSED"
    assert json.loads(row["payload"]) == payload
    assert _lifecycle_state(store, project_id)[1] == []


def test_rest_pause_resume_fences_blocked_mcp_scan_to_cad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import trimesh
    from fastapi.testclient import TestClient

    from scan2cad_recovery import mcp_server
    from scan2cad_recovery.api import create_app
    from scan2cad_recovery.store import Store, utc

    data_dir = tmp_path / "data"
    source = tmp_path / "scan.stl"
    trimesh.creation.box().export(source)
    store = Store(data_dir)
    monkeypatch.setattr(mcp_server, "_data_dir", data_dir)
    monkeypatch.setattr(mcp_server, "_store_instance", store)
    monkeypatch.setenv("SCAN2CAD_ALLOWED_FILE_ROOTS", str(tmp_path))
    monkeypatch.setattr(
        mcp_server, "_with_gpu_admission", lambda operation, *args, **kwargs: operation(*args, **kwargs)
    )

    imported = mcp_server.scan_import(str(source))
    assert imported["status"] == "IMPORTED", imported
    calibrated = mcp_server.scan_set_scale(
        imported["project_id"],
        imported["asset_id"],
        imported["revision"],
        1.0,
        "synthetic measured reference",
    )
    assert calibrated["status"] == "CALIBRATED", calibrated
    project_id, workflow_id, question_id = (
        imported["project_id"],
        "wf-rest-pause-resume-scan-to-cad",
        "q-rest-pause-resume-scan-to-cad",
    )
    with store.connect() as connection:
        asset = store.row(connection, "assets", imported["asset_id"], project_id)
    payload = {
        "scan_to_cad": {
            "asset_id": imported["asset_id"],
            "asset_sha256": asset["sha256"],
            "project_revision": calibrated["revision"],
        },
        "resolved_questions": {
            question_id: {
                "intent": "KNOWN_DIMENSION",
                "feature": "THICKNESS",
                "value_mm": 1.0,
            }
        },
        "resume_question_id": question_id,
        "resume_scan_asset": {
            "asset_id": imported["asset_id"],
            "asset_sha256": asset["sha256"],
        },
        "next_action": "RESUME_SCAN_TO_CAD",
    }
    now = utc()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,'RUNNING','RESUME_SCAN_TO_CAD',?,?,?)",
            (
                workflow_id,
                project_id,
                "REVERSE_ENGINEERING",
                json.dumps(payload, sort_keys=True),
                now,
                now,
            ),
        )

    engine_started = threading.Event()
    release_engine = threading.Event()

    class BlockedCandidateEngine:
        def process_and_reconstruct(
            self, _source: Path, output: Path, **_kwargs: Any
        ) -> dict[str, Any]:
            output.mkdir(parents=True, exist_ok=True)
            (output / "model.step").write_text("synthetic STEP candidate", encoding="utf-8")
            (output / "model.cad.json").write_text(
                json.dumps({"family": "box", "parameters": {"size": 1}}),
                encoding="utf-8",
            )
            (output / "validation.json").write_text(
                json.dumps({"status": "VALID", "step_roundtrip_valid": True, "solid_count": 1}),
                encoding="utf-8",
            )
            engine_started.set()
            if not release_engine.wait(30):
                raise TimeoutError("test did not release candidate engine")
            return {"status": "SUCCESS", "metrology": {}}

    monkeypatch.setattr(mcp_server, "_new_smart_gpu_engine", BlockedCandidateEngine)
    token = "lifecycle-contract-token-0123456789abcdef"
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        attempt = pool.submit(
            mcp_server.scan_to_cad,
            project_id=project_id,
            asset_id=imported["asset_id"],
            expected_revision=calibrated["revision"],
            workflow_id=workflow_id,
        )
        try:
            assert engine_started.wait(30), "MCP scan_to_cad did not reach blocked engine"
            assert client.post(f"/api/v1/workflows/{workflow_id}/pause").json()["status"] == "PAUSED"
            assert client.post(f"/api/v1/workflows/{workflow_id}/resume").json()["status"] == "RUNNING"
        finally:
            release_engine.set()
        result = attempt.result(timeout=30)

    assert result["status"] == "WORKFLOW_BUSY", result
    with store.connect() as connection:
        project = connection.execute(
            "SELECT revision FROM projects WHERE id=?", (project_id,)
        ).fetchone()
        workflow = connection.execute(
            "SELECT status,current_step,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
        artifacts = connection.execute(
            "SELECT COUNT(*) FROM artifacts WHERE project_id=?", (project_id,)
        ).fetchone()[0]
    assert project["revision"] == calibrated["revision"]
    assert artifacts == 0
    assert workflow["status"] == "RUNNING"
    assert workflow["current_step"] == "RESUME_SCAN_TO_CAD"
    assert "_scan_to_cad_claim" not in json.loads(workflow["payload"])


def test_cli_reconstruct_help_does_not_claim_durable_lifecycle_controls(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from scan2cad_recovery.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert "--adaptive" in help_text
    for action in ("--pause", "--resume", "--cancel", "--recover"):
        assert action not in help_text


@pytest.mark.parametrize("conflicting_output", [False, True])
def test_smart_cli_failure_does_not_publish_partial_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conflicting_output: bool
) -> None:
    from scan2cad_recovery.cli import main
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / "scan.ply"
    source.write_bytes(b"test input")
    output = tmp_path / "result"

    def process(
        _engine: Any, _input: Any, output_dir: Path, **_kwargs: Any
    ) -> dict[str, str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "model.step").write_bytes(b"draft STEP")
        if not conflicting_output:
            raise KeyboardInterrupt
        output.mkdir()
        (output / "model.step").write_bytes(b"other writer's result")
        return {"status": "OPEN_SURFACE_DRAFT"}

    monkeypatch.setattr(SmartGPUEngine, "__init__", lambda _engine: None)
    monkeypatch.setattr(SmartGPUEngine, "process_and_reconstruct", process)
    with pytest.raises(SystemExit if conflicting_output else KeyboardInterrupt) as error:
        main([
            str(source), "--output", str(output), "--smart-gpu",
            "--scale-mm-per-source-unit", "1.0", "--reference-id", "test-scale",
            "--confirm-scale", "--confirm-cad",
        ])

    if conflicting_output:
        assert isinstance(error.value, SystemExit)
        assert error.value.code == 2
        assert (output / "model.step").read_bytes() == b"other writer's result"
    else:
        assert not output.exists()
    assert not list(tmp_path.glob(".scan2cad-cli-smart-*"))


def test_smart_cli_refuses_review_required_without_publishing_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scan2cad_recovery.cli import main
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / "scan.ply"
    source.write_bytes(b"test input")
    output = tmp_path / "result"
    question = "Můžete dodat ověřenou síť s menším počtem ploch?"

    def process(
        _engine: Any, _input: Any, output_dir: Path, **_kwargs: Any
    ) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "partial-preview.ply").write_bytes(b"not a candidate")
        return {
            "status": "REVIEW_REQUIRED",
            "reason_code": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
            "validation_reason": "BOUNDARY_GEOMETRY_CHANGED",
            "message": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
            "question": question,
            "maximum_faces": 80_000,
        }

    monkeypatch.setattr(SmartGPUEngine, "__init__", lambda _engine: None)
    monkeypatch.setattr(SmartGPUEngine, "process_and_reconstruct", process)
    result = main([
        str(source), "--output", str(output), "--smart-gpu",
        "--scale-mm-per-source-unit", "1.0", "--reference-id", "test-scale",
        "--confirm-scale", "--confirm-cad",
    ])

    captured = capsys.readouterr()
    assert result == 2
    assert captured.out == ""
    assert json.loads(captured.err) == {
        "status": "REFUSED",
        "code": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
        "validation_reason": "BOUNDARY_GEOMETRY_CHANGED",
        "question": question,
        "maximum_faces": 80_000,
    }
    assert not output.exists()
    assert not list(tmp_path.glob(".scan2cad-cli-smart-*"))


def _seed_lifecycle_workflows(data_dir: Path) -> tuple[Store, str]:
    from scan2cad_recovery.store import Store, ident, utc

    store = Store(data_dir)
    project_id = ident("project")
    now = utc()
    rows = (
        ("wf-guided", "REVERSE_ENGINEERING", "RUNNING", "{}"),
        (
            "wf-adaptive",
            "ADAPTIVE_RECONSTRUCTION",
            "RUNNING",
            '{"mode":"ADAPTIVE_RECONSTRUCTION"}',
        ),
        (
            "wf-adaptive-mode",
            "REVERSE_ENGINEERING",
            "RUNNING",
            '{"mode":"ADAPTIVE_RECONSTRUCTION"}',
        ),
        ("wf-smart", "SMART_GPU_RECONSTRUCTION", "RUNNING", "{}"),
        ("wf-cleaning", "FIXTURE_REMOVAL", "REVIEW_REQUIRED", "{}"),
    )
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Lifecycle", 1, now),
        )
        connection.executemany(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            [
                (workflow_id, project_id, kind, status, "step", payload, now, now)
                for workflow_id, kind, status, payload in rows
            ],
        )
    return store, project_id


def _lifecycle_state(
    store: Store, project_id: str
) -> tuple[dict[str, str], list[tuple[str, dict[str, Any]]]]:
    with store.connect() as connection:
        statuses = {
            row["id"]: row["status"]
            for row in connection.execute(
                "SELECT id,status FROM workflows WHERE project_id=?", (project_id,)
            )
        }
        events = [
            (row["type"], json.loads(row["payload"]))
            for row in connection.execute(
                "SELECT type,payload FROM events WHERE project_id=? ORDER BY rowid",
                (project_id,),
            )
        ]
    return statuses, events


def test_mcp_stdio_lifecycle_survives_server_restart(tmp_path: Path) -> None:
    import asyncio
    import sys
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from conftest import ROOT

    data_dir = tmp_path / "mcp-data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    errlog = (tmp_path / "mcp-server.stderr.log").open("w", encoding="utf-8")
    args = {"project_id": project_id}
    other_statuses = {
        "wf-adaptive": "RUNNING",
        "wf-adaptive-mode": "RUNNING",
        "wf-smart": "RUNNING",
        "wf-cleaning": "REVIEW_REQUIRED",
    }

    async def call_in_process(*tools: str) -> list[dict[str, Any]]:
        from mcp.types import TextContent

        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "scan2cad_recovery.mcp_server",
                "--data-dir",
                str(data_dir),
            ],
            cwd=ROOT,
        )
        async with stdio_client(params, errlog=errlog) as (read_stream, write_stream):
            async with ClientSession(
                read_stream,
                write_stream,
                read_timeout_seconds=timedelta(seconds=45),
            ) as session:
                await session.initialize()
                results = []
                for tool_name in tools:
                    result = await session.call_tool(tool_name, args)
                    assert not result.isError and result.content, (tool_name, result)
                    content = result.content[0]
                    assert isinstance(content, TextContent)
                    results.append(json.loads(content.text))
                return results

    async def exercise() -> None:
        paused, = await call_in_process("workflow_pause")
        assert paused == {
            "status": "PAUSED",
            "project_id": project_id,
            "workflow_ids": ["wf-guided"],
        }
        first_statuses, first_events = _lifecycle_state(store, project_id)
        assert first_statuses == {**other_statuses, "wf-guided": "PAUSED"}
        assert first_events == [("WORKFLOW_PAUSED", {"workflow_ids": ["wf-guided"]})]

        state, resumed, cancelled, retry = await call_in_process(
            "workflow_get_status", "workflow_resume", "workflow_cancel", "workflow_cancel"
        )
        assert state["status"] == "OK"
        assert {
            workflow["id"]: workflow["status"] for workflow in state["workflows"]
        } == first_statuses
        assert resumed == {
            "status": "RUNNING",
            "project_id": project_id,
            "workflow_ids": ["wf-guided"],
        }
        assert cancelled == {
            "status": "CANCELLED",
            "project_id": project_id,
            "workflow_ids": ["wf-guided"],
        }
        assert retry == {
            "status": "NO_MATCHING_WORKFLOW",
            "project_id": project_id,
            "expected_status": [
                "RUNNING",
                "PAUSED",
                "WAITING_FOR_INPUT",
                "INTERRUPTED",
            ],
        }

    try:
        asyncio.run(asyncio.wait_for(exercise(), timeout=150))
    finally:
        errlog.close()
    statuses, events = _lifecycle_state(store, project_id)
    assert statuses == {**other_statuses, "wf-guided": "CANCELLED"}
    assert events == [
        ("WORKFLOW_PAUSED", {"workflow_ids": ["wf-guided"]}),
        ("WORKFLOW_RESUMED", {"workflow_ids": ["wf-guided"]}),
        ("WORKFLOW_CANCELLED", {"workflow_ids": ["wf-guided"]}),
    ]


def test_resumed_scan_to_cad_refusal_is_terminal_after_mcp_restart(tmp_path: Path) -> None:
    import asyncio
    import os
    import sys

    import numpy as np
    import trimesh
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from conftest import ROOT
    from scan2cad_recovery.store import Store, utc

    source = tmp_path / "open.stl"
    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(np.arange(len(mesh.faces) - 1))
    mesh.export(source)
    data_dir = tmp_path / "mcp-data"
    engine_stub = tmp_path / "engine-stub"
    engine_stub.mkdir()
    (engine_stub / "sitecustomize.py").write_text(
        "from scan2cad_recovery.smart_cad_engine import SmartGPUEngine\n"
        "SmartGPUEngine.__init__ = lambda self: None\n"
        "SmartGPUEngine.process_and_reconstruct = lambda *args, **kwargs: {\n"
        "    'status': 'REVIEW_REQUIRED',\n"
        "    'reason_code': 'SIMULATED_ENGINE_REFUSAL',\n"
        "    'validation_reason': 'TEST_REFUSAL',\n"
        "    'message': 'simulated terminal refusal',\n"
        "}\n",
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "SCAN2CAD_ALLOWED_FILE_ROOTS": str(tmp_path),
        "PYTHONPATH": os.pathsep.join((str(engine_stub), str(ROOT))),
    }

    async def call_in_process(
        *calls: tuple[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        from mcp.types import TextContent

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_dir)],
            cwd=ROOT,
            env=env,
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(
                read_stream,
                write_stream,
                read_timeout_seconds=timedelta(seconds=90),
            ) as session:
                await session.initialize()
                results = []
                for name, arguments in calls:
                    result = await session.call_tool(name, arguments)
                    assert not result.isError and result.content, (name, result)
                    content = result.content[0]
                    assert isinstance(content, TextContent)
                    results.append(json.loads(content.text))
                return results

    async def exercise() -> None:
        imported, = await call_in_process(
            ("scan_import", {"input_path": str(source)})
        )
        assert imported["status"] == "IMPORTED", imported
        calibrated, = await call_in_process(
            (
                "scan_set_scale",
                {
                    "project_id": imported["project_id"],
                    "asset_id": imported["asset_id"],
                    "expected_revision": imported["revision"],
                    "scale_mm_per_source_unit": 1.0,
                    "reference_id": "test physical reference",
                },
            )
        )
        assert calibrated["status"] == "CALIBRATED", calibrated

        store = Store(data_dir)
        workflow_id = "wf-restored-scan-to-cad"
        question_id = "question-restored-scan-to-cad"
        with store.connect() as connection:
            asset = store.row(connection, "assets", imported["asset_id"], imported["project_id"])
            source_sha256 = asset["sha256"]
        payload = {
            "scan_to_cad": {
                "asset_id": imported["asset_id"],
                "asset_sha256": source_sha256,
                "project_revision": calibrated["revision"],
            },
            "resolved_questions": {
                question_id: {
                    "intent": "KNOWN_DIMENSION",
                    "feature": "THICKNESS",
                    "value_mm": 1.0,
                }
            },
            "resume_question_id": question_id,
            "resume_scan_asset": {
                "asset_id": imported["asset_id"],
                "asset_sha256": source_sha256,
            },
            "next_action": "RESUME_SCAN_TO_CAD",
        }
        now = utc()
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,'RUNNING','RESUME_SCAN_TO_CAD',?,?,?)",
                (
                    workflow_id,
                    imported["project_id"],
                    "REVERSE_ENGINEERING",
                    json.dumps(payload, sort_keys=True),
                    now,
                    now,
                ),
            )

        refusal, = await call_in_process(
            (
                "scan_to_cad",
                {
                    "project_id": imported["project_id"],
                    "asset_id": imported["asset_id"],
                    "expected_revision": calibrated["revision"],
                    "workflow_id": workflow_id,
                },
            )
        )
        assert refusal["status"] == "REVIEW_REQUIRED", refusal
        assert refusal["reason_code"] == "SIMULATED_ENGINE_REFUSAL", refusal
        assert refusal.get("workflow_status") == "FAILED_TERMINAL", refusal
        assert refusal["next_action"] == "CREATE_NEW_WORKFLOW", refusal

        restored, = await call_in_process(
            ("workflow_get_status", {"project_id": imported["project_id"]})
        )
        assert restored["status"] == "OK", restored
        saved = next(
            workflow for workflow in restored["workflows"] if workflow["id"] == workflow_id
        )
        assert saved["status"] == "FAILED_TERMINAL", saved
        assert saved["current_step"] == "FAILED_TERMINAL", saved
        assert saved["payload"]["next_action"] == "CREATE_NEW_WORKFLOW", saved
        with store.connect() as connection:
            events = [
                row["type"]
                for row in connection.execute(
                    "SELECT type FROM events WHERE project_id=? ORDER BY rowid",
                    (imported["project_id"],),
                )
            ]
        assert "WORKFLOW_FAILED" in events

    asyncio.run(asyncio.wait_for(exercise(), timeout=240))


def test_adaptive_resume_rejects_non_adaptive_workflow_without_transition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.adaptive import workflow_service
    from scan2cad_recovery.store import Conflict, Store, utc

    store = Store(tmp_path / "data")
    now = utc()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-guided-resume", "Guided", 1, now),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "workflow-guided-resume",
                "project-guided-resume",
                "REVERSE_ENGINEERING",
                "PAUSED",
                "REQUEST_CALIBRATION",
                "{}",
                now,
                now,
            ),
        )
    monkeypatch.setattr(
        workflow_service,
        "run_adaptive_workflow_worker",
        lambda *_args: {"status": "RUNNING"},
    )

    with pytest.raises(Conflict, match="WORKFLOW_NOT_ADAPTIVE"):
        workflow_service.resume_adaptive_workflow(
            store, "project-guided-resume", "workflow-guided-resume", run_async=False
        )

    with store.connect() as connection:
        saved = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?",
            ("workflow-guided-resume",),
        ).fetchone()
    assert saved["status"] == "PAUSED"
    assert saved["payload"] == "{}"


def test_mcp_bulk_cancel_includes_interrupted_supported_workflows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import mcp_server

    store, project_id = _seed_lifecycle_workflows(tmp_path / "data")
    monkeypatch.setattr(mcp_server, "_store_instance", store)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path / "data")
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='INTERRUPTED',payload=? WHERE id='wf-guided'",
            (
                json.dumps(
                    {
                        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
                        "operator_note": "keep checkpoint context",
                        "_scan_to_cad_claim": {"token": "expired-claim"},
                    }
                ),
            ),
        )

    result = mcp_server.workflow_cancel(project_id)

    assert result == {
        "status": "CANCELLED",
        "project_id": project_id,
        "workflow_ids": ["wf-guided"],
    }
    statuses, events = _lifecycle_state(store, project_id)
    assert statuses["wf-guided"] == "CANCELLED"
    assert events == [("WORKFLOW_CANCELLED", {"workflow_ids": ["wf-guided"]})]
    with store.connect() as connection:
        payload = json.loads(
            connection.execute(
                "SELECT payload FROM workflows WHERE id='wf-guided'"
            ).fetchone()[0]
        )
    assert payload == {
        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
        "operator_note": "keep checkpoint context",
    }


def test_rest_cancel_interrupted_workflow_preserves_recovery_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery import api
    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    recovery_payload = {
        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
        "operator_note": "keep checkpoint context",
        "_scan_to_cad_claim": {"token": "expired-claim"},
    }
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='INTERRUPTED',payload=? WHERE id='wf-guided'",
            (json.dumps(recovery_payload),),
        )
    token = "lifecycle-contract-token-0123456789abcdef"
    studio_root = tmp_path / "web"
    studio_root.mkdir()
    (studio_root / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(api, "resolve_studio_web_root", lambda *_args: studio_root)
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )

    response = client.post("/api/v1/workflows/wf-guided/cancel")

    assert response.status_code == 200
    assert response.json() == {"id": "wf-guided", "status": "CANCELLED"}
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id='wf-guided'"
        ).fetchone()
    assert row["status"] == "CANCELLED"
    assert json.loads(row["payload"]) == {
        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
        "operator_note": "keep checkpoint context",
    }
    assert _lifecycle_state(store, project_id)[1] == [
        ("WORKFLOW_CANCELLED", {"workflow_id": "wf-guided"})
    ]


def test_rest_resume_rejects_interrupted_ordinary_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from scan2cad_recovery import api
    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    recovery_payload = {
        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
        "operator_note": "keep checkpoint context",
        "_scan_to_cad_claim": {"token": "expired-claim"},
    }
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='INTERRUPTED',current_step='saved_stage',payload=? WHERE id='wf-guided'",
            (json.dumps(recovery_payload),),
        )
    token = "lifecycle-contract-token-0123456789abcdef"
    studio_root = tmp_path / "web"
    studio_root.mkdir()
    (studio_root / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(api, "resolve_studio_web_root", lambda *_args: studio_root)
    client = TestClient(
        create_app(data_dir, token),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    )

    response = client.post("/api/v1/workflows/wf-guided/resume")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "WORKFLOW_NOT_PAUSED"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,current_step,payload FROM workflows WHERE id='wf-guided'"
        ).fetchone()
    assert row["status"] == "INTERRUPTED"
    assert row["current_step"] == "saved_stage"
    assert json.loads(row["payload"]) == recovery_payload
    assert _lifecycle_state(store, project_id)[1] == []


def test_mcp_bulk_resume_leaves_interrupted_workflows_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import mcp_server

    store, project_id = _seed_lifecycle_workflows(tmp_path / "data")
    monkeypatch.setattr(mcp_server, "_store_instance", store)
    monkeypatch.setattr(mcp_server, "_data_dir", tmp_path / "data")
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='INTERRUPTED',current_step='saved_stage',payload=? WHERE id='wf-guided'",
            (
                json.dumps(
                    {
                        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
                        "operator_note": "keep checkpoint context",
                        "_scan_to_cad_claim": {"token": "expired-claim"},
                    }
                ),
            ),
        )

    result = mcp_server.workflow_resume(project_id)

    assert result == {
        "status": "NO_MATCHING_WORKFLOW",
        "project_id": project_id,
        "expected_status": ["PAUSED"],
    }
    statuses, events = _lifecycle_state(store, project_id)
    assert statuses["wf-guided"] == "INTERRUPTED"
    assert events == []
    with store.connect() as connection:
        row = connection.execute(
            "SELECT current_step,payload FROM workflows WHERE id='wf-guided'"
        ).fetchone()
    assert row["current_step"] == "saved_stage"
    assert json.loads(row["payload"]) == {
        "scan_to_cad": {"asset_id": "asset-recovery", "attempt": 2},
        "operator_note": "keep checkpoint context",
        "_scan_to_cad_claim": {"token": "expired-claim"},
    }
