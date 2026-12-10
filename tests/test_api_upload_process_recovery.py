from __future__ import annotations

import hashlib
import json
import os
import queue
import socket
import subprocess
import sys
from threading import Thread
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from scripts.benchmark_large_scan_http import build_payload

pytestmark = pytest.mark.integration

TOKEN = "U" * 48
CHUNK_SIZE = 256 * 1024
STARTUP_TIMEOUT = 120  # The desktop allows this long for the sidecar's port handshake.
STAGING_TIMEOUT = 15


def _start_server(workspace: Path, phase: str) -> tuple[subprocess.Popen[str], int]:
    root = Path(__file__).resolve().parents[1]
    process = subprocess.Popen(
        [sys.executable, "-m", "scan2cad_recovery.server", "--data-dir", str(workspace), "--port", "0"],
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root), "SCAN2CAD_SESSION_TOKEN": TOKEN},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    ready: queue.Queue[str] = queue.Queue()
    stdout = process.stdout
    if stdout is None:
        raise AssertionError("API child stdout pipe was not created")
    Thread(target=lambda: ready.put(stdout.readline()), daemon=True).start()
    line = ""
    try:
        line = ready.get(timeout=STARTUP_TIMEOUT)
        handshake = json.loads(line)
        assert handshake["status"] == "LISTEN_SOCKET_BOUND"
        return process, handshake["port"]
    except Exception as exc:
        stderr = _stop_server(process)
        raise AssertionError(
            f"{phase} API child {process.pid} failed to bind within {STARTUP_TIMEOUT}s "
            f"(exit {process.returncode}, stdout={line!r}, stderr={stderr!r})"
        ) from exc


def _stop_server(process: subprocess.Popen[str]) -> str:
    if process.poll() is None:
        process.kill()
    stderr = process.communicate(timeout=5)[1]
    return stderr or ""


def _api(
    port: int,
    path: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    content_type: str = "application/json",
) -> tuple[int, bytes]:
    request = Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": content_type},
    )
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except HTTPError as exc:
        raise AssertionError(f"{method} {path}: HTTP {exc.code}: {exc.read()!r}") from exc


def _staged_inputs(workspace: Path) -> list[Path]:
    old = list(workspace.glob("scan2cad-import-*/input.ply"))
    private = list(workspace.glob(".scan2cad-upload-staging/project-*/*.ply"))
    return old + private


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process-loss regression")
def test_upload_process_loss_reclaims_staging_without_publishing(tmp_path: Path) -> None:
    scratch = tmp_path
    workspace = scratch / "workspace"
    workspace.mkdir()
    point_count = 500_000
    source = build_payload(point_count)
    source_digest = hashlib.sha256(source).hexdigest()
    first, port = _start_server(workspace, "initial")
    request: socket.socket | None = None
    staged: list[Path] = []
    try:
        _, project_data = _api(
            port,
            "/api/v1/projects",
            method="POST",
            body=b'{"name":"Crash recovery"}',
        )
        project_id = json.loads(project_data)["id"]
        partial = source[:CHUNK_SIZE]
        request = socket.create_connection(("127.0.0.1", port), timeout=10)
        request.settimeout(10)
        request.sendall(
            (
                f"POST /api/v1/projects/{project_id}/upload?expected_revision=0&filename=scan.ply HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\nAuthorization: Bearer {TOKEN}\r\n"
                "Content-Type: application/octet-stream\r\n"
                f"Content-Length: {len(source)}\r\nConnection: close\r\n\r\n"
            ).encode("ascii")
            + partial
        )
        deadline = time.monotonic() + STAGING_TIMEOUT
        while time.monotonic() < deadline and first.poll() is None:
            staged = [path for path in _staged_inputs(workspace) if path.stat().st_size > 0]
            if staged:
                break
            time.sleep(0.02)
        assert staged, "server never durably staged partial request body"
        assert len(staged) == 1
        staged_body = staged[0].read_bytes()
        assert 0 < len(staged_body) <= len(partial)
        assert staged_body == partial[: len(staged_body)]
        health_status, health_body = _api(port, "/health")
        assert health_status == 200 and json.loads(health_body) == {"status": "ok"}
        assert first.poll() is None, "API process exited before the forced interruption"
    finally:
        _stop_server(first)
        if request is not None:
            request.close()

    assert first.returncode != 0
    assert staged[0].is_file() and staged[0].stat().st_size > 0
    restarted, port = _start_server(workspace, "restarted")
    try:
        _, project_data = _api(port, f"/api/v1/projects/{project_id}")
        project = json.loads(project_data)
        _, assets_data = _api(port, f"/api/v1/projects/{project_id}/assets")
        assert project["revision"] == 0
        assert json.loads(assets_data) == []
        assert not list((workspace / "project_files" / project_id / "raw").glob("*"))
        assert _staged_inputs(workspace) == []

        status, upload_data = _api(
            port,
            f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=scan.ply",
            method="POST",
            body=source,
            content_type="application/octet-stream",
        )
        result = json.loads(upload_data)
        assert status == 201
        assert result["revision"] == 1
        assert result["point_count"] == point_count
        assert result["sha256"] == source_digest
        _, assets_data = _api(port, f"/api/v1/projects/{project_id}/assets")
        assets = json.loads(assets_data)
        assert len(assets) == 1
        assert assets[0]["sha256"] == source_digest

        preview_status, preview_data = _api(
            port, f"/api/v1/projects/{project_id}/assets/{result['asset_id']}/preview?max_points=3500"
        )
        preview = json.loads(preview_data)
        assert preview_status == 200 and preview["status"] == "PREVIEW_ONLY"
        assert preview["source_sha256"] == source_digest
        assert 0 < len(preview["display_points"]) == preview["display_point_count"] <= 3500
    finally:
        _stop_server(restarted)
