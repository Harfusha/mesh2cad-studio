from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
from threading import Thread
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import pytest

pytestmark = [pytest.mark.integration, pytest.mark.slow]

SERVER_START_TIMEOUT = 120
WORKER_START_TIMEOUT = 180
CANCEL_TIMEOUT = 15
TOKEN = "large-reconstruction-cancel-" + "x" * 32
TORUS_MAJOR_SEGMENTS = 1_000
TORUS_MINOR_SEGMENTS = 500


def _write_closed_torus(
    path: Path,
    *,
    major_segments: int = TORUS_MAJOR_SEGMENTS,
    minor_segments: int = TORUS_MINOR_SEGMENTS,
) -> None:
    vertex_count = major_segments * minor_segments
    triangle_count = vertex_count * 2
    major = np.arange(major_segments, dtype=np.float64) * (
        2 * np.pi / major_segments
    )
    minor = np.arange(minor_segments, dtype=np.float64) * (
        2 * np.pi / minor_segments
    )
    ring = 8.0 + 2.0 * np.cos(minor)
    vertices = np.empty((vertex_count, 3), dtype="<f4")
    vertices[:, 0] = (np.cos(major)[:, None] * ring).reshape(-1)
    vertices[:, 1] = (np.sin(major)[:, None] * ring).reshape(-1)
    vertices[:, 2] = (
        2.0
        * np.broadcast_to(
            np.sin(minor), (major_segments, minor_segments)
        )
    ).reshape(-1)

    grid = np.arange(vertex_count, dtype="<i4").reshape(
        major_segments, minor_segments
    )
    next_major = np.roll(grid, -1, axis=0).reshape(-1)
    next_minor = np.roll(grid, -1, axis=1).reshape(-1)
    next_both = np.roll(np.roll(grid, -1, axis=0), -1, axis=1).reshape(-1)
    faces = np.empty(
        triangle_count,
        dtype=np.dtype(
            [("count", "u1"), ("vertex_indices", "<i4", (3,))]
        ),
    )
    faces["count"] = 3
    indices = faces["vertex_indices"]
    indices[0::2, 0] = grid.reshape(-1)
    indices[0::2, 1] = next_major
    indices[0::2, 2] = next_minor
    indices[1::2, 0] = next_major
    indices[1::2, 1] = next_both
    indices[1::2, 2] = next_minor

    header = (
        "ply\nformat binary_little_endian 1.0\n"
        f"element vertex {vertex_count}\n"
        "property float x\nproperty float y\nproperty float z\n"
        f"element face {triangle_count}\n"
        "property list uchar int vertex_indices\nend_header\n"
    ).encode("ascii")
    with path.open("wb") as stream:
        stream.write(header)
        stream.write(vertices.tobytes())
        stream.write(faces.tobytes())


def _api(
    port: int,
    path: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    content_type: str = "application/json",
    timeout: float = 10.0,
):
    request = Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": content_type,
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else None
    except HTTPError as exc:
        raise AssertionError(
            f"{method} {path}: HTTP {exc.code}: {exc.read()!r}"
        ) from exc


