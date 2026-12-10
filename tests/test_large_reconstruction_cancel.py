from __future__ import annotations

import ctypes
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
from threading import Thread
import time
from typing import TYPE_CHECKING, Any, Callable, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
import pytest

if TYPE_CHECKING:
    from scan2cad_recovery.job_objects import JobObjectGuard

pytestmark = [pytest.mark.integration, pytest.mark.slow]

SERVER_START_TIMEOUT = 120
WORKER_START_TIMEOUT = 180
SOLID_RESUME_TIMEOUT = 300
CANCEL_TIMEOUT = 15
TOKEN = "large-reconstruction-cancel-" + "x" * 32
TORUS_MAJOR_SEGMENTS = 1_000
TORUS_MINOR_SEGMENTS = 500
SMART_TEST_JOB_MEMORY_LIMITS_MB = (4096, 5120, 6144)
SMART_TEST_MINIMUM_FREE_RAM_MB = {4096: 7168, 5120: 7680, 6144: 9216}


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _available_host_memory_bytes() -> int | None:
    if sys.platform != "win32":
        return None
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    query = kernel32.GlobalMemoryStatusEx
    query.argtypes = [ctypes.POINTER(_MemoryStatusEx)]
    query.restype = ctypes.c_int
    if not query(ctypes.byref(status)):
        return None
    return int(status.ullAvailPhys)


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
) -> tuple[int, Any]:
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


def _start_server(
    workspace: Path,
) -> tuple[subprocess.Popen[str], int, JobObjectGuard, int]:
    from scan2cad_recovery.job_objects import JobObjectGuard

    memory_budget_mb = int(os.environ.get("SCAN2CAD_SMART_TEST_JOB_MAX_MB", "6144"))
    if memory_budget_mb not in (4096, 5120, 6144):
        raise ValueError("SCAN2CAD_SMART_TEST_JOB_MAX_MB must be 4096, 5120, or 6144")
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
        guard = JobObjectGuard(memory_budget_mb=memory_budget_mb)
        if not guard.assign_process(process):
            raise RuntimeError("Could not assign test server to its owned job object")
    except Exception:
        try:
            _stop_server(process)
        finally:
            if guard is not None:
                guard.close()
        raise
    ready: queue.Queue[str] = queue.Queue()
    stdout = process.stdout
    if stdout is None:
        raise AssertionError("API child stdout pipe was not created")
    Thread(target=lambda: ready.put(stdout.readline()), daemon=True).start()
    try:
        line = ready.get(timeout=SERVER_START_TIMEOUT)
        handshake: dict[str, Any] = json.loads(line)
        assert handshake["status"] == "LISTEN_SOCKET_BOUND", line
        port = handshake.get("port")
        pid = handshake.get("pid")
        assert isinstance(port, int) and isinstance(pid, int), line
        return process, port, guard, pid
    except Exception:
        try:
            _stop_server(process)
        finally:
            guard.close()
        raise


def _stop_server(process: subprocess.Popen[str]) -> str:
    if process.poll() is None:
        process.kill()
    _, stderr = process.communicate(timeout=5)
    return (stderr or "")[-6000:]


def _require_reconstruction_capabilities(port: int) -> None:
    deadline = time.monotonic() + 15
    while True:
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                pytest.fail("Server did not become ready for version check")
            _, version = _api(port, "/api/v1/version", timeout=min(2, remaining))
            break
        except (URLError, TimeoutError) as exc:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                pytest.fail(f"Server did not become ready for version check: {exc}")
            time.sleep(min(0.25, remaining))

    capabilities = version.get("capabilities") if isinstance(version, dict) else None
    assert isinstance(capabilities, dict), "version response has no capabilities object"
    values = {
        capability: capabilities.get(capability)
        for capability in ("smart_reconstruction", "cad_reconstruction")
    }
    for capability, value in values.items():
        assert type(value) is bool, f"version capability {capability!r} is missing or malformed"
    unavailable = [capability for capability, value in values.items() if not value]
    if unavailable:
        pytest.skip(f"Server capability unavailable: {', '.join(unavailable)}")


