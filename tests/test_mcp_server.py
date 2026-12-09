"""Unit tests for Scan2CAD Studio MCP Server (§33.2)."""
from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
import json
import os
import sys
from typing import Any, Literal, NoReturn, cast

from mcp.types import CallToolResult, TextContent
import pytest
from conftest import ROOT, PLY
from scan2cad_recovery.store import Store, ident
import scan2cad_recovery.mcp_server as ms
pytestmark = pytest.mark.unit


def _mcp_text(response: CallToolResult) -> str:
    if not response.content or not isinstance(response.content[0], TextContent):
        raise AssertionError("Expected an MCP text response")
    return response.content[0].text


def test_mcp_text_rejects_nontext_response() -> None:
    with pytest.raises(AssertionError, match="Expected an MCP text response"):
        _mcp_text(CallToolResult(content=[]))


@pytest.fixture(autouse=True)
def _force_cpu_gpu_admission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCAN2CAD_FORCE_CPU", "1")


def test_mcp_server_explains_scan_first_agent_workflow() -> None:
    raw_instructions = ms.mcp.instructions
    assert raw_instructions is not None
    instructions = raw_instructions.lower()
    assert "scan_to_cad" in instructions
    assert "scan_boundary_preview" in instructions
    assert "this invocation approves a reviewable draft" in instructions
    assert "ask separately only for missing physical scale" in instructions
    assert "project_list" in instructions
    assert "project_get_context" in instructions
    assert "project_read_reference_photo" in instructions
    assert "project_inspect_reference_photo_markings" in instructions
    assert "project_annotate_reference_photo" in instructions
    assert "project_list_photo_annotations" in instructions
    assert "project_estimate_photo_camera_pose" in instructions
    assert "project_photo_region_projection" in instructions
    assert "inspect visible, occluded, and unknown regions" in instructions
    assert "review-only camera pose" in instructions
    assert "never infer physical scale" in instructions
    assert "photo analysis stays explicit" in instructions
    assert "cad_repair_propose" in instructions
    assert "cad_rebuild" in instructions
    assert "preserve earlier candidates" in instructions
    assert "multiscan_adjust" in instructions
    assert "needs_user_input is false" in instructions
    assert "cad_validate" in instructions
    assert "exact step artifact paths" in instructions


def test_photo_region_projection_is_registered_and_callable_over_mcp_stdio(tmp_path: Path) -> None:
    import asyncio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def exercise_server() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(tmp_path / "mcp-data")],
            cwd=ROOT,
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert "project_photo_region_projection" in {tool.name for tool in tools.tools}
                result = await session.call_tool(
                    "project_photo_region_projection",
                    {"project_id": "project-" + "0" * 24,
                     "photo_id": "photo-" + "0" * 24, "expected_revision": 0},
                )
                assert not result.isError
                assert "NOT_FOUND" in "".join(item.text for item in result.content if hasattr(item, "text"))

    asyncio.run(exercise_server())


def _seed_scan_to_cad_resume(
    store: Store, project_id: str, asset_id: str, workflow_id: str
) -> None:
    with store.connect() as c:
        asset = dict(c.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone())
    payload = {
        "resume_question_id": "q-" + workflow_id,
        "resolved_questions": {
            "q-" + workflow_id: {
                "intent": "KNOWN_DIMENSION",
                "feature": "THICKNESS",
                "value_mm": 2.0,
            }
        },
        "resume_scan_asset": {"asset_id": asset_id, "asset_sha256": asset["sha256"]},
    }
    with store.transaction() as c:
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                "REVERSE_ENGINEERING",
                "RUNNING",
                "RESUME_SCAN_TO_CAD",
                json.dumps(payload, sort_keys=True),
                "now",
                "now",
            ),
        )