def _start_server(workspace: Path):
    from scan2cad_recovery.job_objects import JobObjectGuard

    root = Path(__file__).resolve().parents[1]
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "scan2cad_recovery.server",
            "--data-dir",
            str(workspace),
            "--port",
            "0",
        ],
        cwd=root,
        env={
            **os.environ,
            "PYTHONPATH": str(root),
            "SCAN2CAD_SESSION_TOKEN": TOKEN,
            "SCAN2CAD_FORCE_CPU": "1",
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    guard = None
    try:
        guard = JobObjectGuard(memory_budget_mb=6144)
        if not guard.assign_process(process):
            raise RuntimeError("Could not assign test server to its memory-bounded job")
    except Exception:
        try:
            _stop_server(process)
        finally:
            if guard is not None:
                guard.close()
        raise
    ready: queue.Queue[str] = queue.Queue()
    Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
    try:
        line = ready.get(timeout=SERVER_START_TIMEOUT)
        handshake = json.loads(line)
        assert handshake["status"] == "LISTEN_SOCKET_BOUND", line
        return process, handshake["port"], guard
    except Exception:
        try:
            _stop_server(process)
        finally:
            guard.close()
        raise


def _stop_server(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.kill()
    process.communicate(timeout=5)


def _solid_worker_pids(server_pid: int) -> list[int]:
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$parent={server_pid}; "
        "Get-CimInstance Win32_Process -Filter \"ParentProcessId = $parent\" | "
        "Where-Object { $_.CommandLine -match 'smart_solid_worker\\.py.*--build-solid' } | "
        "Select-Object -ExpandProperty ProcessId | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        check=True,
        text=True,
        timeout=5,
    )
    if not result.stdout.strip():
        return []
    pids = json.loads(result.stdout)
    return [pids] if isinstance(pids, int) else [int(pid) for pid in pids]


def _open_process_handle(pid: int):
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000 | 0x0001 | 0x1000, False, pid)
    return kernel, handle


def _wait_worker_exit(kernel, handle, timeout: float) -> bool:
    from ctypes import wintypes

    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    return kernel.WaitForSingleObject(handle, int(timeout * 1000)) == 0


def _stop_owned_worker(kernel, handle) -> None:
    from ctypes import wintypes

    if _wait_worker_exit(kernel, handle, 0):
        return
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.TerminateProcess.restype = wintypes.BOOL
    kernel.TerminateProcess(handle, 1)
    if not _wait_worker_exit(kernel, handle, 5):
        raise RuntimeError("Owned SMART worker did not exit after termination")


def _cancel_via_mcp_stdio(tmp_path: Path, port: int, project_id: str, workflow_id: str):
    import asyncio
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root = Path(__file__).resolve().parents[1]
    pid_file = tmp_path / "mcp-child.pid"
    instrumentation = tmp_path / "mcp-child-instrumentation"
    instrumentation.mkdir()
    (instrumentation / "sitecustomize.py").write_text(
        "import os\n"
        "from pathlib import Path\n"
        f"Path({json.dumps(str(pid_file))}).write_text(str(os.getpid()), encoding='ascii')\n",
        encoding="utf-8",
    )
    child_env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join((str(instrumentation), str(root))),
        "SCAN2CAD_API_ENDPOINT": f"http://127.0.0.1:{port}",
        "SCAN2CAD_SESSION_TOKEN": TOKEN,
    }
    child = {"kernel": None, "handle": None, "pid": None}
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "scan2cad_recovery.mcp_server",
            "--data-dir",
            str(tmp_path / "mcp-local-store"),
        ],
        cwd=root,
        env=child_env,
    )

    async def invoke():
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(
                read_stream,
                write_stream,
                read_timeout_seconds=timedelta(seconds=15),
            ) as session:
                await asyncio.wait_for(session.initialize(), timeout=15)
                assert pid_file.is_file(), "MCP stdio child did not report its PID"
                child["pid"] = int(pid_file.read_text(encoding="ascii"))
                child["kernel"], child["handle"] = _open_process_handle(child["pid"])
                assert child["handle"], "Could not open owned MCP child process"
                response = await asyncio.wait_for(
                    session.call_tool(
                        "workflow_cancel",
                        {"project_id": project_id, "workflow_id": workflow_id},
                    ),
                    timeout=15,
                )
                assert not response.isError and response.content, response
                result = json.loads(response.content[0].text)
                assert result == {
                    "id": workflow_id,
                    "status": "CANCEL_REQUESTED",
                    "message": "Výpočet se bezpečně zastavuje.",
                    "project_id": project_id,
                }
                return result

    try:
        return asyncio.run(asyncio.wait_for(invoke(), timeout=40))
    finally:
        if child["handle"]:
            try:
                if not _wait_worker_exit(child["kernel"], child["handle"], 5):
                    _stop_owned_worker(child["kernel"], child["handle"])
                assert _wait_worker_exit(child["kernel"], child["handle"], 0), (
                    f"owned MCP stdio process {child['pid']} survived transport shutdown"
                )
            finally:
                child["kernel"].CloseHandle(child["handle"])


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows process ownership inspection is required",
)
def test_cancel_stops_real_smart_worker_for_synthetic_500k_torus(tmp_path):
    _exercise_real_smart_worker_cancellation(
        tmp_path,
        major_segments=1_000,
        minor_segments=500,
        min_available_ram_mb=10 * 1024,
        scale_label="500k",
    )


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows process ownership inspection is required",
)
def test_cancel_stops_real_smart_worker_for_synthetic_100k_torus(tmp_path):
    # Keep 8 GiB for fixed OCP/server overhead despite the 5x smaller input.
    _exercise_real_smart_worker_cancellation(
        tmp_path,
        major_segments=400,
        minor_segments=250,
        min_available_ram_mb=8 * 1024,
        scale_label="100k",
    )