def _solid_worker_pids(server_pid: int) -> list[dict[str, int]]:
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$parent={server_pid}; "
        "$all=@(Get-CimInstance Win32_Process | "
        "Select-Object ProcessId,ParentProcessId,CreationDate,CommandLine); "
        "$frontier=@($parent); $tree=@(); "
        "for($depth=0; $depth -lt 8; $depth++) { "
        "$children=@($all | Where-Object { $frontier -contains [int]$_.ParentProcessId }); "
        "if($children.Count -eq 0) { break }; "
        "$tree+=@($children); "
        "$frontier=@($children | ForEach-Object { [int]$_.ProcessId }) "
        "}; $workerCandidates=@($tree | Where-Object { $_.CommandLine -match 'smart_solid_worker\\.py.*--build-solid' }); "
        "$workers=@($workerCandidates | Where-Object { $workerPid=[int]$_.ProcessId; "
        "-not ($workerCandidates | Where-Object { [int]$_.ParentProcessId -eq $workerPid }) } | "
        "ForEach-Object { @{pid=[int]$_.ProcessId; "
        "creation_filetime=[long]$_.CreationDate.ToUniversalTime().ToFileTimeUtc()} }); "
        "$workers | ConvertTo-Json -Compress"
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
    workers = cast(dict[str, int] | list[dict[str, int]], json.loads(result.stdout))
    return [workers] if isinstance(workers, dict) else workers


def _open_process_handle(
    pid: int, expected_creation_filetime: int | None = None
) -> tuple[Any, Any | None]:
    from ctypes import wintypes

    class FileTime(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000 | 0x0001 | 0x1000, False, pid)
    if not handle:
        return kernel, handle
    kernel.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
        ctypes.POINTER(FileTime),
    ]
    kernel.GetProcessTimes.restype = wintypes.BOOL
    created = FileTime()
    exited, kernel_time, user_time = FileTime(), FileTime(), FileTime()
    if not kernel.GetProcessTimes(
        handle,
        ctypes.byref(created),
        ctypes.byref(exited),
        ctypes.byref(kernel_time),
        ctypes.byref(user_time),
    ):
        kernel.CloseHandle(handle)
        return kernel, None
    actual_creation_filetime = (created.high << 32) | created.low
    # Win32_Process CreationDate is microsecond-precision; FILETIME is 100 ns.
    if (
        expected_creation_filetime is not None
        and abs(actual_creation_filetime - expected_creation_filetime) > 10
    ):
        kernel.CloseHandle(handle)
        return kernel, None
    return kernel, handle


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process inspection is required")
def test_process_handle_accepts_wmi_creation_time_precision() -> None:
    pid = os.getpid()
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"(Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}').CreationDate.ToUniversalTime().ToFileTimeUtc()",
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=10,
    )
    wmi_creation_filetime = int(result.stdout.strip())
    kernel, handle = _open_process_handle(pid, wmi_creation_filetime)
    try:
        assert handle, (
            "Win32_Process CreationDate precision must not make a live PID look reused"
        )
    finally:
        if handle:
            kernel.CloseHandle(handle)
    kernel, handle = _open_process_handle(pid, wmi_creation_filetime + 10_000)
    try:
        assert handle is None, "a different process creation time must still be rejected"
    finally:
        if handle:
            kernel.CloseHandle(handle)


def _wait_worker_exit(kernel: Any, handle: Any, timeout: float) -> bool:
    from ctypes import wintypes

    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    return bool(kernel.WaitForSingleObject(handle, int(timeout * 1000)) == 0)


def _stop_owned_worker(kernel: Any, handle: Any) -> None:
    from ctypes import wintypes

    if _wait_worker_exit(kernel, handle, 0):
        return
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.TerminateProcess.restype = wintypes.BOOL
    kernel.TerminateProcess(handle, 1)
    if not _wait_worker_exit(kernel, handle, 5):
        raise RuntimeError("Owned SMART worker did not exit after termination")


def _close_owned_worker(kernel: Any, handle: Any) -> None:
    try:
        _stop_owned_worker(kernel, handle)
    finally:
        kernel.CloseHandle(handle)


def _invoke_lifecycle_cli(
    port: int,
    workflow_id: str,
    action: str,
    expected: dict[str, object],
) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scan2cad_recovery.workflow_cli",
            action,
            workflow_id,
            "--endpoint",
            f"http://127.0.0.1:{port}",
        ],
        cwd=root,
        env={
            **os.environ,
            "PYTHONPATH": str(root),
            "SCAN2CAD_SESSION_TOKEN": TOKEN,
        },
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    )
    response = json.loads(result.stdout)
    assert response == {"http_status": 200, "body": expected}, response
    return response["body"]