def test_workflow_attempt_lock_excludes_process_and_releases_after_crash(tmp_path: Path) -> None:
    import subprocess

    from scan2cad_recovery.workflow_attempt_lock import (
        WorkflowAttemptBusy,
        WorkflowAttemptLock,
    )

    root = tmp_path / "workspace"
    root.mkdir()
    script = """import sys
from scan2cad_recovery.workflow_attempt_lock import WorkflowAttemptLock, WorkflowAttemptBusy
try:
    lock = WorkflowAttemptLock.acquire(sys.argv[1], sys.argv[2])
except WorkflowAttemptBusy:
    print("BUSY")
else:
    print("ACQUIRED")
    lock.release()
"""
    owner = WorkflowAttemptLock.acquire(root, "wf-lock-test")
    try:
        contender = subprocess.run(
            [sys.executable, "-c", script, str(root), "wf-lock-test"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert contender.returncode == 0, contender.stderr
        assert contender.stdout.strip() == "BUSY"
    finally:
        owner.release()

    crash_script = (
        "import os,sys; from scan2cad_recovery.workflow_attempt_lock import "
        "WorkflowAttemptLock; WorkflowAttemptLock.acquire(sys.argv[1],sys.argv[2]); os._exit(0)"
    )
    crashed = subprocess.run(
        [sys.executable, "-c", crash_script, str(root), "wf-lock-test"],
        cwd=ROOT,
        timeout=15,
    )
    assert crashed.returncode == 0
    recovered = WorkflowAttemptLock.acquire(root, "wf-lock-test")
    recovered.release()
    traversal = WorkflowAttemptLock.acquire(root, "../../outside-workspace")
    traversal.release()
    assert len(list((root / ".scan2cad-workflow-locks").glob("*.lock"))) == 2
    with pytest.raises(ValueError, match="WORKFLOW_ID_INVALID"):
        WorkflowAttemptLock.acquire(root, cast(str, None))


def test_scan_to_cad_reclaims_orphaned_payload_claim_and_releases_stale_return(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-orphaned-claim"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)
    with store.transaction() as c:
        row = c.execute("SELECT payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        payload = json.loads(row["payload"])
        payload["_scan_to_cad_claim"] = {"token": "dead-process-token", "claimed_at": "old"}
        c.execute("UPDATE workflows SET payload=? WHERE id=?", (json.dumps(payload), workflow_id))

    result = ms.scan_to_cad(
        project_id=pid, asset_id=aid, expected_revision=0, workflow_id=workflow_id
    )

    assert result["status"] == "STALE_REVISION"
    with store.connect() as c:
        row = c.execute("SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    assert row["status"] == "RUNNING"
    assert "_scan_to_cad_claim" not in json.loads(row["payload"])


def test_scan_to_cad_refusal_revision_conflict_fails_only_claimed_attempt(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-claimed-revision-conflict"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)

    class ConflictingEngine:
        def process_and_reconstruct(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            with store.transaction() as c:
                store.bump(c, pid, 1)
            return {"status": "REVIEW_REQUIRED", "reason_code": "TEST_DECLINE"}

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", ConflictingEngine)
    result = ms.scan_to_cad(
        project_id=pid, asset_id=aid, expected_revision=1, workflow_id=workflow_id
    )

    assert result["status"] == "STALE_REVISION"
    with store.connect() as c:
        row = c.execute("SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    payload = json.loads(row["payload"])
    assert row["status"] == "FAILED_TERMINAL"
    assert payload["failure"]["reason_code"] == "PROJECT_REVISION_CONFLICT"
    assert "_scan_to_cad_claim" not in payload


def test_scan_to_cad_engine_exception_fails_and_releases_claim(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-claimed-engine-error"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)

    class RaisingEngine:
        def process_and_reconstruct(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("reconstruction exploded")

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", RaisingEngine)
    result = ms.scan_to_cad(
        project_id=pid, asset_id=aid, expected_revision=1, workflow_id=workflow_id
    )

    assert result["status"] == "RECONSTRUCTION_ERROR"
    with store.connect() as c:
        row = c.execute("SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    payload = json.loads(row["payload"])
    assert row["status"] == "FAILED_TERMINAL"
    assert payload["failure"]["message"] == "reconstruction exploded"
    assert "_scan_to_cad_claim" not in payload


def test_scan_to_cad_pause_resume_invalidates_inflight_claim(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-pause-resume-inflight"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)
    entered = Event()
    release = Event()
    calls = 0

    class BlockingEngine:
        def process_and_reconstruct(self, _source: Path, output: Path, **_kwargs: Any) -> dict[str, Any]:
            nonlocal calls
            calls += 1
            if calls == 1:
                entered.set()
                assert release.wait(timeout=10)
                output.mkdir(parents=True)
                (output / "model.step").write_bytes(b"synthetic STEP")
                (output / "model.cad.json").write_text(
                    json.dumps({"family": "GENERAL_ARBITRARY_BREP"}), encoding="utf-8"
                )
                (output / "validation.json").write_text(
                    json.dumps({"step_roundtrip_valid": True, "solid_count": 1}),
                    encoding="utf-8",
                )
                return {"status": "SUCCESS"}
            raise RuntimeError("second attempt reached reconstruction")

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", BlockingEngine)
    arguments = {
        "project_id": pid,
        "asset_id": aid,
        "expected_revision": 1,
        "workflow_id": workflow_id,
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(ms.scan_to_cad, **arguments)
        assert entered.wait(timeout=10), "first attempt did not reach reconstruction"

        assert ms.workflow_pause(pid)["status"] == "PAUSED"
        with store.connect() as c:
            paused = c.execute(
                "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
            ).fetchone()
        assert paused["status"] == "PAUSED"
        assert "_scan_to_cad_claim" not in json.loads(paused["payload"])

        assert ms.workflow_resume(pid)["status"] == "RUNNING"
        with store.connect() as c:
            resumed = c.execute(
                "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
            ).fetchone()
        assert resumed["status"] == "RUNNING"
        assert "_scan_to_cad_claim" not in json.loads(resumed["payload"])

        release.set()
        stale = first.result(timeout=30)

    assert stale["status"] == "WORKFLOW_BUSY"
    assert calls == 1
    with store.connect() as c:
        row = c.execute(
            "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
        candidates = c.execute(
            "SELECT COUNT(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]
        revision = c.execute(
            "SELECT revision FROM projects WHERE id=?", (pid,)
        ).fetchone()[0]
    assert row["status"] == "RUNNING"
    assert "candidate_id" not in json.loads(row["payload"])
    assert candidates == 0
    assert revision == 1
    assert not (store.root / "project_files" / pid / "cad").exists()

    retry = ms.scan_to_cad(**arguments)
    assert retry["status"] == "RECONSTRUCTION_ERROR"
    assert calls == 2


def test_workflow_cancel_invalidates_scan_to_cad_claim(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-cancel-claim"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)
    with store.transaction() as c:
        row = c.execute(
            "SELECT payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
        payload = json.loads(row["payload"])
        payload["_scan_to_cad_claim"] = {"token": "active-token", "claimed_at": "now"}
        c.execute(
            "UPDATE workflows SET payload=? WHERE id=?",
            (json.dumps(payload, sort_keys=True), workflow_id),
        )

    assert ms.workflow_cancel(pid)["status"] == "CANCELLED"
    with store.connect() as c:
        row = c.execute(
            "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
    assert row["status"] == "CANCELLED"
    assert "_scan_to_cad_claim" not in json.loads(row["payload"])


def test_workflow_resume_invalidates_stale_scan_to_cad_claim(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-resume-stale-claim"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)
    with store.transaction() as connection:
        row = connection.execute(
            "SELECT payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
        payload = json.loads(row["payload"])
        payload["_scan_to_cad_claim"] = {"token": "stale-token", "claimed_at": "old"}
        connection.execute(
            "UPDATE workflows SET status='PAUSED',payload=? WHERE id=?",
            (json.dumps(payload, sort_keys=True), workflow_id),
        )

    assert ms.workflow_resume(pid)["status"] == "RUNNING"
    with store.connect() as connection:
        row = connection.execute(
            "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
    assert row["status"] == "RUNNING"
    assert "_scan_to_cad_claim" not in json.loads(row["payload"])


def test_scan_to_cad_mcp_stdio_concurrent_attempt_returns_busy_without_mutation(
    mcp_env: tuple[str, str, Path], tmp_path: Path
) -> None:
    import asyncio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    pid, aid, data_dir = mcp_env
    store = ms.get_store()
    workflow_id = "wf-mcp-concurrent-claim"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)
    started = tmp_path / "engine-started"
    release = tmp_path / "engine-release"
    server_script = f'''import time
from pathlib import Path
import scan2cad_recovery.mcp_server as server
class BlockingEngine:
    def process_and_reconstruct(self, *_args, **_kwargs):
        Path({str(started)!r}).write_text("started")
        while not Path({str(release)!r}).exists():
            time.sleep(0.01)
        return {{"status": "REVIEW_REQUIRED", "reason_code": "TEST_REVIEW"}}
server._new_smart_gpu_engine = BlockingEngine
server.main()
'''

    async def exercise_server() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", server_script, "--data-dir", str(data_dir)],
            cwd=ROOT,
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                arguments = {
                    "project_id": pid,
                    "asset_id": aid,
                    "expected_revision": 1,
                    "workflow_id": workflow_id,
                }
                first_call = asyncio.create_task(
                    session.call_tool("scan_to_cad", arguments)
                )
                for _ in range(500):
                    if started.exists():
                        break
                    if first_call.done():
                        raise AssertionError(f"first MCP call ended early: {first_call.result()}")
                    await asyncio.sleep(0.01)
                assert started.exists(), "first MCP call did not reach reconstruction"

                with store.connect() as c:
                    before = dict(
                        c.execute("SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
                    )
                async with stdio_client(params) as (other_read, other_write):
                    async with ClientSession(other_read, other_write) as other_session:
                        await other_session.initialize()
                        busy = await other_session.call_tool("scan_to_cad", arguments)
                        busy_json = json.loads(
                            "".join(item.text for item in busy.content if hasattr(item, "text"))
                        )
                        assert busy_json["status"] == "WORKFLOW_BUSY"
                with store.connect() as c:
                    after = dict(
                        c.execute("SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
                    )
                assert after == before
                assert json.loads(after["payload"])["_scan_to_cad_claim"]["token"]

                release.write_text("continue")
                first = await asyncio.wait_for(first_call, timeout=30)
                first_json = json.loads(
                    "".join(item.text for item in first.content if hasattr(item, "text"))
                )
                assert first_json["workflow_status"] == "FAILED_TERMINAL"
                with store.connect() as c:
                    final = json.loads(
                        c.execute("SELECT payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()[0]
                    )
                assert "_scan_to_cad_claim" not in final

    asyncio.run(exercise_server())


def test_scan_to_cad_mcp_stdio_process_crash_reclaims_same_workflow(mcp_env: tuple[str, str, Path], tmp_path: Path) -> None:
    import asyncio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    pid, aid, data_dir = mcp_env
    store = ms.get_store()
    workflow_id = "wf-mcp-crash-recovery"
    _seed_scan_to_cad_resume(store, pid, aid, workflow_id)
    crashed = tmp_path / "engine-crashed"
    recovered = tmp_path / "engine-recovered"
    crash_script = f'''import os
from pathlib import Path
import scan2cad_recovery.mcp_server as server
class CrashingEngine:
    def process_and_reconstruct(self, *_args, **_kwargs):
        Path({str(crashed)!r}).write_text("claimed")
        os._exit(73)
server._new_smart_gpu_engine = CrashingEngine
server.main()
'''
    recovery_script = f'''from pathlib import Path
import scan2cad_recovery.mcp_server as server
class RecoveryEngine:
    def process_and_reconstruct(self, *_args, **_kwargs):
        Path({str(recovered)!r}).write_text("claimed")
        return {{"status": "REVIEW_REQUIRED", "reason_code": "TEST_REVIEW"}}
server._new_smart_gpu_engine = RecoveryEngine
server.main()
'''

    async def call_in_process(script: str) -> CallToolResult:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-c", script, "--data-dir", str(data_dir)],
            cwd=ROOT,
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await session.call_tool("scan_to_cad", {
                    "project_id": pid,
                    "asset_id": aid,
                    "expected_revision": 1,
                    "workflow_id": workflow_id,
                })

    async def exercise_server_restart() -> None:
        with pytest.raises(Exception) as crash_error:
            await asyncio.wait_for(call_in_process(crash_script), timeout=30)
        assert not isinstance(crash_error.value, asyncio.TimeoutError)
        assert crashed.exists(), "server did not crash inside reconstruction"
        with store.connect() as c:
            payload = json.loads(
                c.execute("SELECT payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()[0]
            )
        assert payload["_scan_to_cad_claim"]["token"]

        result = await asyncio.wait_for(call_in_process(recovery_script), timeout=30)
        result_json = json.loads(
            "".join(item.text for item in result.content if hasattr(item, "text"))
        )
        assert recovered.exists(), "new server did not reclaim the workflow and enter reconstruction"
        assert result_json["workflow_status"] == "FAILED_TERMINAL"
        with store.connect() as c:
            row = c.execute(
                "SELECT status,payload FROM workflows WHERE id=?", (workflow_id,)
            ).fetchone()
        assert row["status"] == "FAILED_TERMINAL"
        assert "_scan_to_cad_claim" not in json.loads(row["payload"])

    asyncio.run(exercise_server_restart())


def test_mcp_server_primes_trimesh_on_startup_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins
    import threading

    importing_threads = []
    original_import = builtins.__import__

    def tracked_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "trimesh":
            importing_threads.append(threading.get_ident())
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", tracked_import)
    ms._prime_scan_runtime()

    assert importing_threads == [threading.get_ident()]


def test_scan_to_cad_imports_and_asks_only_for_unknown_scale(tmp_path: Path) -> None:
    ms._data_dir = tmp_path / "scan-to-cad"
    ms._store_instance = Store(ms._data_dir)
    result = ms.scan_to_cad(input_path=str(PLY), confirm_reconstruction=True)
    assert result["status"] == "NEEDS_USER_INPUT"
    assert result["question"] == "Kolik milimetrů odpovídá jedné jednotce skenu a podle jaké fyzické reference?"
    assert result["project_id"] and result["asset_id"]
    assert result["revision"] == 1
    assert result["bounds_source_units"]


def test_scan_to_cad_point_cloud_stops_without_fabricating_solid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import trimesh
    ms._data_dir = tmp_path / 'scan-to-cad-points'
    ms._store_instance = Store(ms._data_dir)
    path = tmp_path / 'points.ply'
    point_cloud = cast(Any, trimesh.points.PointCloud)(
        trimesh.creation.icosphere(subdivisions=2).vertices
    )
    point_cloud.export(path)

    class PointCloudEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            return {
                'status': 'SURFACE_TOPOLOGY_REQUIRED',
                'question': 'Sken obsahuje body bez ověřené plochy.',
            }

    monkeypatch.setattr(ms, '_new_smart_gpu_engine', PointCloudEngine)
    result = ms.scan_to_cad(input_path=str(path), scale_mm_per_source_unit=1., reference_id='scanner units')
    assert result['status'] == 'SURFACE_TOPOLOGY_REQUIRED'
    assert result['question'] and result['revision'] == 2
    assert ms.project_get_context(result['project_id'])['artifacts'] == []


def test_scan_to_cad_face_budget_review_fails_workflow_terminally(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    workflow_id = "wf-face-budget-review"
    question_id = "q-face-budget-review"
    with store.connect() as c:
        asset = dict(c.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone())
    payload = {
        "resume_question_id": question_id,
        "resolved_questions": {
            question_id: {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 2.0}
        },
        "resume_scan_asset": {"asset_id": aid, "asset_sha256": asset["sha256"]},
    }
    with store.transaction() as c:
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (workflow_id, pid, "REVERSE_ENGINEERING", "RUNNING", "RESUME_SCAN_TO_CAD",
             json.dumps(payload), "now", "now"),
        )

    class FaceBudgetEngine:
        def process_and_reconstruct(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            return {
                "status": "REVIEW_REQUIRED",
                "reason_code": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "validation_reason": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "question": "Dodejte ověřenou síť s menším počtem ploch.",
                "maximum_faces": 320_000,
            }

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", FaceBudgetEngine)
    result = ms.scan_to_cad(
        project_id=pid, asset_id=aid, expected_revision=1, workflow_id=workflow_id
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["workflow_id"] == workflow_id
    assert result["workflow_status"] == "FAILED_TERMINAL"
    assert result["next_action"] == "CREATE_NEW_WORKFLOW"
    state = ms.workflow_get_status(pid)
    workflow = next(item for item in state["workflows"] if item["id"] == workflow_id)
    assert workflow["status"] == "FAILED_TERMINAL"
    assert workflow["current_step"] == "FAILED_TERMINAL"
    assert workflow["payload"]["next_action"] == "CREATE_NEW_WORKFLOW"
    assert workflow["payload"]["failure"]["reason_code"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
    assert ms.question_get_pending(pid, aid)["pending_questions"] == []
    assert ms.workflow_resume(pid)["status"] == "NO_MATCHING_WORKFLOW"
    assert ms.workflow_cancel(pid)["status"] == "NO_MATCHING_WORKFLOW"
    retry = ms.workflow_create(pid, "REVERSE_ENGINEERING", {})
    assert retry["status"] == "CREATED"
    assert retry["workflow_id"] != workflow_id


def test_scan_to_cad_uses_cpu_draft_when_smart_engine_lacks_torch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import trimesh

    store = Store(tmp_path / 'cpu-fallback-store')
    monkeypatch.setattr(ms, '_store_instance', store)
    source = tmp_path / 'open-scan.stl'
    trimesh.creation.box().export(source)

    def missing_torch_engine() -> NoReturn:
        raise ModuleNotFoundError("No module named 'torch'", name='torch')

    monkeypatch.setattr(ms, '_new_smart_gpu_engine', missing_torch_engine)
    from scan2cad_recovery import general_reconstruction

    cpu_calls = []

    def cpu_reconstruction(input_path: Path, output_dir: Path, *, scale_mm: float) -> dict[str, Any]:
        cpu_calls.append((Path(input_path).read_bytes(), scale_mm))
        output_dir.mkdir(parents=True)
        (output_dir / 'model.step').write_bytes(b'checked-open-surface-step')
        (output_dir / 'model.cad.json').write_text(json.dumps({'family': 'TEST_OPEN_SURFACE'}))
        (output_dir / 'validation.json').write_text(json.dumps({
            'status': 'OPEN_SURFACE', 'candidate_kind': 'OPEN_SURFACE',
            'surface_representation': 'TESSELLATED_AP242', 'solid_count': 0,
            'step_roundtrip_valid': None,
            'volume_mm3': None, 'unknown_regions': [{'status': 'UNKNOWN'}],
        }))
        return {
            'status': 'SUCCESS', 'candidate_kind': 'OPEN_SURFACE',
            'surface_representation': 'TESSELLATED_AP242',
            'unknown_regions': [{'status': 'UNKNOWN'}],
        }

    monkeypatch.setattr(general_reconstruction, 'reconstruct_arbitrary_scan', cpu_reconstruction)
    monkeypatch.setattr(ms, 'cad_validate', lambda *_args: {
        'status': 'OPEN_SURFACE', 'brep_valid': True, 'solid_count': 0,
        'volume_mm3': None, 'unknown_regions': [{'status': 'UNKNOWN'}],
    })

    result = ms.scan_to_cad(
        input_path=str(source), scale_mm_per_source_unit=1.0,
        reference_id='Creality Ferret user-confirmed scale',
    )

    assert result['status'] == 'REVIEW_REQUIRED', result
    assert result['execution']['mode'] == 'CPU_GENERAL_RECONSTRUCTION_FALLBACK'
    assert result['execution']['fallback_reason'] == 'SMART_ENGINE_TORCH_MISSING'
    assert cpu_calls and cpu_calls[0][1] == 1.0
    assert result['validation']['status'] == 'OPEN_SURFACE'
    assert result['validation']['volume_mm3'] is None
    assert result['artifacts']['model.step']['path']


def test_scan_to_cad_falls_back_to_reviewable_open_surface_when_cpu_solid_build_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import trimesh
    from scan2cad_recovery import general_reconstruction
    from scan2cad_recovery.reconstruction.errors import GeneralReconstructionError

    store = Store(tmp_path / 'cpu-open-surface-fallback-store')
    monkeypatch.setattr(ms, '_store_instance', store)
    source = tmp_path / 'open-scan.stl'
    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(range(len(mesh.faces) - 1))
    mesh.export(source)

    def missing_torch_engine() -> NoReturn:
        raise ModuleNotFoundError("No module named 'torch'", name='torch')

    monkeypatch.setattr(ms, '_new_smart_gpu_engine', missing_torch_engine)
    attempted = []

    def failed_general_reconstruction(input_path: Path, output_dir: Path, *, scale_mm: float) -> NoReturn:
        attempted.append((Path(input_path).read_bytes(), scale_mm))
        raise GeneralReconstructionError('INVALID_CANDIDATE')

    prepared = []

    def prepare_open_review(raw: bytes, kind: str, scale_mm: float, output_dir: Path) -> dict[str, Any]:
        prepared.append((raw, kind, scale_mm))
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / 'model.step').write_bytes(b'checked-open-surface-step')
        (output_dir / 'model.stl').write_bytes(b'open-surface-stl')
        (output_dir / 'model.cad.json').write_text(json.dumps({'family': 'GENERAL_ARBITRARY_BREP'}))
        validation = {
            'status': 'OPEN_SURFACE', 'candidate_kind': 'OPEN_SURFACE',
            'surface_representation': 'TESSELLATED_AP242', 'solid_count': 0,
            'step_roundtrip_valid': None,
            'volume_mm3': None, 'certified': False,
            'unknown_regions': [{'status': 'UNKNOWN', 'reason': 'UNOBSERVED_SOURCE_SURFACE'}],
        }
        (output_dir / 'validation.json').write_text(json.dumps(validation))
        return {
            **validation,
            'simplification_deviation': {'kind': 'SAMPLED_ESTIMATE', 'certified': False},
            'simplification_face_budget': {'used': 20_000, 'maximum': 320_000},
            'observed_open_boundaries': [{'status': 'OBSERVED_BOUNDARY'}],
            'mesh_preprocessing': {'edge_topology_backend': 'cpu'},
        }

    monkeypatch.setattr(general_reconstruction, 'reconstruct_arbitrary_scan', failed_general_reconstruction)
    monkeypatch.setattr(general_reconstruction, 'prepare_open_surface_draft', prepare_open_review)
    monkeypatch.setattr(ms, 'cad_validate', lambda *_args: {
        'status': 'OPEN_SURFACE', 'brep_valid': True, 'solid_count': 0,
        'volume_mm3': None, 'unknown_regions': [{'status': 'UNKNOWN'}],
    })

    result = ms.scan_to_cad(
        input_path=str(source), scale_mm_per_source_unit=1.0,
        reference_id='Creality Ferret user-confirmed scale',
    )

    assert attempted and attempted[0][0] == source.read_bytes() and attempted[0][1] == 1.0
    assert prepared == [(source.read_bytes(), 'stl', 1.0)]
    assert result['status'] == 'REVIEW_REQUIRED', result
    assert result['execution']['mode'] == 'CPU_OPEN_SURFACE_REVIEW_FALLBACK'
    assert result['execution']['fallback_reason'] == 'GENERAL_RECONSTRUCTION_INVALID_CANDIDATE'
    assert result['validation']['status'] == 'OPEN_SURFACE'
    assert result['validation']['volume_mm3'] is None
    assert result['unknown_regions'][0]['reason'] == 'UNOBSERVED_SOURCE_SURFACE'
    assert result['artifacts']['model.step']['path']


@pytest.mark.parametrize('tamper_before', [True, False])
def test_scan_to_cad_uses_verified_source_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tamper_before: bool) -> None:
    import trimesh
    store = Store(tmp_path / 'store')
    monkeypatch.setattr(ms, '_store_instance', store)
    scan = tmp_path / 'input.stl'
    trimesh.creation.box().export(scan)
    raw = scan.read_bytes()
    imported = ms.scan_import(str(scan))
    pid, aid, revision = imported['project_id'], imported['asset_id'], imported['revision']
    with store.connect() as c:
        asset = store.row(c, 'assets', aid, pid)
        original = store.path(pid, asset['relative_path'])
    called = []
    class Engine:
        def process_and_reconstruct(self, path: Path, output: Path, **kwargs: Any) -> dict[str, Any]:
            called.append(True)
            original.write_bytes(b'changed during processing')
            assert path.read_bytes() == raw
            return {'status':'SURFACE_TOPOLOGY_REQUIRED'}
    monkeypatch.setattr(ms, '_new_smart_gpu_engine', Engine)
    if tamper_before:
        original.write_bytes(b'changed before processing')
    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=revision,
                            scale_mm_per_source_unit=1., reference_id='scanner units')
    assert result['status'] == ('INTEGRITY_ERROR' if tamper_before else 'SURFACE_TOPOLOGY_REQUIRED'), result
    assert bool(called) is not tamper_before
    assert not ms.project_get_context(pid)['artifacts']


def test_scan_to_cad_tool_available_over_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            '-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path / 'store')])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                advertised = await session.list_tools()
                assert {tool.name for tool in advertised.tools} == {tool.name for tool in await ms.mcp.list_tools()}
                assert "project_inspect_reference_photo_markings" in {tool.name for tool in advertised.tools}
                response = await session.call_tool('scan_to_cad', {'confirm_reconstruction':False})
                assert not response.isError
                result = json.loads(_mcp_text(response))
                assert result['status'] == 'NEEDS_CONFIRMATION'
                assert result['question']
    anyio.run(run)


def test_photo_annotation_tools_work_over_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import sys
    from PIL import Image as PillowImage
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    photo = tmp_path / "reference.png"
    PillowImage.new("RGB", (32, 24), (20, 40, 60)).save(photo)

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            '-m','scan2cad_recovery.mcp_server','--data-dir',str(tmp_path / 'photo-store')],
            env={"SCAN2CAD_ALLOWED_FILE_ROOTS": os.environ["SCAN2CAD_ALLOWED_FILE_ROOTS"]})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = {tool.name for tool in (await session.list_tools()).tools}
                assert 'project_annotate_reference_photo' in tools
                assert 'project_list_photo_annotations' in tools
                imported = json.loads(_mcp_text(await session.call_tool('scan_import', {'input_path': str(PLY)})))
                assert imported['status'] in {'IMPORTED', 'NEEDS_USER_INPUT'}
                photo_result = json.loads(_mcp_text(await session.call_tool('project_add_reference_photo', {
                    'project_id': imported['project_id'], 'input_path': str(photo),
                    'expected_revision': imported['revision'],
                })))
                assert photo_result['status'] == 'ATTACHED'
                created = json.loads(_mcp_text(await session.call_tool('project_annotate_reference_photo', {
                    'project_id': imported['project_id'], 'photo_id': photo_result['photo_id'],
                    'expected_revision': photo_result['revision'], 'region_type': 'fixture',
                    'polygon': [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]], 'note': 'Přípravek',
                })))
                assert created['status'] == 'ANNOTATED'
                assert created['projection_status'] == 'NOT_REGISTERED'
                listed = json.loads(_mcp_text(await session.call_tool('project_list_photo_annotations', {
                    'project_id': imported['project_id'], 'photo_id': photo_result['photo_id'],
                })))
                assert listed['status'] == 'OK'
                assert listed['geometry_changed'] is False
                assert listed['annotations'][0]['note'] == 'Přípravek'
    anyio.run(run)


def test_photo_camera_pose_estimation_works_over_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import sys
    from PIL import Image as PillowImage
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    photo = tmp_path / "camera-view.jpg"
    PillowImage.new("RGB", (1280, 960), (20, 40, 60)).save(photo)
    points = [
        [-80, -60, -20], [-25, -55, 15], [35, -45, -10], [75, -30, 25],
        [-65, 10, 35], [-15, 20, -25], [45, 15, 10], [85, 35, -15],
        [-50, 65, -5], [5, 70, 30], [55, 60, -30], [95, 75, 20],
    ]
    ties = []
    for x, y, z in points:
        depth = z + 1200.0
        ties.append({
            "image_point": [(850.0 * x / depth + 640.0) / 1280,
                            (830.0 * y / depth + 480.0) / 960],
            "scan_point_mm": [float(x), float(y), float(z)],
        })

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            '-m', 'scan2cad_recovery.mcp_server', '--data-dir', str(tmp_path / 'pose-store')],
            env={"SCAN2CAD_ALLOWED_FILE_ROOTS": os.environ["SCAN2CAD_ALLOWED_FILE_ROOTS"]})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = {tool.name for tool in (await session.list_tools()).tools}
                assert 'project_estimate_photo_camera_pose' in tools
                assert 'project_photo_region_projection' in tools
                imported = json.loads(_mcp_text(await session.call_tool('scan_import', {
                    'input_path': str(PLY), 'project_name': 'Photo pose MCP'})))
                assert imported['project_id'] and imported['asset_id']
                calibrated = json.loads(_mcp_text(await session.call_tool('scan_set_scale', {
                    'project_id': imported['project_id'], 'asset_id': imported['asset_id'],
                    'expected_revision': imported['revision'], 'scale_mm_per_source_unit': 1.0,
                    'reference_id': 'test confirmed millimetres', 'source_coordinate_unit': 'mm',
                })))
                assert calibrated['status'] == 'CALIBRATED'
                photo_result = json.loads(_mcp_text(await session.call_tool('project_add_reference_photo', {
                    'project_id': imported['project_id'], 'input_path': str(photo),
                    'expected_revision': calibrated['revision'],
                })))
                assert photo_result['status'] == 'ATTACHED'
                annotated = json.loads(_mcp_text(await session.call_tool('project_annotate_reference_photo', {
                    'project_id': imported['project_id'], 'photo_id': photo_result['photo_id'],
                    'expected_revision': photo_result['revision'], 'region_type': 'target_part',
                    'polygon': [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
                    'scan_correspondences': ties, 'asset_id': imported['asset_id'],
                })))
                assert annotated['status'] == 'ANNOTATED'
                arguments = {
                    'project_id': imported['project_id'], 'photo_id': photo_result['photo_id'],
                    'expected_revision': annotated['revision'],
                }
                proposal = json.loads(_mcp_text(await session.call_tool(
                    'project_estimate_photo_camera_pose', arguments)))
                assert proposal['status'] in {'READY_FOR_REVIEW', 'LOW_CONFIDENCE'}
                assert proposal['asset_id'] == imported['asset_id']
                assert proposal['geometry_changed'] is False
                repeated = json.loads(_mcp_text(await session.call_tool(
                    'project_estimate_photo_camera_pose', arguments)))
                assert repeated['status'] == proposal['status']
                overlay = json.loads(_mcp_text(await session.call_tool(
                    'project_photo_region_projection', arguments)))
                assert overlay['geometry_changed'] is False
                assert overlay['candidate_created'] is False
    anyio.run(run)


def test_explicit_scan_to_cad_tool_call_does_not_ask_for_reconstruction_confirmation(tmp_path: Path) -> None:
    ms._data_dir = tmp_path / "scan-to-cad-explicit-tool-call"
    ms._store_instance = Store(ms._data_dir)

    result = ms.scan_to_cad(input_path=str(PLY))

    assert result["status"] == "NEEDS_USER_INPUT"
    assert result["project_id"] and result["asset_id"]
    assert result["question"].startswith("Kolik milimetrů")


def test_scan_to_cad_returns_existing_project_photos_when_scale_is_unknown(tmp_path: Path) -> None:
    from PIL import Image

    ms._data_dir = tmp_path / "scan-to-cad-photo-context"
    ms._store_instance = Store(ms._data_dir)
    imported = ms.scan_import(str(PLY))
    photo_path = tmp_path / "reference.png"
    Image.new("RGB", (8, 8), color=(30, 60, 90)).save(photo_path)
    photo = ms.project_add_reference_photo(
        imported["project_id"], str(photo_path), imported["revision"],
    )

    result = ms.scan_to_cad(
        project_id=imported["project_id"],
        asset_id=imported["asset_id"],
        expected_revision=photo["revision"],
        confirm_reconstruction=True,
    )

    assert result["status"] == "NEEDS_USER_INPUT"
    assert [item["photo_id"] for item in result["reference_photos"]] == [photo["photo_id"]]
    assert result["photos_attached_this_request"] == []
    assert result["revision"] == photo["revision"]


def test_scan_to_cad_uses_explicit_file_units_without_a_question(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ms._data_dir = tmp_path / "scan-to-cad-file-units"
    ms._store_instance = Store(ms._data_dir)
    source = PLY.read_bytes()
    header_end = source.lower().find(b"end_header")
    assert header_end >= 0
    scan = tmp_path / "explicit-mm.ply"
    scan.write_bytes(source[:header_end] + b"comment units: mm\n" + source[header_end:])
    captured_scales = []

    class FakeEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            captured_scales.append(scale_mm)
            output.mkdir(parents=True)
            (output / "model.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="ascii")
            (output / "model.cad.json").write_text(
                json.dumps({"family": "GENERAL_ARBITRARY_BREP", "parameters": {}}),
                encoding="utf-8",
            )
            (output / "validation.json").write_text('{"brep_valid":true,"solid_count":1,"step_roundtrip_valid":true}', encoding="utf-8")
            return {"primitives": [], "metrology": {}}

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", FakeEngine)
    monkeypatch.setattr(ms, "cad_validate", lambda pid, cid: {"status": "VALID", "candidate_id": cid})

    result = ms.scan_to_cad(input_path=str(scan), confirm_reconstruction=True)

    assert result["status"] == "REVIEW_REQUIRED", result
    assert captured_scales == [1.0]
    with ms.get_store().connect() as connection:
        evidence = connection.execute(
            "SELECT evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
            (result["project_id"], result["asset_id"]),
        ).fetchone()
    assert json.loads(evidence["evidence_json"])["method"] == "EXPLICIT_HEADER_UNITS"


def test_scan_to_cad_persists_candidate_and_reports_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ms._data_dir = tmp_path / "scan-to-cad-complete"
    ms._store_instance = Store(ms._data_dir)
    pending = ms.scan_to_cad(input_path=str(PLY), confirm_reconstruction=True)
    assert pending["status"] == "NEEDS_USER_INPUT"

    class FakeEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            output.mkdir(parents=True)
            (output / "model.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="ascii")
            (output / "model.stl").write_text("solid scan2cad\nendsolid scan2cad\n", encoding="ascii")
            (output / "model.cad.json").write_text(
                json.dumps({"family": "GENERAL_ARBITRARY_BREP", "parameters": {}}),
                encoding="utf-8",
            )
            (output / "model.py").write_text("# generated candidate\n", encoding="utf-8")
            (output / "validation.json").write_text('{"brep_valid":true,"solid_count":1,"step_roundtrip_valid":true}', encoding="utf-8")
            return {"primitives": [], "metrology": {"rms_deviation_mm": 0.02}}

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", FakeEngine)
    monkeypatch.setattr(ms, "cad_validate", lambda pid, cid: {"status": "VALID", "candidate_id": cid})
    result = ms.scan_to_cad(
        project_id=pending["project_id"],
        asset_id=pending["asset_id"],
        expected_revision=pending["revision"],
        scale_mm_per_source_unit=1.0,
        confirm_reconstruction=True,
    )
    assert result["status"] == "REVIEW_REQUIRED", result
    assert result["validation"]["status"] == "VALID"
    assert "model.step" in result["artifacts"]
    assert Path(result["artifacts"]["model.step"]["path"]).is_file()


@pytest.fixture
def mcp_env(tmp_path: Path) -> Generator[tuple[str, str, Path], None, None]:
    ws = tmp_path / "workspace"
    ms._data_dir = ws
    ms._store_instance = Store(ws)
    store = ms.get_store()
    with store.transaction() as c:
        pid = ident("project")
        c.execute("INSERT INTO projects(id, name, revision, created_at) VALUES (?, ?, ?, ?)",
                  (pid, "Synthetic MCP Test", 1, "2026-11-07T10:00:00Z"))
        # Add asset
        aid = ident('asset')
        rel_path = f"raw/{aid}.ply"
        abs_path = store.path(pid, rel_path)
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_bytes(PLY.read_bytes())
        import hashlib
        sha = hashlib.sha256(PLY.read_bytes()).hexdigest()
        c.execute("INSERT INTO assets(id, project_id, kind, relative_path, sha256, original_name, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (aid, pid, "ply", rel_path, sha, "fixture.ply", "2026-11-07T10:00:00Z"))
        c.execute("INSERT INTO calibrations(asset_id, project_id, scale, reference_id, created_at) VALUES (?, ?, ?, ?, ?)",
                  (aid, pid, 1.0, "cal-ref", "2026-11-07T10:00:00Z"))
        for index in range(4):
            c.execute("INSERT INTO constraints(id,project_id,type,target,operator,value,source,description,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (f"constraint-{index}", pid, "LIMIT", f"dimension-{index}", ">=", json.dumps(index + 1), "USER", "test constraint", "2026-11-07T10:00:00Z"))
    yield pid, aid, ws


def test_manual_fixture_cut_mcp_preview_is_bounded_and_not_duplicated(mcp_env: tuple[str, str, Path], tmp_path: Path) -> None:
    import trimesh

    scan = tmp_path / "cut-preview.stl"
    trimesh.creation.icosphere(subdivisions=4, radius=10).export(scan)
    imported = ms.scan_import(str(scan), "Cut preview")
    calibrated = ms.scan_set_scale(imported["project_id"], imported["asset_id"], imported["revision"],
                                   1.0, "synthetic test scale")
    result = ms.manual_fixture_cut_propose(
        imported["project_id"], imported["asset_id"], calibrated["revision"],
        [0.0, 0.0, 0.0], [0.0, 0.0, 1.0], -1, 0.0,
    )

    assert result["candidate_created"] is False
    assert result["mesh_review"]["candidate_created"] is False
    assert len(result["mesh_review"]["removed_preview"]) <= 256
    assert len(result["mesh_review"]["uncertain_preview"]) <= 256
    assert len(result["mesh_review"]["after_preview"]["display_points"]) <= 256
    assert "removed_preview" not in result
    assert "uncertain_preview" not in result
    assert "after_preview" not in result
    assert len(json.dumps(result, separators=(",", ":")).encode("utf-8")) < 100_000


def test_scan_to_cad_reports_open_surface_without_publishing_candidate(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pid, aid, _ = mcp_env

    class OpenEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            output.mkdir(parents=True)
            (output / "validation.json").write_text(json.dumps({
                "status": "INSUFFICIENT_DATA", "surface_topology": {
                    "boundary_edges": 12, "nonmanifold_edges": 0, "can_form_solid": False,
                    "boundary_preview_mm": [[1, 2, 3]],
                },
            }), encoding="utf-8")
            return {"status": "OPEN_SURFACE"}

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", OpenEngine)
    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=1)
    assert result["status"] == "OPEN_SURFACE"
    assert result["surface_topology"]["boundary_edges"] == 12
    assert result["surface_topology"]["boundary_preview_mm"] == [[1, 2, 3]]
    assert result["question"]
    assert result["revision"] == 1
    assert ms.project_get_context(pid)["artifacts"] == []


def test_scan_to_cad_preserves_mesh_refusal_without_publishing_candidate(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pid, aid, _ = mcp_env

    class RefusedEngine:
        def process_and_reconstruct(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            return {
                "status": "REVIEW_REQUIRED",
                "reason_code": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "validation_reason": "BOUNDARY_GEOMETRY_CHANGED",
                "question": "Can you provide a verified mesh with fewer faces?",
                "maximum_faces": 80_000,
            }

    before = ms.project_get_context(pid)
    monkeypatch.setattr(ms, "_new_smart_gpu_engine", RefusedEngine)
    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=1)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason_code"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
    assert result["validation_reason"] == "BOUNDARY_GEOMETRY_CHANGED"
    assert result["maximum_faces"] == 80_000 and result["question"]
    assert "candidate_id" not in result
    after = ms.project_get_context(pid)
    assert after["project"]["revision"] == before["project"]["revision"] == result["revision"] == 1
    assert after["assets"] == before["assets"]
    assert after["artifacts"] == []


def test_scan_to_cad_candidate_keeps_observed_open_boundaries_in_mcp_lineage(mcp_env: tuple[str, str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery import general_reconstruction

    pid, aid, _ = mcp_env
    boundaries = [{'status':'OBSERVED_BOUNDARY','kind':'OPEN_BOUNDARY_ENVELOPE','edge_count':12,
                   'min':[0.,0.,0.],'max':[1.,1.,0.]}]

    class OpenEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            output.mkdir(parents=True, exist_ok=True)
            return {'status':'OPEN_SURFACE'}

    def prepare(_raw: bytes, _kind: str, _scale: float, output_dir: Path) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir/'model.step').write_bytes(b'step')
        (output_dir/'model.cad.json').write_text(json.dumps({'family':'GENERAL_ARBITRARY_BREP'}))
        (output_dir/'validation.json').write_text(json.dumps({
            'status':'OPEN_SURFACE','certified':False,'volume_mm3':None,
            'step_roundtrip_valid':None,'solid_count':0,
            'unknown_regions':[{'status':'UNKNOWN','reason':'UNOBSERVED_SOURCE_SURFACE'}],
            'observed_open_boundaries':boundaries,
        }))
        return {'status':'OPEN_SURFACE_DRAFT',
                'unknown_regions':[{'status':'UNKNOWN','reason':'UNOBSERVED_SOURCE_SURFACE'}],
                'simplification_deviation':{'kind':'SAMPLED_ESTIMATE','max_mm':0.01,'certified':False}}

    monkeypatch.setattr(ms, '_new_smart_gpu_engine', OpenEngine)
    monkeypatch.setattr(general_reconstruction, 'prepare_open_surface_draft', prepare)
    monkeypatch.setattr(ms, 'cad_validate', lambda *_args, **_kwargs: {'status':'OPEN_SURFACE'})

    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=1)

    assert result['status'] == 'REVIEW_REQUIRED', result
    lineage_path = Path(result['artifacts']['lineage.json']['path'])
    assert json.loads(lineage_path.read_text())['observed_open_boundaries'] == boundaries


def test_scan_to_cad_candidate_preserves_planar_patch_report_from_open_surface_preflight(
        mcp_env: tuple[str, str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pid, aid, _ = mcp_env
    planar_aggregation = {
        'kind': 'SAMPLED_ESTIMATE',
        'patch_count': 3,
        'merged_face_count': 17,
        'exported_face_count': 4,
        'max_projection_mm': 0.012,
        'tolerance_mm': 0.02,
        'certified': False,
    }
    boundaries = [{'status': 'OBSERVED_BOUNDARY', 'kind': 'OPEN_BOUNDARY_ENVELOPE', 'edge_count': 8}]

    class PreflightEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            output.mkdir(parents=True, exist_ok=True)
            (output / 'model.step').write_bytes(b'step')
            (output / 'model.cad.json').write_text(json.dumps({'family': 'GENERAL_ARBITRARY_BREP'}))
            (output / 'validation.json').write_text(json.dumps({
                'status': 'OPEN_SURFACE', 'certified': False, 'volume_mm3': None,
                'step_roundtrip_valid': None, 'solid_count': 0,
                'unknown_regions': [{'status': 'UNKNOWN', 'reason': 'UNOBSERVED_SOURCE_SURFACE'}],
                'observed_open_boundaries': boundaries,
            }))
            return {
                'status': 'OPEN_SURFACE_DRAFT',
                'metrology': {},
                'unknown_regions': [{'status': 'UNKNOWN', 'reason': 'UNOBSERVED_SOURCE_SURFACE'}],
                'observed_open_boundaries': boundaries,
                'planar_patch_aggregation': planar_aggregation,
                'mesh_preprocessing': {'edge_topology_backend': 'cuda'},
                'execution': {'mode': 'OPEN_SURFACE_PREFLIGHT', 'device': 'CPU'},
            }

    monkeypatch.setattr(ms, '_new_smart_gpu_engine', PreflightEngine)
    monkeypatch.setattr(ms, 'cad_validate', lambda *_args, **_kwargs: {'status': 'OPEN_SURFACE'})

    result = ms.scan_to_cad(project_id=pid, asset_id=aid, expected_revision=1)

    assert result['status'] == 'REVIEW_REQUIRED', result
    assert result['planar_patch_aggregation'] == planar_aggregation
    assert result['execution'] == {'mode': 'OPEN_SURFACE_PREFLIGHT', 'device': 'CPU'}
    lineage_path = Path(result['artifacts']['lineage.json']['path'])
    lineage = json.loads(lineage_path.read_text())
    assert lineage['planar_patch_aggregation'] == planar_aggregation
    assert lineage['execution'] == {'mode': 'OPEN_SURFACE_PREFLIGHT', 'device': 'CPU'}
    assert lineage['observed_open_boundaries'] == boundaries
    validation_path = Path(result['artifacts']['validation.json']['path'])
    validation = json.loads(validation_path.read_text())
    assert validation['planar_patch_aggregation'] == planar_aggregation
    assert validation['mesh_preprocessing'] == {'edge_topology_backend': 'cuda'}
    assert validation['execution'] == {'mode': 'OPEN_SURFACE_PREFLIGHT', 'device': 'CPU'}


def test_mcp_boundary_preview_uses_source_units_and_checks_integrity(mcp_env: tuple[str, str, Path], tmp_path: Path) -> None:
    import numpy as np
    import trimesh
    mesh = trimesh.creation.box(extents=(40, 20, 8))
    mesh.update_faces(np.arange(len(mesh.faces)-1))
    path = tmp_path / 'open.stl'
    mesh.export(path)
    imported = ms.scan_import(str(path), 'Open scan')
    preview = ms.scan_boundary_preview(imported['project_id'], imported['asset_id'])
    assert preview['status'] == 'OPEN_BOUNDARY'
    assert preview['units'] == 'source_units'
    assert preview['frame_id'] == 'SCAN_RAW'
    assert preview['boundary_edge_count'] == 3
    assert len(preview['display_points']) == 3
    assert ms.project_get_context(imported['project_id'])['project']['revision'] == imported['revision']
    calibration = ms.scan_set_scale(imported['project_id'], imported['asset_id'], imported['revision'], 2.0, 'measured reference')
    scaled = ms.scan_boundary_preview(imported['project_id'], imported['asset_id'])
    assert calibration['status'] == 'CALIBRATED'
    assert scaled['units'] == 'mm' and scaled['frame_id'] == 'SCAN_CALIBRATED'
    assert np.allclose(scaled['display_points'], np.asarray(preview['display_points']) * 2)
    Path(imported['source_path']).write_bytes(b'tampered')
    assert ms.scan_boundary_preview(imported['project_id'], imported['asset_id'])['status'] == 'INTEGRITY_ERROR'


def test_mcp_boundary_preview_does_not_claim_ply_has_no_open_edges(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, _ = mcp_env
    result = ms.scan_boundary_preview(pid, aid)
    assert result['status'] == 'BOUNDARY_UNAVAILABLE'
    assert result['reason'] == 'MESH_TOPOLOGY_NOT_ANALYZED'


def test_mcp_project_tools(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, ws = mcp_env
    ctx = ms.project_get_context(pid)
    assert ctx["status"] == "OK"
    assert ctx["project"]["id"] == pid
    assert len(ctx["assets"]) == 1

    obs = ms.project_list_observations(pid, aid)
    assert obs["status"] == "REVIEW_REQUIRED"
    assert any(o["type"] == "BOUNDING_BOX" for o in obs["observations"])
    detected = [o for o in obs["observations"] if o["type"] == "DETECTED_FAMILY"]
    assert any(o.get("family") == "PLATE_FOUR_HOLES" for o in detected)
    assert all(o["confidence"] is None and o["status"] == "REVIEW_REQUIRED" for o in detected)

    constraints = ms.project_list_constraints(pid)
    assert constraints["status"] == "OK"
    assert len(constraints["constraints"]) >= 4


def test_mcp_can_add_a_project_constraint(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env

    result = ms.project_add_constraint(
        pid, "HARD", "length", "==", 80.0, description="Ověřená délka dílu"
    )

    assert result["status"] == "CREATED"
    assert result["constraint"]["target"] == "length"
    constraints = ms.project_list_constraints(pid)["constraints"]
    assert any(item["id"] == result["constraint"]["id"] for item in constraints)
    events = ms.project_get_events(pid)
    assert events["status"] == "OK"
    assert any(event["detail"].get("constraint_id") == result["constraint"]["id"]
               for event in events["events"])


def test_mcp_project_list_is_compact_and_supports_resuming_work(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env

    result = ms.project_list()

    assert result["status"] == "OK"
    assert len(result["projects"]) == 1
    project = result["projects"][0]
    assert project["id"] == pid
    assert project["name"] == "Synthetic MCP Test"
    assert project["revision"] == 1
    assert "created_at" in project
    assert "relative_path" not in project


def test_mcp_scan_intake_reports_unknown_units_and_calibrates_explicitly(mcp_env: tuple[str, str, Path]) -> None:
    _, _, _ = mcp_env
    imported = ms.scan_import(str(PLY), "MCP intake test")
    assert imported["status"] == "IMPORTED"
    assert imported["units"] == "UNKNOWN"
    assert imported["scale_mm_per_source_unit"] is None
    assert Path(imported["source_path"]).is_file()
    assert "reference" in imported["next_question"].lower()

    assessment = ms.scan_assess(imported["project_id"], imported["asset_id"])
    assert assessment["needs_user_input"] is True
    assert assessment["units"] == "UNKNOWN"

    calibrated = ms.scan_set_scale(imported["project_id"], imported["asset_id"],
                                   expected_revision=1, scale_mm_per_source_unit=1.0,
                                   reference_id="Test gauge 80 mm")
    assert calibrated["status"] == "CALIBRATED"
    assert calibrated["revision"] == 2
    assert ms.scan_assess(imported["project_id"], imported["asset_id"])["needs_user_input"] is False


def test_mcp_scan_assessment_scales_bounds_when_units_are_mm(mcp_env: tuple[str, str, Path]) -> None:
    imported = ms.scan_import(str(PLY), "Scaled assessment")
    result = ms.scan_set_scale(imported['project_id'], imported['asset_id'],
                               expected_revision=1, scale_mm_per_source_unit=2.0,
                               reference_id='measured reference')
    assert result['status'] == 'CALIBRATED'
    assessment = ms.scan_assess(imported['project_id'], imported['asset_id'])
    assert assessment['units'] == 'mm'
    assert assessment['bounds'] == pytest.approx([160.0, 80.0, 10.0])


def test_mcp_geometry_tools(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, ws = mcp_env
    dist = ms.geometry_measure_distance([0, 0, 0], [10, 0, 0])
    assert dist["distance_mm"] == 10.0

    region = ms.geometry_inspect_region(pid, aid, x_min=-100, x_max=100)
    assert region["status"] == "OK"
    assert region["point_count"] > 100
    assert len(region["centroid"]) == 3

    plane = ms.geometry_fit_plane(pid, aid, distance_threshold_mm=0.5)
    assert plane["status"] == "OK"
    assert plane["inlier_count"] > 0
    assert len(plane["normal"]) == 3

    cyl = ms.geometry_fit_cylinder(pid, aid, radius_hint_mm=10.0)
    assert cyl["status"] == "OK"
    assert cyl["radius_mm"] > 0

    sphere = ms.geometry_fit_sphere(pid, aid, distance_threshold_mm=2.0)
    assert sphere["status"] in ("OK", "DEGENERATE")

    gdt = ms.metrology_evaluate_gdt(pid, aid)
    assert "status" in gdt
    assert "compliance_percent" in gdt
    assert len(gdt["checks"]) >= 1

    tune = ms.cad_autotune_parameters(pid, aid, grid_step_mm=0.5)
    assert tune == {
        "status": "AUTOTUNE_UNAVAILABLE",
        "candidate_created": False,
        "reason": "FEATURE_GRAPH_PRESERVATION_REQUIRED",
    }


def test_mcp_cad_validate_returns_unknown_regions_from_lineage(monkeypatch: pytest.MonkeyPatch) -> None:
    regions = [{"min": [1, 2, 3], "max": [4, 5, 6], "reason": "REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN"}]

    class Cursor:
        def __init__(self, row: Any) -> None:
            self.row = row

        def fetchone(self) -> Any:
            return self.row

        def fetchall(self) -> Any:
            return self.row

    class Connection:
        def __enter__(self) -> Connection:
            return self

        def __exit__(self, *_: Any) -> Literal[False]:
            return False

        def execute(self, query: str, _params: tuple[Any, ...]) -> Cursor:
            if "kind='model.step'" in query:
                return Cursor({"candidate_id": "cad-test"})
            if "kind='lineage.json'" in query:
                return Cursor({"relative_path": "cad/cad-test/lineage.json", "sha256": "lineage-sha"})
            if "FROM events" in query and "CAD_COMPILED" in query:
                return Cursor([])
            raise AssertionError(f"Unexpected query: {query}")

    class FakeStore:
        def connect(self) -> Connection:
            return Connection()

        def read_checked(self, project_id: str, relative_path: str, sha256: str) -> bytes:
            assert (project_id, relative_path, sha256) == ("project-test", "cad/cad-test/lineage.json", "lineage-sha")
            return json.dumps({"unknown_regions": regions}).encode("utf-8")

    monkeypatch.setattr(ms, "get_store", FakeStore)
    monkeypatch.setattr(ms, "validate_candidate_geometry", lambda *_: {"status": "OPEN_SURFACE", "solid_count": 0})

    result = ms.cad_validate("project-test", "cad-test")

    assert result["unknown_regions"] == regions
    assert result["unknown_regions_status"] == "AVAILABLE"


def test_mcp_cad_validate_does_not_infer_no_unknown_regions_from_missing_lineage(monkeypatch: pytest.MonkeyPatch) -> None:
    class Cursor:
        def __init__(self, row: Any) -> None:
            self.row = row

        def fetchone(self) -> Any:
            return self.row

        def fetchall(self) -> Any:
            return self.row

    class Connection:
        def __enter__(self) -> Connection:
            return self

        def __exit__(self, *_: Any) -> Literal[False]:
            return False

        def execute(self, query: str, _params: tuple[Any, ...]) -> Cursor:
            if "kind='model.step'" in query:
                return Cursor({"candidate_id": "cad-test"})
            if "kind='lineage.json'" in query:
                return Cursor(None)
            if "FROM events" in query and "CAD_COMPILED" in query:
                return Cursor([])
            raise AssertionError(f"Unexpected query: {query}")

    class FakeStore:
        def connect(self) -> Connection:
            return Connection()

        def read_checked(self, *_: Any) -> bytes:
            raise AssertionError("Missing lineage must not be read")

    monkeypatch.setattr(ms, "get_store", FakeStore)
    monkeypatch.setattr(ms, "validate_candidate_geometry", lambda *_: {"status": "OPEN_SURFACE", "solid_count": 0})

    result = ms.cad_validate("project-test", "cad-test")

    assert result["unknown_regions"] is None
    assert result["unknown_regions_status"] == "UNKNOWN"


def test_mcp_cad_tools(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, ws = mcp_env
    assert ms.cad_rebuild(pid)["status"] == "NEEDS_PARAMETERS"
    params = {"length": 80, "width": 40, "thickness": 5, "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24}
    assert ms.cad_rebuild(pid, "PLATE_FOUR_HOLES", params)["status"] == "REVISION_REQUIRED"
    store = ms.get_store()
    with store.connect() as connection:
        expected_revision = store.project(connection, pid)["revision"]

    rebuilt_plate = ms.cad_rebuild(pid, "PLATE_FOUR_HOLES", params, expected_revision=expected_revision)
    assert rebuilt_plate["status"] == "BUILT", rebuilt_plate
    assert rebuilt_plate["volume_mm3"] > 10000
    assert rebuilt_plate["artifacts"]["model.step"]["path"]
    with store.connect() as connection:
        expected_revision = store.project(connection, pid)["revision"]
    rebuilt_sleeve = ms.cad_rebuild(
        pid, "COAXIAL_THROUGH_BORE_SLEEVE", {"outer_radius": 15, "bore_radius": 6, "height": 16},
        expected_revision=expected_revision,
    )
    assert rebuilt_sleeve["status"] == "BUILT"
    assert rebuilt_sleeve["volume_mm3"] > 9000

    val = ms.cad_validate(pid, rebuilt_sleeve["candidate_id"])
    assert val["status"] == "VALID"
    assert val["brep_valid"] is True
    assert val["solid_count"] == 1
    assert val["volume_mm3"] > 9000
    assert ms.cad_validate(pid, "missing-candidate")["status"] == "NOT_FOUND"
    artifact = ms.cad_get_artifact(pid, rebuilt_sleeve["artifacts"]["model.step"]["id"])
    assert artifact["status"] == "READY"
    assert Path(artifact["path"]).is_file()


def test_mcp_candidate_exports_are_checked_and_candidate_bound(mcp_env: tuple[str, str, Path]) -> None:
    import hashlib
    import zipfile

    pid, _, _ = mcp_env
    store = ms.get_store()
    with store.connect() as connection:
        expected_revision = store.project(connection, pid)["revision"]
    built = ms.cad_rebuild(
        pid, "PLATE_FOUR_HOLES",
        {"length": 80, "width": 40, "thickness": 5,
         "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24},
        expected_revision=expected_revision,
    )
    assert built["status"] == "BUILT"
    cid = built["candidate_id"]
    assert ms.cad_export_metrology_report(pid, cid)["status"] == "NEEDS_METROLOGY_DATA"

    dxf = ms.cad_export_dxf(pid, cid)
    bundle = ms.cad_export_bundle(pid, cid)
    candidate_model = built["artifacts"]["model.cad.json"]["path"]
    model_doc = json.loads(Path(candidate_model).read_text(encoding="utf-8"))
    model_doc["metrology"] = {"rms_deviation_mm": 0.021, "max_deviation_mm": 0.083,
                              "point_count": 1200, "measurement_source": "synthetic test fixture"}
    model_raw = (json.dumps(model_doc, sort_keys=True, indent=2) + "\n").encode()
    Path(candidate_model).write_bytes(model_raw)
    with ms.get_store().transaction() as connection:
        connection.execute("UPDATE artifacts SET sha256=? WHERE project_id=? AND candidate_id=? AND kind='model.cad.json'",
                           (hashlib.sha256(model_raw).hexdigest(), pid, cid))
    report = ms.cad_export_metrology_report(pid, cid)

    for result, expected_kind in (
        (dxf, "model.dxf"),
        (bundle, "candidate.zip"),
        (report, "metrology-report.html"),
    ):
        assert result["status"] == "READY", result
        assert result["candidate_id"] == cid
        assert result["kind"] == expected_kind
        raw = Path(result["path"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == result["sha256"]
        assert result["candidate_status"] == "CANDIDATE"

    assert b"SECTION" in Path(dxf["path"]).read_bytes()
    with zipfile.ZipFile(bundle["path"]) as archive:
        assert {"model.step", "model.cad.json", "validation.json"}.issubset(archive.namelist())
    report_html = Path(report["path"]).read_text(encoding="utf-8").lower()
    assert "<!doctype html" in report_html
    assert "není to fyzické měření ani iso certifikát" in report_html
    assert ms.cad_export_dxf(pid, "missing-candidate")["status"] == "NOT_FOUND"
    Path(candidate_model).write_bytes(b"tampered")
    assert ms.cad_export_dxf(pid, cid)["status"] == "INTEGRITY_ERROR"


def test_mcp_frame_alignment_is_proposal_then_explicit_registration(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, ws = mcp_env
    proposal = ms.frame_propose_alignment(pid, aid)
    assert proposal["status"] == "PROPOSED_PENDING_CONFIRMATION"
    assert proposal["requires_user_confirmation"] is True
    assert proposal["registration_id"] is None

    declined = ms.frame_register(
        pid, aid, 1, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=False,
    )
    assert declined["status"] == "CONFIRMATION_REQUIRED"
    assert ms.project_get_context(pid)["project"]["revision"] == 1

    registered = ms.frame_register(
        pid, aid, 1, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=True,
    )
    assert registered["status"] == "REGISTERED"
    assert registered["revision"] == 2
    assert registered["uncertainty"]["status"] == "UNKNOWN"
    assert "NOT_INDEPENDENTLY_REGISTERED" in registered["warnings"]

    retrieved = ms.frame_get(pid, aid)
    assert retrieved["status"] == "REGISTERED"
    assert retrieved["sha256"] == registered["sha256"]
    assert retrieved["source_sha256"] == proposal["source_sha256"]
    stale = ms.frame_register(
        pid, aid, 1, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=True,
    )
    assert stale["status"] == "REVISION_CONFLICT"
    repeated = ms.frame_register(
        pid, aid, 2, proposal["rotation_deg"], proposal["translation_mm"],
        "synthetic fixture reference", user_confirmed=True,
    )
    assert repeated["status"] == "ALREADY_REGISTERED"
    (ws / f"project_files/{pid}/raw/{aid}.ply").write_bytes(b"tampered")
    assert ms.frame_get(pid, aid)["status"] == "INTEGRITY_ERROR"


def test_mcp_compile_ir_persists_downloadable_candidate(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "parameters": {"length": 80.0, "width": 40.0, "thickness": 6.0,
                        "hole_diameter": 5.0, "pitch_x": 50.0, "pitch_y": 24.0},
        "features": [
            {"id": "base", "operation": "EXTRUDED_RECTANGLE",
             "parameters": {"length": "length", "width": "width", "height": "thickness"}},
            {"id": "holes", "operation": "HOLE_PATTERN", "depends_on": ["base"],
             "target": "base", "diameter": "hole_diameter", "pitch_x": "pitch_x",
             "pitch_y": "pitch_y", "depth_mode": "THROUGH"},
        ],
        "result_feature_id": "holes",
    }
    result = ms.cad_compile_ir(pid, ir)
    assert result["status"] == "COMPILED"
    assert Path(result["artifacts"]["model.step"]["path"]).is_file()
    assert ms.cad_validate(pid, result["candidate_id"])["status"] == "VALID"


def test_mcp_raw_script_execution_is_disabled(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pid, _, _ = mcp_env
    from scan2cad_recovery import cad_worker

    def worker_must_not_run(*args: Any, **kwargs: Any) -> NoReturn:
        raise AssertionError("MCP must never execute arbitrary Python source")

    monkeypatch.setattr(cad_worker, "build_from_script", worker_must_not_run)
    script = "import pathlib; pathlib.Path('mcp-script-ran').write_text('bad')"
    result = ms.cad_compile_script(pid, script)
    assert result == {
        "status": "RAW_SCRIPT_EXECUTION_DISABLED",
        "project_id": pid,
        "replacement": "cad_compile_ir",
    }
    assert not (mcp_env[2] / "mcp-script-ran").exists()


def test_mcp_workflow_and_questions(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, ws = mcp_env
    store = ms.get_store()
    with store.transaction() as c:
        c.execute("DELETE FROM calibrations WHERE project_id=? AND asset_id=?", (pid, aid))
    q = ms.question_get_pending(pid)
    assert q["status"] == "OK"
    assert len(q["pending_questions"]) == 1
    assert "default" not in q["pending_questions"][0]

    question_id = q["pending_questions"][0]["id"]
    resolved = ms.question_resolve(pid, question_id, '{"scale_mm_per_source_unit":1,"reference_id":"test gauge"}')
    assert resolved["status"] == "RESOLVED"
    assert ms.scan_assess(pid, aid)["needs_user_input"] is False
    assert ms.question_resolve(pid, question_id, "CONFIRMED")["status"] == "NOT_PENDING"

    assert ms.workflow_get_status(pid)["status"] == "NO_WORKFLOW"
    with store.transaction() as c:
        c.execute("INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                  ("wf-mcp-test", pid, "REVERSE_ENGINEERING", "RUNNING", "RECONSTRUCTION", "{}", "now", "now"))
    wf = ms.workflow_get_status(pid)
    assert wf["status"] == "OK"
    assert wf["workflows"][0]["status"] == "RUNNING"
    assert ms.workflow_pause(pid)["status"] == "PAUSED"
    assert ms.workflow_resume(pid)["status"] == "RUNNING"
    assert ms.workflow_cancel(pid)["status"] == "CANCELLED"
    assert ms.workflow_get_status(pid)["workflows"][0]["status"] == "CANCELLED"


def test_scale_question_rejects_weak_answers_without_resuming(mcp_env: tuple[str, str, Path]) -> None:
    pid, aid, _ = mcp_env
    store = ms.get_store()
    with store.transaction() as c:
        c.execute("DELETE FROM calibrations WHERE project_id=? AND asset_id=?", (pid, aid))
        workflow_id = f"wf-scale-question-{aid}"
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (workflow_id, pid, "REVERSE_ENGINEERING", "WAITING_FOR_INPUT", "ASK_USER", "{}", "now", "now"),
        )
    question = ms.question_get_pending(pid, aid)["pending_questions"][0]
    with store.transaction() as c:
        c.execute("UPDATE questions SET workflow_id=? WHERE id=?", (workflow_id, question["id"]))
    with store.connect() as c:
        before = c.execute("SELECT revision FROM projects WHERE id=?", (pid,)).fetchone()["revision"]

    for answer in (
        "{}",
        '{"scale_mm_per_source_unit":0,"reference_id":"gauge"}',
        '{"scale_mm_per_source_unit":-1,"reference_id":"gauge"}',
        '{"scale_mm_per_source_unit":1,"reference_id":"  "}',
        '{"scale_mm_per_source_unit":1e999,"reference_id":"gauge"}',
    ):
        result = ms.question_resolve(pid, question["id"], answer)
        assert result["status"] == "INVALID_ANSWER"
        assert ms.scan_assess(pid, aid)["needs_user_input"] is True
        with store.connect() as c:
            workflow = c.execute("SELECT status FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        assert workflow["status"] == "WAITING_FOR_INPUT"

    pending = ms.question_get_pending(pid, aid)["pending_questions"]
    assert [item["id"] for item in pending] == [question["id"]]
    with store.connect() as c:
        after = c.execute("SELECT revision FROM projects WHERE id=?", (pid,)).fetchone()["revision"]
    assert after == before


def test_mcp_workflow_status_bounds_saved_preview_without_losing_review_state(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env
    store = ms.get_store()
    points = [[float(index), float(index + 1), float(index + 2)] for index in range(2400)]
    payload = {
        "mesh_review": {
            "status": "REVIEW_REQUIRED",
            "after_preview": {"display_points": points},
            "removed_preview": points,
            "unknown_regions": [{"reason": "occluded surface", "bounds": [[0, 0, 0], [1, 1, 1]]}],
        },
        "next_action": "ASK_USER",
    }
    with store.transaction() as c:
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            ("wf-large-preview", pid, "CLEANING", "REVIEW_REQUIRED", "REVIEW",
             json.dumps(payload), "now", "now"),
        )

    response = ms.workflow_get_status(pid)
    workflow = next(item for item in response["workflows"] if item["id"] == "wf-large-preview")
    review = workflow["payload"]["mesh_review"]
    display = review["after_preview"]["display_points"]

    assert workflow["status"] == "REVIEW_REQUIRED"
    assert workflow["payload"]["next_action"] == "ASK_USER"
    assert review["status"] == "REVIEW_REQUIRED"
    assert len(display) == 64
    assert review["after_preview"]["display_points_original_count"] == 2400
    assert review["after_preview"]["display_points_truncated"] is True
    assert len(review["removed_preview"]) == 64
    assert review["removed_preview_original_count"] == 2400
    expected_mesh_review = payload["mesh_review"]
    assert isinstance(expected_mesh_review, dict)
    assert review["unknown_regions"] == expected_mesh_review["unknown_regions"]

    with store.connect() as c:
        saved = json.loads(c.execute(
            "SELECT payload FROM workflows WHERE id=?", ("wf-large-preview",)
        ).fetchone()[0])
    assert len(saved["mesh_review"]["after_preview"]["display_points"]) == 2400


def test_mcp_can_create_project_bound_workflows(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env

    invalid = ms.workflow_create(pid, "NOT_A_WORKFLOW", {})
    assert invalid["status"] == "INVALID_REQUEST"
    assert ms.workflow_get_status(pid)["status"] == "NO_WORKFLOW"

    created = ms.workflow_create(pid, "DESIGN_AROUND", {"clearance_mm": 0.3})
    assert created["status"] == "CREATED"
    assert created["type"] == "DESIGN_AROUND"
    assert created["workflow_status"] == "RUNNING"
    assert created["current_step"] == "GENERATE_HYPOTHESES"

    state = ms.workflow_get_status(pid)
    assert state["status"] == "OK"
    assert state["workflows"][0]["id"] == created["workflow_id"]
    assert state["workflows"][0]["payload"]["parameters"] == {"clearance_mm": 0.3}
    events = ms.project_get_events(pid)
    assert any(event["type"] == "WORKFLOW_CREATED" and
               event["detail"]["workflow_id"] == created["workflow_id"]
               for event in events["events"])

    with ms.get_store().transaction() as connection:
        connection.execute("DELETE FROM calibrations WHERE project_id=?", (pid,))
    waiting_for_scale = ms.workflow_create(pid)
    assert waiting_for_scale["status"] == "CREATED"
    assert waiting_for_scale["current_step"] == "REQUEST_CALIBRATION"


def test_agent_registrations_antigravity_codex_opencode(tmp_path: Path) -> None:
    from scan2cad_recovery.opencode_bridge import (
        ensure_antigravity_mcp_registered,
        ensure_codex_mcp_registered,
        verify_agent_integration,
    )
    ag = ensure_antigravity_mcp_registered(tmp_path)
    assert ag["status"] == "CONFIG_WRITTEN_NOT_VERIFIED"
    assert ag["agent"] == "Antigravity"
    config_path = ag["config_path"]
    assert isinstance(config_path, str)
    ag_cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    assert "scan2cad" in ag_cfg["mcpServers"]

    cdx = ensure_codex_mcp_registered(tmp_path)
    assert cdx["status"] == "MANUAL_SETUP_REQUIRED"
    assert cdx["agent"] == "Codex"
    codex_args = cdx["args"]
    assert isinstance(codex_args, list)
    assert all(isinstance(argument, str) for argument in codex_args)
    assert codex_args[1] == "scan2cad_recovery.mcp_server"
    assert not (tmp_path / '.codex').exists()

    before = {Path(config_path): Path(config_path).read_bytes()}
    rep = verify_agent_integration(tmp_path)
    assert rep["status"] == "NOT_VERIFIED"
    antigravity_report = rep["antigravity"]
    assert isinstance(antigravity_report, dict)
    assert antigravity_report["status"] == "NOT_CHECKED"
    codex_report = rep["codex"]
    assert isinstance(codex_report, dict)
    assert codex_report["status"] == "NOT_CHECKED"
    assert all(p.read_bytes() == content for p, content in before.items())


@pytest.mark.parametrize('kind,relative', [
    ('opencode', 'opencode.json'),
    ('antigravity', '.gemini/antigravity/mcp.json'),
])
@pytest.mark.parametrize('content', [b'{broken', b'{"mcpServers":{"scan2cad":{"command":"other"}},"mcp":{"servers":{"scan2cad":{"command":"other"}}}}'])
def test_mcp_registration_preserves_invalid_and_conflicting_configs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, relative: str, content: bytes) -> None:
    from scan2cad_recovery import opencode_bridge as bridge
    monkeypatch.setenv('USERPROFILE', str(tmp_path / 'profile'))
    config = tmp_path / relative
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_bytes(content)
    register = getattr(bridge, f'ensure_{kind}_mcp_registered')
    with pytest.raises(ValueError):
        register(tmp_path)
    assert config.read_bytes() == content
    assert not (tmp_path / 'profile').exists()


def test_opencode_registration_preserves_unrelated_and_global_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery.opencode_bridge import ensure_opencode_mcp_registered
    profile = tmp_path / 'profile'
    global_file = profile / '.config/opencode/opencode.json'
    global_file.parent.mkdir(parents=True)
    global_file.write_bytes(b'{ invalid global configuration')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    local_file = workspace / 'opencode.json'
    local_file.write_text(json.dumps({'other': 7, 'mcp': {'servers': {'existing': {'command': 'keep'}}}}))
    monkeypatch.setenv('USERPROFILE', str(profile))
    result = ensure_opencode_mcp_registered(workspace)
    assert result['status'] == 'CONFIG_WRITTEN_NOT_VERIFIED'
    assert json.loads(local_file.read_text())['mcp']['servers']['existing'] == {'command': 'keep'}
    assert json.loads(local_file.read_text())['other'] == 7
    assert global_file.read_bytes() == b'{ invalid global configuration'
    before = local_file.read_bytes()
    ensure_opencode_mcp_registered(workspace)
    assert local_file.read_bytes() == before


def test_codex_setup_does_not_write_unsupported_config(tmp_path: Path) -> None:
    from scan2cad_recovery.opencode_bridge import ensure_codex_mcp_registered
    config = tmp_path / '.codex/mcp.json'
    config.parent.mkdir()
    config.write_bytes(b'{broken but preserved')
    result = ensure_codex_mcp_registered(tmp_path)
    assert result['status'] == 'MANUAL_SETUP_REQUIRED'
    assert config.read_bytes() == b'{broken but preserved'


def test_agent_verification_does_not_create_or_modify_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery.opencode_bridge import verify_agent_integration
    profile = tmp_path / 'profile'
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    opencode = workspace / 'opencode.json'
    opencode.write_bytes(b'{ invalid configuration that must not be overwritten')
    monkeypatch.setenv('USERPROFILE', str(profile))
    result = verify_agent_integration(workspace)
    assert result['status'] == 'NOT_VERIFIED'
    opencode_report = result['opencode']
    assert isinstance(opencode_report, dict)
    assert opencode_report['mcp_server_registered'] is None
    assert opencode.read_bytes() == b'{ invalid configuration that must not be overwritten'
    assert not profile.exists()
    assert not (workspace / '.gemini').exists()
    assert not (workspace / '.codex').exists()


def test_agent_verify_cli_is_read_only(tmp_path: Path) -> None:
    import os, subprocess, sys
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    profile = tmp_path / 'profile'
    config = workspace / 'opencode.json'
    original = b'{broken config}'
    config.write_bytes(original)
    result = subprocess.run(
        [sys.executable, '-m', 'scan2cad_recovery.opencode_bridge', '--verify', '--root', str(workspace)],
        cwd=ROOT, env={**os.environ, 'USERPROFILE': str(profile)},
        capture_output=True, text=True, encoding='utf-8', timeout=20, check=True,
    )
    assert json.loads(result.stdout)['status'] == 'NOT_VERIFIED'
    assert config.read_bytes() == original
    assert not profile.exists()
    assert sorted(p.name for p in workspace.iterdir()) == ['opencode.json']


def test_mcp_copilot_returns_candidate_bound_proposal_without_building(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env
    store = ms.get_store()
    with store.connect() as connection:
        expected_revision = store.project(connection, pid)["revision"]
    built = ms.cad_rebuild(
        pid, "PLATE_FOUR_HOLES",
        {"length": 80, "width": 40, "thickness": 5,
         "hole_diameter": 5, "pitch_x": 50, "pitch_y": 24},
        expected_revision=expected_revision,
    )
    assert built["status"] == "BUILT"
    candidate_id = built["candidate_id"]
    with store.connect() as connection:
        before = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]
        expected_revision = store.project(connection, pid)["revision"]

    proposal = ms.cad_copilot_propose(
        pid, candidate_id, "Zvětši tloušťku tělesa o 2 mm",
        expected_revision=expected_revision,
    )

    assert proposal["status"] == "PROPOSAL"
    assert proposal["candidate_id"] == candidate_id
    assert proposal["requires_confirmation"] is True
    assert proposal["parameters"]["thickness"] == 7.0
    with store.connect() as connection:
        after = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]
    assert after == before
    missing = ms.cad_copilot_propose(pid, "missing-candidate", "Změň tloušťku")
    assert missing["status"] == "NOT_FOUND"


def test_mcp_cad_repair_propose_is_safe_and_does_not_build(mcp_env: tuple[str, str, Path]) -> None:
    pid, _, _ = mcp_env
    store = ms.get_store()
    with store.connect() as connection:
        before = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]

    missing = ms.cad_repair_propose("PLATE_FOUR_HOLES", {"length": 80.0})
    assert missing["status"] == "NEEDS_USER_INPUT"
    assert "width" in missing["missing_parameters"]
    assert missing["repaired_parameters"] == {"length": 80.0}


def test_candidate_parameter_reads_reject_tampered_artifact(mcp_env: tuple[str, str, Path], tmp_path: Path) -> None:
    pid, _, _ = mcp_env
    store = ms.get_store()
    candidate_id = "cad-" + "a" * 24
    relative = f"cad/{candidate_id}/model.cad.json"
    staged = tmp_path / "model.cad.json"
    staged.write_text(json.dumps({"family": "PLATE_FOUR_HOLES", "parameters": {"length": 80.0}}))
    digest = store.publish(pid, relative, staged)
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
            (ident("artifact"), pid, candidate_id, "model.cad.json", relative, digest, "2026-01-01T00:00:00Z"),
        )
    with store.connect() as connection:
        before = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]

    assert ms.cad_get_parameters(pid, candidate_id)["parameters"]["length"] == 80.0
    store.path(pid, relative).write_text(json.dumps({"family": "PLATE_FOUR_HOLES", "parameters": {"length": 90.0}}))
    assert ms.cad_get_parameters(pid, candidate_id)["status"] == "CORRUPT_CANDIDATE"
    assert ms.cad_copilot_propose(pid, candidate_id, "Zvětši délku")["status"] == "CORRUPT_CANDIDATE"
    with store.connect() as connection:
        expected_revision = store.project(connection, pid)["revision"]


    proposed = ms.cad_repair_propose(
        "PLATE_FOUR_HOLES",
        {"length": 80.0, "width": 40.0, "thickness": 5.0,
         "hole_diameter": 15.0, "pitch_x": 75.0, "pitch_y": 24.0},
    )
    assert proposed["status"] == "PROPOSAL"
    assert proposed["requires_confirmation"] is True
    assert proposed["repaired_parameters"]["pitch_x"] < 80.0
    with store.connect() as connection:
        after = connection.execute(
            "SELECT count(*) FROM artifacts WHERE project_id=?", (pid,)
        ).fetchone()[0]
    assert after == before


def test_scan_to_cad_persists_scale_question_and_resumes_same_project(mcp_env: tuple[str, str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    started = ms.scan_to_cad(
        input_path=str(PLY), confirm_reconstruction=True, enable_design_intent=False,
    )

    assert started["status"] == "NEEDS_USER_INPUT"
    question = started["pending_question"]
    assert question["id"] == started["question_id"]
    assert question["options"]["asset_id"] == started["asset_id"]

    resolved = ms.question_resolve(
        started["project_id"], question["id"],
        json.dumps({"scale_mm_per_source_unit": 1.0, "reference_id": "synthetic-test-reference"}),
    )
    assert resolved["status"] == "RESOLVED"

    class SurfaceRequiredEngine:
        def process_and_reconstruct(self, source: Path, output: Path, *, scale_mm: float, enable_design_intent: bool) -> dict[str, Any]:
            return {"status": "SURFACE_TOPOLOGY_REQUIRED", "question": "Doplňte geometrii povrchu."}

    monkeypatch.setattr(ms, "_new_smart_gpu_engine", SurfaceRequiredEngine)

    resumed = ms.scan_to_cad(
        project_id=started["project_id"], asset_id=started["asset_id"],
        expected_revision=resolved["revision"], confirm_reconstruction=True,
        enable_design_intent=False,
    )
    assert resumed["project_id"] == started["project_id"]
    assert resumed["asset_id"] == started["asset_id"]
    if resumed['status']=='SURFACE_TOPOLOGY_REQUIRED':
        assert resumed['question'] and not resumed.get('candidate_id')
        return
    assert resumed["status"] in {"REVIEW_REQUIRED", "CANDIDATE_INVALID"}
    assert resumed["validation"]["status"] in {"VALID", "INVALID"}
    assert resumed["candidate_id"]
    step = resumed["artifacts"]["model.step"]
    assert len(step["sha256"]) == 64
    assert Path(step["path"]).is_file()
    import hashlib
    assert hashlib.sha256(Path(step["path"]).read_bytes()).hexdigest() == step["sha256"]


def test_scan_assess_allows_draft_when_calibrated_geometry_is_unclassified(mcp_env: tuple[str, str, Path], tmp_path: Path) -> None:
    import trimesh

    path = tmp_path / "unknown-family.stl"
    trimesh.creation.icosphere(subdivisions=2).export(path)
    imported = ms.scan_import(str(path), "Unknown family assessment")
    assert imported["status"] == "IMPORTED"
    calibrated = ms.scan_set_scale(
        imported["project_id"], imported["asset_id"], expected_revision=1,
        scale_mm_per_source_unit=1.0, reference_id="test scanner scale",
    )
    assert calibrated["status"] == "CALIBRATED"

    assessment = ms.scan_assess(imported["project_id"], imported["asset_id"])

    assert assessment["geometry_review"]["status"] == "UNCLASSIFIED_MESH_DRAFT_AVAILABLE"
    assert assessment["draft_available"] is True
    assert assessment["recommended_action"] == "scan_to_cad"
    assert assessment["needs_user_input"] is False
    assert assessment["question"] is None
    assert assessment["geometry_review"]["optional_question"]


def test_freeform_draft_available_over_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    path = tmp_path / "unknown-family.stl"
    trimesh.creation.icosphere(subdivisions=2).export(path)

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "scan2cad_recovery.mcp_server", "--data-dir", str(tmp_path / "stdio-store")
        ], env={"SCAN2CAD_ALLOWED_FILE_ROOTS": os.environ["SCAN2CAD_ALLOWED_FILE_ROOTS"]})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                imported_response = await session.call_tool("scan_import", {"input_path": str(path)})
                imported = json.loads(_mcp_text(imported_response))
                assert imported["status"] == "IMPORTED"
                calibrated_response = await session.call_tool("scan_set_scale", {
                    "project_id": imported["project_id"], "asset_id": imported["asset_id"],
                    "expected_revision": imported["revision"], "scale_mm_per_source_unit": 1.0,
                    "reference_id": "test scanner scale",
                })
                calibrated = json.loads(_mcp_text(calibrated_response))
                assert calibrated["status"] == "CALIBRATED"
                response = await session.call_tool("scan_assess", {
                    "project_id": imported["project_id"], "asset_id": imported["asset_id"],
                })
                assessment = json.loads(_mcp_text(response))
                assert assessment["geometry_review"]["status"] == "UNCLASSIFIED_MESH_DRAFT_AVAILABLE"
                assert assessment["draft_available"] is True
                assert assessment["recommended_action"] == "scan_to_cad"
                assert assessment["needs_user_input"] is False
                assert assessment["question"] is None
                assert assessment["geometry_review"]["optional_question"]
                assert assessment["mesh_topology"]["status"] == "ASSESSED"
                assert assessment["mesh_topology"]["connected_component_count"] == 1
                assert assessment["mesh_topology"]["source_unchanged"] is True

    anyio.run(run)


def test_scan_assess_reports_components_and_degenerate_fragments_without_removing_them(mcp_env: tuple[str, str, Path], tmp_path: Path) -> None:
    import numpy as np
    import trimesh

    primary = trimesh.creation.icosphere(subdivisions=1)
    fragment_vertices = np.array([[5., 0., 0.], [6., 0., 0.], [7., 0., 0.]])
    vertices = np.vstack([primary.vertices, fragment_vertices])
    fragment = np.arange(len(primary.vertices), len(primary.vertices) + 3)
    faces = np.vstack([primary.faces, fragment])
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    path = tmp_path / "mesh-with-degenerate-fragment.stl"
    stl = mesh.export(file_type="stl")
    assert isinstance(stl, bytes)
    path.write_bytes(stl)
    imported = ms.scan_import(str(path), "Disconnected mesh assessment")
    calibrated = ms.scan_set_scale(
        imported["project_id"], imported["asset_id"], expected_revision=1,
        scale_mm_per_source_unit=1.0, reference_id="test scanner scale",
    )
    assert calibrated["status"] == "CALIBRATED"

    assessment = ms.scan_assess(imported["project_id"], imported["asset_id"])
    topology = assessment["mesh_topology"]

    assert topology["status"] == "ASSESSED"
    assert topology["source_face_count"] == len(faces)
    assert topology["connected_component_count"] == 2
    assert topology["degenerate_face_count"] == 1
    assert [component["triangle_count"] for component in topology["components"]] == [80, 1]
    assert all(component["classification"] == "UNCLASSIFIED" for component in topology["components"])
    assert all(component["automatic_removal"] is False for component in topology["components"])


def test_mcp_stdio_imports_registers_reviews_and_confirms_multiple_scans(tmp_path: Path) -> None:
    import anyio
    import numpy as np
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from scan2cad_recovery.importers import write_binary_ply

    rng = np.random.default_rng(17)
    points = rng.normal(size=(900, 3)) * [13.0, 5.0, 2.0]
    points[:120] += [8.0, -2.0, 1.0]
    angle = 0.8
    rotation = np.array([[np.cos(angle), -np.sin(angle), 0.0],
                         [np.sin(angle), np.cos(angle), 0.0], [0.0, 0.0, 1.0]])
    moving = (points[100:850] - [24.0, -11.0, 6.0]) @ rotation
    first_path = tmp_path / "front-view.ply"
    second_path = tmp_path / "side-view.ply"
    write_binary_ply(first_path, points[:760].astype(np.float32))
    write_binary_ply(second_path, moving.astype(np.float32))
    workspace = tmp_path / "stdio-workspace"

    async def flow() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "scan2cad_recovery.mcp_server", "--data-dir", str(workspace)
        ], env={"SCAN2CAD_ALLOWED_FILE_ROOTS": os.environ["SCAN2CAD_ALLOWED_FILE_ROOTS"]})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                listed = await session.list_tools()
                tool_names = {tool.name for tool in listed.tools}
                assert {"project_add_scan", "multiscan_propose", "multiscan_status",
                        "multiscan_confirm"} <= tool_names

                first_response = await session.call_tool("scan_import", {
                    "input_path": str(first_path), "project_name": "MCP multiscan test"
                })
                first = json.loads(_mcp_text(first_response))
                assert first["status"] == "IMPORTED"
                first_scale_response = await session.call_tool("scan_set_scale", {
                    "project_id": first["project_id"], "asset_id": first["asset_id"],
                    "expected_revision": first["revision"],
                    "scale_mm_per_source_unit": 1.0, "reference_id": "synthetic MCP test",
                })
                first_scale = json.loads(_mcp_text(first_scale_response))
                assert first_scale["status"] == "CALIBRATED"

                second_response = await session.call_tool("project_add_scan", {
                    "project_id": first["project_id"], "input_path": str(second_path),
                    "expected_revision": first_scale["revision"],
                })
                second = json.loads(_mcp_text(second_response))
                assert second["status"] == "IMPORTED"
                second_scale_response = await session.call_tool("scan_set_scale", {
                    "project_id": first["project_id"], "asset_id": second["asset_id"],
                    "expected_revision": second["revision"],
                    "scale_mm_per_source_unit": 1.0, "reference_id": "synthetic MCP test",
                })
                second_scale = json.loads(_mcp_text(second_scale_response))
                assert second_scale["status"] == "CALIBRATED"

                before_response = await session.call_tool("project_get_context", {
                    "project_id": first["project_id"]
                })
                before = json.loads(_mcp_text(before_response))
                original_hashes = {asset["id"]: asset["sha256"] for asset in before["assets"]}
                asset_ids = [first["asset_id"], second["asset_id"]]
                proposal_response = await session.call_tool("multiscan_propose", {
                    "project_id": first["project_id"], "asset_ids": asset_ids,
                    "expected_revision": second_scale["revision"],
                })
                proposal = json.loads(_mcp_text(proposal_response))
                assert proposal["status"] == "REVIEW_REQUIRED"
                assert proposal["candidate_created"] is False

                status_response = await session.call_tool("multiscan_status", {
                    "project_id": first["project_id"], "workflow_id": proposal["workflow_id"]
                })
                status = json.loads(_mcp_text(status_response))
                assert status["status"] == "REVIEW_REQUIRED"

                preview_response = await session.call_tool("multiscan_preview", {
                    "project_id": first["project_id"], "workflow_id": proposal["workflow_id"]
                })
                preview = json.loads(_mcp_text(preview_response))
                assert preview["status"] == "REVIEW_REQUIRED"
                preview_data = preview["preview"]
                assert preview_data["status"] == "PREVIEW_ONLY"
                assert preview_data["display_point_count"] == 128
                assert preview_data["display_point_count_before_compaction"] > 128

                adjust_response = await session.call_tool("multiscan_adjust", {
                    "project_id": first["project_id"], "workflow_id": proposal["workflow_id"],
                    "expected_revision": status["revision"], "asset_id": second["asset_id"],
                    "rotation_delta_deg": [0.0, 0.0, 0.0], "translation_delta": [0.0, 0.0, 0.0],
                })
                adjusted = json.loads(_mcp_text(adjust_response))
                assert adjusted["status"] == "REVIEW_REQUIRED"
                assert adjusted["alignment_state"] == "USER_ADJUSTED"
                assert adjusted["candidate_created"] is False

                confirmed_response = await session.call_tool("multiscan_confirm", {
                    "project_id": first["project_id"], "workflow_id": proposal["workflow_id"],
                    "expected_revision": adjusted["revision"], "confirmed": True,
                })
                confirmed = json.loads(_mcp_text(confirmed_response))
                assert confirmed["status"] == "CONFIRMED"
                assert confirmed["candidate_created"] is False
                assert confirmed["derived_asset_id"]

                after_response = await session.call_tool("project_get_context", {
                    "project_id": first["project_id"]
                })
                after = json.loads(_mcp_text(after_response))
                after_hashes = {asset["id"]: asset["sha256"] for asset in after["assets"]}
                assert all(after_hashes[asset_id] == original_hashes[asset_id]
                           for asset_id in asset_ids)
                assert confirmed["derived_asset_id"] in after_hashes
                assert len(after_hashes) == 3

    anyio.run(flow)


def test_smart_gpu_mcp_handler_returns_open_surface_stage_timings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("torch")
    import trimesh
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine
    import torch
    monkeypatch.setattr(
        ms, "_new_smart_gpu_engine",
        lambda: SmartGPUEngine(device=torch.device("cpu")),
    )

    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(range(len(mesh.faces) - 1))
    source = tmp_path / "open-scan.stl"
    mesh.export(source)
    output = tmp_path / "candidate"

    result = ms.smart_gpu_reconstruct_scan(
        str(source), str(output), scale_mm=1.0, enable_design_intent=False
    )

    assert result["status"] == "OPEN_SURFACE_DRAFT"
    assert result["stage_timings_seconds"]["total"] > 0
    assert result["stage_timings_seconds"]["cad_surface_candidate"] > 0


def test_mcp_geometry_operation_uses_shared_gpu_admission(monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery.gpu_scheduler import GPUScheduler

    monkeypatch.setenv("SCAN2CAD_FORCE_CPU", "1")
    observed = []

    def operation(value: str) -> str:
        observed.append(GPUScheduler.task_backend())
        return value

    assert ms._with_gpu_admission(operation, "done") == "done"
    assert observed == ["cpu"]


def test_smart_gpu_stage_timings_are_available_over_mcp_stdio(tmp_path: Path) -> None:
    pytest.importorskip("torch")
    import anyio
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    mesh = trimesh.creation.icosphere(subdivisions=1, radius=5.0)
    mesh.update_faces(range(len(mesh.faces) - 1))
    data_dir = tmp_path / "store"
    data_dir.mkdir()
    source = data_dir / "open-scan.stl"
    mesh.export(source)

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_dir)
        ])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                response = await session.call_tool("smart_gpu_reconstruct_scan", {
                    "input_path": str(source),
                    "output_dir": str(data_dir / "candidate"),
                    "scale_mm": 1.0,
                    "enable_design_intent": False,
                })
                assert not response.isError
                result = json.loads(_mcp_text(response))
                assert result["status"] == "OPEN_SURFACE_DRAFT"
                assert result["stage_timings_seconds"]["total"] > 0
                assert result["mesh_preprocessing"]["vertex_deduplication_backend"] in {"cpu", "cuda"}

    anyio.run(run)


def test_scan_share_scale_requires_confirmation_and_records_source_provenance(tmp_path: Path) -> None:
    ms._data_dir = tmp_path / "shared-scale-store"
    ms._store_instance = Store(ms._data_dir)
    imported = ms.scan_import(input_path=str(PLY), project_name="Shared scale")
    assert imported["status"] == "IMPORTED"
    project_id = imported["project_id"]
    source_asset_id = imported["asset_id"]

    direct = ms.scan_set_scale(
        project_id=project_id,
        asset_id=source_asset_id,
        expected_revision=1,
        scale_mm_per_source_unit=1.0,
        reference_id="measured fixture reference",
    )
    assert direct["status"] == "CALIBRATED"
    target = ms.project_add_scan(project_id=project_id, input_path=str(PLY), expected_revision=2)
    assert target["status"] == "IMPORTED"
    target_asset_id = target["asset_id"]

    unconfirmed = ms.scan_share_scale(
        project_id=project_id,
        source_asset_id=source_asset_id,
        target_asset_ids=[target_asset_id],
        expected_revision=3,
        confirmed=False,
    )
    assert unconfirmed["status"] == "SHARED_SCALE_CONFIRMATION_REQUIRED"
    with ms.get_store().connect() as connection:
        assert connection.execute(
            "SELECT 1 FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, target_asset_id),
        ).fetchone() is None

    shared = ms.scan_share_scale(
        project_id=project_id,
        source_asset_id=source_asset_id,
        target_asset_ids=[target_asset_id],
        expected_revision=3,
        confirmed=True,
    )
    assert shared == {
        "status": "USER_CONFIRMED",
        "revision": 4,
        "scale_mm_per_source_unit": 1.0,
        "reference_id": "measured fixture reference",
        "method": "USER_CONFIRMED_SAME_SCALE_AS",
        "source_asset_id": source_asset_id,
        "target_asset_ids": [target_asset_id],
    }
    with ms.get_store().connect() as connection:
        row = connection.execute(
            "SELECT scale,reference_id,evidence_json FROM calibrations WHERE project_id=? AND asset_id=?",
            (project_id, target_asset_id),
        ).fetchone()
    evidence = json.loads(row["evidence_json"])
    assert row["scale"] == 1.0
    assert row["reference_id"] == "measured fixture reference"
    assert evidence["method"] == "USER_CONFIRMED_SAME_SCALE_AS"
    assert evidence["same_scale_as_asset_id"] == source_asset_id


def test_scan_share_scale_is_available_over_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    data_dir = tmp_path / "mcp-shared-scale"
    data_dir.mkdir()
    source_path = data_dir / "source.ply"
    source_path.write_bytes(PLY.read_bytes())

    async def run() -> None:
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "scan2cad_recovery.mcp_server", "--data-dir", str(data_dir)
        ])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                imported = await session.call_tool("scan_import", {
                    "input_path": str(source_path),
                    "project_name": "Shared scale MCP",
                })
                assert not imported.isError
                project = json.loads(_mcp_text(imported))
                assert "project_id" in project, project

                direct = await session.call_tool("scan_set_scale", {
                    "project_id": project["project_id"],
                    "asset_id": project["asset_id"],
                    "expected_revision": 1,
                    "scale_mm_per_source_unit": 1.0,
                    "reference_id": "measured fixture reference",
                })
                assert json.loads(_mcp_text(direct))["status"] == "CALIBRATED"

                target = await session.call_tool("project_add_scan", {
                    "project_id": project["project_id"],
                    "input_path": str(source_path),
                    "expected_revision": 2,
                })
                target_result = json.loads(_mcp_text(target))
                assert target_result["status"] == "IMPORTED"

                shared = await session.call_tool("scan_share_scale", {
                    "project_id": project["project_id"],
                    "source_asset_id": project["asset_id"],
                    "target_asset_ids": [target_result["asset_id"]],
                    "expected_revision": 3,
                    "confirmed": True,
                })
                assert not shared.isError
                result = json.loads(_mcp_text(shared))
                assert result["status"] == "USER_CONFIRMED"
                assert result["method"] == "USER_CONFIRMED_SAME_SCALE_AS"
                assert result["scale_mm_per_source_unit"] == 1.0

    anyio.run(run)