def _exercise_real_smart_worker_cancellation(
    tmp_path: Path,
    *,
    major_segments: int,
    minor_segments: int,
    min_available_ram_mb: int,
    scale_label: str,
) -> None:
    vertex_count = major_segments * minor_segments
    from scan2cad_recovery import api
    from scan2cad_recovery import smart_cad_engine
    from scan2cad_recovery.adaptive.backends.registry import _available_ram_mb

    if not api.SMART_RECONSTRUCTION_AVAILABLE or not smart_cad_engine.HAS_OCP:
        pytest.skip("SMART reconstruction and OpenCASCADE worker capability are unavailable")
    available_ram_mb = _available_ram_mb()
    if available_ram_mb is None or available_ram_mb < min_available_ram_mb:
        pytest.skip(
            f"{scale_label} SMART cancellation test requires at least "
            f"{min_available_ram_mb // 1024} GiB available RAM"
        )

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    database_uri = (workspace / "project.sqlite").as_uri() + "?mode=ro"
    source = tmp_path / f"synthetic_closed_torus_{scale_label}.ply"
    _write_closed_torus(
        source, major_segments=major_segments, minor_segments=minor_segments
    )
    process = None
    server_guard = None
    worker = None
    project_id = workflow_id = candidate_id = None
    port = None
    try:
        process, port, server_guard = _start_server(workspace)
        _, project = _api(
            port,
            "/api/v1/projects",
            method="POST",
            body=json.dumps(
                {"name": f"{scale_label} SMART cancel regression"}
            ).encode(),
        )
        project_id = project["id"]
        _, uploaded = _api(
            port,
            f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename={source.name}",
            method="POST",
            body=source.read_bytes(),
            content_type="application/octet-stream",
            timeout=90,
        )
        assert uploaded["point_count"] == vertex_count
        _, calibrated = _api(
            port,
            f"/api/v1/projects/{project_id}/calibrate",
            method="POST",
            body=json.dumps(
                {
                    "expected_revision": uploaded["revision"],
                    "asset_id": uploaded["asset_id"],
                    "scale_mm_per_source_unit": 1.0,
                    "reference_id": "SYNTHETIC_TEST_ONLY",
                    "user_confirmed": True,
                    "source_coordinate_unit": "unknown",
                }
            ).encode(),
        )
        _, job = _api(
            port,
            f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs",
            method="POST",
            body=json.dumps(
                {
                    "expected_revision": calibrated["revision"],
                    "asset_id": uploaded["asset_id"],
                    "user_confirmed": True,
                    "enable_design_intent": False,
                }
            ).encode(),
        )
        workflow_id = job["id"]
        with sqlite3.connect(database_uri, uri=True) as db:
            payload = json.loads(
                db.execute(
                    "SELECT payload FROM workflows WHERE id=? AND project_id=?",
                    (workflow_id, project_id),
                ).fetchone()[0]
            )
        candidate_id = payload["candidate_id"]

        deadline = time.monotonic() + WORKER_START_TIMEOUT
        saw_solid_stage = False
        worker_pids: list[int] = []
        while time.monotonic() < deadline:
            available_ram_mb = _available_ram_mb()
            assert available_ram_mb is not None and available_ram_mb >= 2 * 1024, (
                "Host memory reserve fell below 2 GiB during reconstruction"
            )
            _, events = _api(port, job["events_url"], timeout=5)
            saw_solid_stage |= any(
                event["type"] == "RECONSTRUCTION_PROGRESS"
                and event["payload"].get("stage") == "solid_exported"
                and event["payload"].get("type") == "STAGE_STARTED"
                for event in events
            )
            if saw_solid_stage:
                worker_pids = _solid_worker_pids(process.pid)
                for pid in worker_pids:
                    kernel, handle = _open_process_handle(pid)
                    if handle:
                        worker = (pid, kernel, handle)
                        break
                if worker:
                    break
            _, state = _api(
                port,
                f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}",
                timeout=5,
            )
            assert state["status"] not in ("COMPLETED", "FAILED_TERMINAL", "CANCELLED"), state
            time.sleep(0.5)
        assert saw_solid_stage, "SMART engine never reported the solid-export stage"
        assert worker is not None, (
            "solid-export stage had no live isolated SMART child worker"
        )

        available_ram_mb = _available_ram_mb()
        assert available_ram_mb is not None and available_ram_mb >= 3 * 1024, (
            "Host memory reserve is insufficient for the MCP process"
        )
        cancellation = _cancel_via_mcp_stdio(
            tmp_path, port, project_id, workflow_id
        )
        assert cancellation["status"] == "CANCEL_REQUESTED"
        assert _wait_worker_exit(worker[1], worker[2], CANCEL_TIMEOUT), (
            f"owned SMART child {worker[0]} survived cancellation"
        )

        deadline = time.monotonic() + CANCEL_TIMEOUT
        while time.monotonic() < deadline:
            _, state = _api(
                port,
                f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}",
            )
            if state["status"] == "CANCELLED":
                break
            assert state["status"] != "COMPLETED", state
            time.sleep(0.1)
        assert state["status"] == "CANCELLED", state
        _, events = _api(port, job["events_url"])
        event_types = [event["type"] for event in events]
        assert event_types.count("RECONSTRUCTION_CANCELLED") == 1
        assert "RECONSTRUCTION_COMPLETED" not in event_types
        assert "RECONSTRUCTION_FAILED" not in event_types
        assert "SMART_GPU_CAD_BUILT" not in event_types
        assert state["result"] is None
        with sqlite3.connect(database_uri, uri=True) as db:
            assert db.execute(
                "SELECT COUNT(*) FROM artifacts WHERE project_id=? AND candidate_id=?",
                (project_id, candidate_id),
            ).fetchone()[0] == 0
        assert not list(
            (workspace / "reconstruction-jobs" / project_id / workflow_id).rglob(
                ".smart-solid-*"
            )
        )
    finally:
        try:
            if process is not None:
                if workflow_id and port is not None and process.poll() is None:
                    try:
                        _, current = _api(
                            port,
                            f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}",
                            timeout=3,
                        )
                        if current["status"] in (
                            "RUNNING",
                            "CANCEL_REQUESTED",
                            "PAUSE_REQUESTED",
                        ):
                            _api(
                                port,
                                f"/api/v1/workflows/{workflow_id}/cancel",
                                method="POST",
                                timeout=3,
                            )
                    except Exception:
                        pass
                _stop_server(process)
        finally:
            try:
                if server_guard is not None:
                    server_guard.close()
            finally:
                if worker is not None:
                    try:
                        _stop_owned_worker(worker[1], worker[2])
                    finally:
                        worker[1].CloseHandle(worker[2])
