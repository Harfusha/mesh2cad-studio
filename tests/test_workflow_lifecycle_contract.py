from __future__ import annotations

import json

import pytest


pytestmark = pytest.mark.integration


def test_rest_lifecycle_routes_are_scoped_by_workflow_family(tmp_path):
    from scan2cad_recovery.api import create_app

    app = create_app(tmp_path / "data", "lifecycle-contract-token-0123456789abcdef")
    paths = set(app.openapi()["paths"])

    assert "/api/v1/workflows/{wid}/pause" in paths
    assert "/api/v1/workflows/{wid}/resume" in paths
    assert "/api/v1/workflows/{wid}/cancel" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/resume" in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/pause" not in paths
    assert "/api/v1/projects/{pid}/workflows/{wid}/cancel" not in paths


def test_cli_reconstruct_help_does_not_claim_durable_lifecycle_controls(capsys):
    from scan2cad_recovery.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert "--adaptive" in help_text
    for action in ("--pause", "--resume", "--cancel", "--recover"):
        assert action not in help_text


@pytest.mark.parametrize("conflicting_output", [False, True])
def test_smart_cli_failure_does_not_publish_partial_output(tmp_path, monkeypatch, conflicting_output):
    from scan2cad_recovery.cli import main
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / "scan.ply"
    source.write_bytes(b"test input")
    output = tmp_path / "result"

    def process(_engine, _input, output_dir, **_kwargs):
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
        assert error.value.code == 2
        assert (output / "model.step").read_bytes() == b"other writer's result"
    else:
        assert not output.exists()
    assert not list(tmp_path.glob(".scan2cad-cli-smart-*"))


def test_smart_cli_refuses_review_required_without_publishing_artifacts(
    tmp_path, monkeypatch, capsys
):
    from scan2cad_recovery.cli import main
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / "scan.ply"
    source.write_bytes(b"test input")
    output = tmp_path / "result"
    question = "Můžete dodat ověřenou síť s menším počtem ploch?"

    def process(_engine, _input, output_dir, **_kwargs):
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


def _seed_lifecycle_workflows(data_dir):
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


def _lifecycle_state(store, project_id):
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


def test_mcp_stdio_lifecycle_survives_server_restart(tmp_path):
    import asyncio
    import sys
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from conftest import ROOT

    data_dir = tmp_path / "mcp-data"
    store, project_id = _seed_lifecycle_workflows(data_dir)
    args = {"project_id": project_id}
    other_statuses = {
        "wf-adaptive": "RUNNING",
        "wf-adaptive-mode": "RUNNING",
        "wf-smart": "RUNNING",
        "wf-cleaning": "REVIEW_REQUIRED",
    }

    async def call_in_process(*tools):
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
        async with stdio_client(params) as (read_stream, write_stream):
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
                    results.append(json.loads(result.content[0].text))
                return results

    async def exercise():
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
            "expected_status": ["RUNNING", "PAUSED", "WAITING_FOR_INPUT"],
        }

    asyncio.run(asyncio.wait_for(exercise(), timeout=150))
    statuses, events = _lifecycle_state(store, project_id)
    assert statuses == {**other_statuses, "wf-guided": "CANCELLED"}
    assert events == [
        ("WORKFLOW_PAUSED", {"workflow_ids": ["wf-guided"]}),
        ("WORKFLOW_RESUMED", {"workflow_ids": ["wf-guided"]}),
        ("WORKFLOW_CANCELLED", {"workflow_ids": ["wf-guided"]}),
    ]


def test_resumed_scan_to_cad_refusal_is_terminal_after_mcp_restart(tmp_path):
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

    async def call_in_process(*calls):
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
                    results.append(json.loads(result.content[0].text))
                return results

    async def exercise():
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
    tmp_path, monkeypatch
):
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