def _invoke_lifecycle_mcp_stdio(
    tmp_path: Path,
    port: int,
    project_id: str,
    workflow_id: str,
    action: str,
    expected: dict[str, object],
) -> dict[str, Any]:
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
    child: dict[str, Any] = {"kernel": None, "handle": None, "pid": None}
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

    async def invoke() -> dict[str, Any]:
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
                        f"workflow_{action}",
                        {"project_id": project_id, "workflow_id": workflow_id},
                    ),
                    timeout=15,
                )
                assert not response.isError and response.content, response
                response_text = getattr(response.content[0], "text", None)
                assert isinstance(response_text, str), response.content[0]
                result: dict[str, Any] = json.loads(response_text)
                assert result == {**expected, "project_id": project_id}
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


def _cancel_via_mcp_stdio(
    tmp_path: Path, port: int, project_id: str, workflow_id: str
) -> dict[str, Any]:
    return _invoke_lifecycle_mcp_stdio(
        tmp_path,
        port,
        project_id,
        workflow_id,
        "cancel",
        {
            "id": workflow_id,
            "status": "CANCEL_REQUESTED",
            "message": "Výpočet se bezpečně zastavuje.",
        },
    )


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows process ownership inspection is required",
)
@pytest.mark.parametrize("resume_surface", ("rest", "lifecycle_cli", "mcp_stdio"))
def test_server_restart_interrupts_real_smart_worker_and_preserves_checkpoint_for_synthetic_500k_torus(
    tmp_path: Path,
    record_property: Callable[[str, object], None],
    resume_surface: str,
) -> None:
    try:
        memory_budget_mb = int(os.environ.get("SCAN2CAD_SMART_TEST_JOB_MAX_MB", "6144"))
    except ValueError as exc:
        raise ValueError("SCAN2CAD_SMART_TEST_JOB_MAX_MB must be an integer") from exc
    if memory_budget_mb not in SMART_TEST_JOB_MEMORY_LIMITS_MB:
        raise ValueError("SCAN2CAD_SMART_TEST_JOB_MAX_MB must be 4096, 5120, or 6144")
    available_memory_bytes = _available_host_memory_bytes()
    if available_memory_bytes is None:
        pytest.skip("Windows available RAM could not be queried safely")
    required_memory_bytes = SMART_TEST_MINIMUM_FREE_RAM_MB[memory_budget_mb] * 1024 * 1024
    record_property("host_available_memory_bytes", available_memory_bytes)
    record_property("minimum_host_memory_bytes", required_memory_bytes)
    if available_memory_bytes < required_memory_bytes:
        pytest.skip(
            "Insufficient free host RAM for the configured SMART worker limit: "
            f"{available_memory_bytes} available; {required_memory_bytes} required"
        )

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = tmp_path / "synthetic_closed_torus_500k.ply"
    worker: tuple[int, Any, Any] | None = None
    workflow_id = project_id = None
    cleanup = ExitStack()
    worker_cleanup = ExitStack()
    cleanup.callback(worker_cleanup.close)

    def close_guard(guard: Any, name: str) -> None:
        try:
            stats = guard.query_stats()
            peak_commit = stats.get("peak_job_memory_bytes")
            if peak_commit is not None:
                record_property(f"{name}_peak_job_commit_bytes", peak_commit)
                record_property(
                    f"{name}_job_commit_limit_bytes",
                    stats["current_job_memory_limit_bytes"],
                )
        finally:
            guard.close()

    try:
        first_process, first_port, first_guard, server_pid = _start_server(workspace)
        cleanup.callback(close_guard, first_guard, "first_server")
        cleanup.callback(_stop_server, first_process)
        _require_reconstruction_capabilities(first_port)
        _write_closed_torus(source)
        _, project = _api(
            first_port,
            "/api/v1/projects",
            method="POST",
            body=json.dumps({"name": "500k SMART restart regression"}).encode(),
        )
        project_id = project["id"]
        _, uploaded = _api(
            first_port,
            f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename={source.name}",
            method="POST",
            body=source.read_bytes(),
            content_type="application/octet-stream",
            timeout=90,
        )
        assert uploaded["point_count"] == TORUS_MAJOR_SEGMENTS * TORUS_MINOR_SEGMENTS
        _, calibrated = _api(
            first_port,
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
            first_port,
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

        deadline = time.monotonic() + WORKER_START_TIMEOUT
        saw_solid_stage = False
        while time.monotonic() < deadline:
            _, events = _api(first_port, job["events_url"], timeout=5)
            saw_solid_stage |= any(
                event["type"] == "RECONSTRUCTION_PROGRESS"
                and event["payload"].get("stage") == "solid_exported"
                and event["payload"].get("type") == "STAGE_STARTED"
                for event in events
            )
            if saw_solid_stage:
                for worker_info in _solid_worker_pids(server_pid):
                    kernel, handle = _open_process_handle(
                        int(worker_info["pid"]), int(worker_info["creation_filetime"])
                    )
                    if handle:
                        worker = (int(worker_info["pid"]), kernel, handle)
                        worker_cleanup.callback(_close_owned_worker, kernel, handle)
                        break
                if worker:
                    break
            _, state = _api(
                first_port,
                f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}",
                timeout=5,
            )
            assert state["status"] not in ("COMPLETED", "FAILED_TERMINAL", "CANCELLED"), state
            time.sleep(0.5)
        assert saw_solid_stage, "SMART engine never reported the solid-export stage"
        assert worker is not None, "solid-export stage had no live isolated SMART child worker"

        database_uri = (workspace / "project.sqlite").as_uri() + "?mode=ro"
        with sqlite3.connect(database_uri, uri=True) as db:
            before_payload = json.loads(
                db.execute(
                    "SELECT payload FROM workflows WHERE id=? AND project_id=?",
                    (workflow_id, project_id),
                ).fetchone()[0]
            )
        saved_stage = before_payload["last_saved_stage"]
        checkpoint = (
            workspace
            / "reconstruction-jobs"
            / project_id
            / workflow_id
            / "checkpoints"
            / f"{saved_stage}.s2ccp"
        )
        assert saved_stage == "mesh_prepared"
        assert checkpoint.is_file() and checkpoint.stat().st_size > 0
        output_dir = checkpoint.parent.parent / "out"
        abandoned_meshes = list(output_dir.glob(".smart-solid-*/mesh.npz"))
        assert len(abandoned_meshes) == 1
        initial_path_length = len(str(abandoned_meshes[0].with_name("model.stl")))
        record_property("initial_staging_stl_path_chars", initial_path_length)
        assert initial_path_length > 260, (
            "Use a deeply nested --basetemp so Windows staging paths exceed MAX_PATH"
        )
        with checkpoint.open("rb") as stream:
            checkpoint_digest = hashlib.file_digest(stream, "sha256").digest()

        assert not _wait_worker_exit(worker[1], worker[2], 0), (
            "SMART child completed before the server-loss interruption"
        )
        _stop_server(first_process)
        assert first_process.poll() is not None, "first server remained alive after kill"
        assert _wait_worker_exit(worker[1], worker[2], CANCEL_TIMEOUT), (
            f"owned SMART child {worker[0]} survived abrupt server loss"
        )
        close_guard(first_guard, "first_server")

        restart_process, restart_port, restart_guard, _ = _start_server(workspace)
        cleanup.callback(close_guard, restart_guard, "restart_server")
        cleanup.callback(_stop_server, restart_process)
        _, state = _api(
            restart_port,
            f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}",
        )
        assert state["status"] == "INTERRUPTED", state
        assert state["resume_available"] is True
        assert state["result"] is None
        assert state["last_saved_stage"] == saved_stage
        assert state["progress"] == before_payload["progress"]
        assert checkpoint.is_file()
        with checkpoint.open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").digest() == checkpoint_digest
        with sqlite3.connect(database_uri, uri=True) as db:
            after_payload = json.loads(
                db.execute(
                    "SELECT payload FROM workflows WHERE id=? AND project_id=?",
                    (workflow_id, project_id),
                ).fetchone()[0]
            )
        assert after_payload["request"] == before_payload["request"]
        assert after_payload["candidate_id"] == before_payload["candidate_id"]
        assert after_payload["last_saved_stage"] == saved_stage
        assert after_payload["progress"] == before_payload["progress"]

        _, events = _api(restart_port, job["events_url"])
        workflow_events = [
            event for event in events
            if event["payload"].get("workflow_id") == workflow_id
        ]
        interrupted = [
            event for event in workflow_events
            if event["type"] == "RECONSTRUCTION_INTERRUPTED"
        ]
        assert len(interrupted) == 1
        assert interrupted[0]["payload"] == {
            "workflow_id": workflow_id,
            "reason": "SERVER_RESTARTED",
            "last_saved_stage": saved_stage,
        }
        assert "RECONSTRUCTION_COMPLETED" not in [
            event["type"] for event in workflow_events
        ]

        interrupted_sequence = interrupted[0]["sequence"]
        resume_response = {
            "id": workflow_id,
            "status": "RUNNING",
            "resumed_from_saved_stage": True,
        }
        if resume_surface == "rest":
            _, resumed = _api(
                restart_port,
                f"/api/v1/workflows/{workflow_id}/resume",
                method="POST",
            )
            assert resumed == resume_response
        elif resume_surface == "lifecycle_cli":
            resumed = _invoke_lifecycle_cli(
                restart_port, workflow_id, "resume", resume_response
            )
        elif resume_surface == "mcp_stdio":
            resumed = _invoke_lifecycle_mcp_stdio(
                tmp_path,
                restart_port,
                project_id,
                workflow_id,
                "resume",
                resume_response,
            )
        else:
            raise AssertionError(f"Unsupported resume surface: {resume_surface}")
        assert resumed["status"] == "RUNNING", resumed
        assert resumed["resumed_from_saved_stage"] is True

        deadline = time.monotonic() + SOLID_RESUME_TIMEOUT
        expected_progress = [
            (saved_stage, "STAGE_RESUMED"),
            ("solid_exported", "STAGE_STARTED"),
            ("solid_exported", "STAGE_COMPLETED"),
        ]
        resumed_mesh = None
        while time.monotonic() < deadline:
            _, resumed_events = _api(
                restart_port,
                f"{job['events_url']}?after_seq={interrupted_sequence}",
                timeout=5,
            )
            progress = [
                (event["payload"].get("stage"), event["payload"].get("type"))
                for event in resumed_events
                if event["type"] == "RECONSTRUCTION_PROGRESS"
            ]
            if resumed_mesh is None and expected_progress[1] in progress:
                resumed_mesh = next(
                    (
                        mesh
                        for mesh in output_dir.glob(".smart-solid-*/mesh.npz")
                        if mesh != abandoned_meshes[0]
                    ),
                    None,
                )
            if expected_progress[-1] in progress:
                break
            _, status = _api(
                restart_port,
                f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs/{workflow_id}",
                timeout=5,
            )
            if status["status"] not in ("RUNNING", "COMPLETED"):
                stderr = _stop_server(restart_process)
                pytest.fail(
                    f"{resume_surface} restart ended at {status['current_step']}: "
                    f"{status['status']} {status['error']}\nServer stderr tail:\n{stderr}"
                )
            time.sleep(0.5)
        else:
            pytest.fail("SMART engine did not complete solid export after resume")

        assert progress[: len(expected_progress)] == expected_progress
        assert all(event["sequence"] > interrupted_sequence for event in resumed_events)
        assert resumed_mesh is not None, (
            "Resumed SMART worker did not create a new staging mesh; "
            "the resumed long-path check was not exercised"
        )
        resumed_path_length = len(str(resumed_mesh.with_name("model.stl")))
        record_property("resumed_staging_stl_path_chars", resumed_path_length)
        assert resumed_path_length > 260, "Resumed staging path must exceed Windows MAX_PATH"
        assert checkpoint.with_name("solid_exported.s2ccp").stat().st_size > 0
        assert not abandoned_meshes[0].parent.exists()
    finally:
        cleanup.close()


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows process ownership inspection is required",
)
def test_cancel_stops_real_smart_worker_for_synthetic_500k_torus(
    tmp_path: Path,
) -> None:
    _exercise_real_smart_worker_cancellation(
        tmp_path,
        major_segments=1_000,
        minor_segments=500,
        scale_label="500k",
    )


def _exercise_real_smart_worker_cancellation(
    tmp_path: Path,
    *,
    major_segments: int,
    minor_segments: int,
    scale_label: str,
) -> None:
    vertex_count = major_segments * minor_segments
    from scan2cad_recovery import api
    from scan2cad_recovery import smart_cad_engine

    if not api.SMART_RECONSTRUCTION_AVAILABLE or not smart_cad_engine.HAS_OCP:
        pytest.skip("SMART reconstruction and OpenCASCADE worker capability are unavailable")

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
        process, port, server_guard, server_pid = _start_server(workspace)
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
        worker_pids: list[dict[str, int]] = []
        while time.monotonic() < deadline:
            _, events = _api(port, job["events_url"], timeout=5)
            saw_solid_stage |= any(
                event["type"] == "RECONSTRUCTION_PROGRESS"
                and event["payload"].get("stage") == "solid_exported"
                and event["payload"].get("type") == "STAGE_STARTED"
                for event in events
            )
            if saw_solid_stage:
                worker_pids = _solid_worker_pids(server_pid)
                for worker_info in worker_pids:
                    pid = int(worker_info["pid"])
                    kernel, handle = _open_process_handle(
                        pid, int(worker_info["creation_filetime"])
                    )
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
