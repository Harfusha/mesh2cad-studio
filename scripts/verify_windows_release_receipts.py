"""Verify clean Windows installation and offline workflow receipts for release gate (§S2C-403, §S2C-404, §S2C-405, §S2C-415, §S2C-416)."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import tempfile
import atexit
import signal
import time
import urllib.request
import urllib.error

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALLER_PATH = REPO_ROOT / "src-tauri" / "target" / "release" / "bundle" / "nsis" / "Scan2CAD Studio_1.0.0_x64-setup.exe"


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def install_nsis(installer_path: Path, target_dir: Path) -> dict[str, int]:
    """Install the exact NSIS artifact into a new directory and require its payload."""
    installer_path = installer_path.resolve(strict=True)
    target_dir = target_dir.resolve()
    if target_dir.exists():
        raise FileExistsError(f"Refusing to install into an existing directory: {target_dir}")

    result = subprocess.run(
        [str(installer_path), "/S", f"/D={target_dir}"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if result.returncode != 0:
        raise RuntimeError(f"NSIS installation failed ({result.returncode}): {result.stderr[-2000:]}")

    required = ("Scan2CAD Studio.exe", "scan2cad-server.exe", "uninstall.exe")
    payload = {name: (target_dir / name).stat().st_size for name in required if (target_dir / name).is_file()}
    missing = set(required) - payload.keys()
    if missing:
        raise RuntimeError(f"NSIS installation omitted required files: {', '.join(sorted(missing))}")
    return payload


def cleanup_nsis_installation(install_root: Path, install_dir: Path) -> None:
    """Run the installed NSIS uninstaller, then remove only the owned temp root."""
    try:
        uninstaller = install_dir / "uninstall.exe"
        if uninstaller.is_file():
            result = subprocess.run(
                [str(uninstaller), "/S", f"_?={install_dir.resolve()}"],
                capture_output=True,
                text=True,
                timeout=90,
            )
            if result.returncode != 0:
                raise RuntimeError(f"NSIS uninstall failed ({result.returncode}): {result.stderr[-2000:]}")
    finally:
        shutil.rmtree(install_root)


class NonBlockingLineReader:
    """Non-blocking line reader over a pipe to avoid hanging on slow/incomplete output (§S2C-415)."""
    def __init__(self, stream):
        self._stream = stream
        self._queue: queue.Queue[str] = queue.Queue()
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _read_loop(self):
        try:
            while not self._stopped.is_set():
                line = self._stream.readline()
                if not line:
                    break
                self._queue.put(line)
        except Exception:
            pass

    def readline(self, timeout: float = 1.0) -> str | None:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop(self):
        self._stopped.set()


def detect_environment_kind() -> str:
    """Determine whether current host qualifies as a clean VM or dev host smoke (§S2C-404)."""
    if os.environ.get("SCAN2CAD_RUNNING_IN_CLEAN_VM") == "1":
        # Self-reported environment variables are not independently attested.
        return "SELF_REPORTED_VM_SMOKE"
    has_dev_tools = any(shutil.which(tool) for tool in ("cargo", "rustc", "git", "cl.exe"))
    if has_dev_tools or sys.executable:
        return "SELF_REPORTED_HOST_SMOKE"
    return "HOST_INSTALL_SMOKE"


def inspect_netstat_lines(netstat_output: str, target_pid: int | set[int]) -> tuple[bool, int, list[str]]:
    """Audit netstat connections for loopback confinement and reject wildcard binds (§S2C-416)."""
    is_safe = True
    external_conns = 0
    reasons: list[str] = []
    pids = {str(pid) for pid in (target_pid if isinstance(target_pid, set) else {target_pid})}
    for line in netstat_output.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[-1] in pids:
            local_addr = parts[1] if len(parts) > 1 else ""
            foreign_addr = parts[2] if len(parts) > 2 else ""
            state = parts[3] if len(parts) > 3 else ""

            if "0.0.0.0" in local_addr or "[::]" in local_addr:
                is_safe = False
                reasons.append(f"WILDCARD_0.0.0.0_LISTENING: {line.strip()}")

            if "ESTABLISHED" in state or "CLOSE_WAIT" in state:
                if not (foreign_addr.startswith("127.0.0.1") or foreign_addr.startswith("[::1]")):
                    external_conns += 1
                    is_safe = False
                    reasons.append(f"EXTERNAL_CONNECTION: {foreign_addr}")
    return is_safe, external_conns, reasons


def _process_descendants(process_rows: list[dict], root_pid: int) -> list[dict]:
    pending = [int(root_pid)]
    seen = {int(root_pid)}
    descendants = []
    while pending:
        parent_pid = pending.pop()
        for row in process_rows:
            pid = int(row["ProcessId"])
            if int(row["ParentProcessId"]) == parent_pid and pid not in seen:
                seen.add(pid)
                pending.append(pid)
                descendants.append(row)
    return descendants


def _process_snapshot() -> list[dict]:
    query = "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CommandLine | ConvertTo-Json -Compress"
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not inspect Windows process tree: {result.stderr[-1000:]}")
    rows = json.loads(result.stdout or "[]")
    return [rows] if isinstance(rows, dict) else rows


def _stop_test_descendants(root_pid: int, known_rows: list[dict]) -> bool:
    known = {int(row["ProcessId"]): row.get("ExecutablePath") for row in known_rows}
    snapshot = _process_snapshot()
    by_pid = {int(row["ProcessId"]): row for row in snapshot}
    remaining = _process_descendants(snapshot, root_pid)
    candidates = {int(row["ProcessId"]): row for row in remaining}
    candidates.update(
        {
            pid: row
            for pid, row in by_pid.items()
            if known.get(pid) and row.get("ExecutablePath") == known[pid]
        }
    )
    for row in candidates.values():
        pid = int(row["ProcessId"])
        if known.get(pid) and row.get("ExecutablePath") == known[pid]:
            subprocess.run(
                ["taskkill.exe", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=10,
            )
    snapshot = _process_snapshot()
    return not _process_descendants(snapshot, root_pid) and not any(
        int(row["ProcessId"]) in known
        and (
            known[int(row["ProcessId"])] is None
            or row.get("ExecutablePath") == known[int(row["ProcessId"])]
        )
        for row in snapshot
    )


def _finish_process_tree_shutdown(
    root_pid: int, known_rows: list[dict], *, parent_graceful: bool
) -> bool:
    try:
        descendants_shutdown = _stop_test_descendants(root_pid, known_rows)
    except Exception:
        descendants_shutdown = False
    return parent_graceful and descendants_shutdown


def _shutdown_test_server(proc, reader, known_processes: list[dict]) -> bool:
    graceful_shutdown = False
    try:
        reader.stop()
        try:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
            proc.wait(timeout=10)
            graceful_shutdown = proc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
    finally:
        process_tree_shutdown = _finish_process_tree_shutdown(
            proc.pid, known_processes, parent_graceful=graceful_shutdown
        )
    return process_tree_shutdown


def _request_window_close(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(hwnd, _):
        window_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
        if window_pid.value == pid:
            windows.append(hwnd)
        return True

    callback = callback_type(collect)
    if not user32.EnumWindows(callback, 0):
        return False
    return bool(windows) and all(user32.PostMessageW(hwnd, 0x0010, 0, 0) for hwnd in windows)


def verify_desktop_binary_lifecycle(studio_exe: Path, data_dir: Path) -> dict:
    """Verify Tauri starts its installed sidecar and closes the process tree."""
    if not studio_exe.is_file():
        return {"status": "SKIPPED", "desktop_binary_present": False, "reason": "Desktop binary not present in installation directory"}
    proc = None
    sidecar_pids: set[int] = set()
    known_process_rows: list[dict] = []
    try:
        proc = subprocess.Popen(
            [str(studio_exe)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "SCAN2CAD_DATA_DIR": str(data_dir.resolve())},
        )
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Desktop exited during startup ({proc.returncode})")
            known_process_rows = _process_descendants(_process_snapshot(), proc.pid)
            sidecar_pids = {
                int(row["ProcessId"])
                for row in known_process_rows
                if row.get("Name") == "scan2cad-server.exe"
            }
            if sidecar_pids:
                break
            time.sleep(0.25)
        if not sidecar_pids:
            raise RuntimeError("Tauri did not start its backend sidecar")
        if not _request_window_close(proc.pid):
            raise RuntimeError("Could not request a graceful close of the Tauri window")
        proc.wait(timeout=15.0)
        deadline = time.monotonic() + 10.0
        remaining = _process_descendants(_process_snapshot(), proc.pid)
        while time.monotonic() < deadline and remaining:
            time.sleep(0.25)
            remaining = _process_descendants(_process_snapshot(), proc.pid)
        if remaining:
            _stop_test_descendants(proc.pid, known_process_rows)
            raise RuntimeError(f"Tauri left child processes running: {[row.get('ProcessId') for row in remaining]}")
        return {
            "status": "PASS",
            "desktop_binary_present": True,
            "launched": True,
            "sidecar_started": True,
            "clean_shutdown": True,
            "no_orphan_workers": True,
            "reason": "Tauri sidecar started; window close ended the application and sidecar",
        }
    except Exception as exc:
        if proc is not None and proc.poll() is None:
            _request_window_close(proc.pid)
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2.0)
        no_orphans = True
        if proc is not None:
            try:
                no_orphans = _stop_test_descendants(proc.pid, known_process_rows)
            except Exception:
                no_orphans = False
        return {
            "status": "FAIL",
            "desktop_binary_present": True,
            "launched": proc is not None and proc.returncode is None,
            "clean_shutdown": False,
            "no_orphan_workers": no_orphans,
            "error": f"{type(exc).__name__}: {exc}",
        }


def execute_offline_cad_workflow(port: int, session_token: str) -> tuple[bool, dict]:
    """Exercise *real* REST routes, with no invented endpoints or false success.

    Uses a synthetic closed cube purely to test plumbing; its result is never
    counted as independent physical metrology or formal certification.
    """
    base = f"http://127.0.0.1:{port}/api/v1/projects"
    headers = {
        "Authorization": f"Bearer {session_token}",
        "Content-Type": "application/json",
        "User-Agent": "Scan2CAD-Release-Verify",
    }
    details = {"dataset_class": "SYNTHETIC_TEST_FIXTURE", "workflow": []}

    def json_request(url: str, body: dict | None, timeout: float = 30.0):
        request = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers=headers, method="POST" if body is not None else "GET",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        project = json_request(base, {"name": "Synthetic Offline Acceptance"})
        pid = project["id"]
        revision = project["revision"]
        details["workflow"].append("CREATE_PROJECT")

        # Closed cuboid, 8 vertices, 12 triangles; not a physical scan.
        vertices = [
            (0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0),
            (0, 0, 4), (10, 0, 4), (10, 10, 4), (0, 10, 4),
        ]
        triangles = [
            (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7),
            (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
            (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
        ]
        lines = [
            "ply", "format ascii 1.0", "comment synthetic acceptance fixture",
            "element vertex 8", "property float x", "property float y",
            "property float z", "element face 12",
            "property list uchar int vertex_indices", "end_header",
        ]
        lines.extend(" ".join(str(value) for value in point) for point in vertices)
        lines.extend("3 " + " ".join(str(index) for index in face) for face in triangles)
        scan_bytes = ("\n".join(lines) + "\n").encode("ascii")
        upload = urllib.request.Request(
            f"{base}/{pid}/upload?expected_revision={revision}&filename=acceptance.ply",
            data=scan_bytes,
            headers={
                "Authorization": f"Bearer {session_token}",
                "Content-Type": "application/octet-stream",
                "User-Agent": "Scan2CAD-Release-Verify",
            },
            method="POST",
        )
        with urllib.request.urlopen(upload, timeout=20.0) as response:
            asset = json.loads(response.read().decode("utf-8"))
        aid = asset["asset_id"]
        revision = asset["revision"]
        details["workflow"].append("UPLOAD_SYNTHETIC_SCAN")

        calibration = json_request(
            f"{base}/{pid}/calibrate",
            {
                "expected_revision": revision, "asset_id": aid,
                "scale_mm_per_source_unit": 1.0,
                "reference_id": "SYNTHETIC_RELEASE_FIXTURE_MM",
                "source_coordinate_unit": "mm", "user_confirmed": True,
            },
        )
        revision = calibration["revision"]
        details["workflow"].append("CALIBRATE_SYNTHETIC_SCAN")

        cad = json_request(
            f"{base}/{pid}/smart-gpu/reconstruct",
            {
                "expected_revision": revision, "asset_id": aid,
                "user_confirmed": True, "enable_design_intent": False,
            },
            timeout=120.0,
        )
        cid = cad.get("candidate_id")
        if not cid:
            return False, {"error": "CAD_CANDIDATE_NOT_CREATED", "details": details}
        details["workflow"].append("RECONSTRUCT_CAD_CANDIDATE")
        details["candidate_id"] = cid
        details["validation_status"] = cad.get("validation", {}).get("status")

        artifacts = cad.get("artifacts") or {}
        step_artifact = artifacts.get("model.step") or {}
        step_id = step_artifact.get("id")
        if not step_id:
            return False, {"error": "STEP_ARTIFACT_MISSING", "details": details}

        download_req = urllib.request.Request(
            f"{base}/{pid}/artifacts/{step_id}",
            headers={"Authorization": f"Bearer {session_token}",
                     "User-Agent": "Scan2CAD-Release-Verify"},
        )
        with urllib.request.urlopen(download_req, timeout=30.0) as response:
            step_bytes = response.read()
            expected_sha = response.headers.get("X-Content-SHA256")
        if expected_sha and hashlib.sha256(step_bytes).hexdigest() != expected_sha:
            return False, {"error": "STEP_HASH_MISMATCH", "details": details}

        # Only an actual OCC-parsed closed solid qualifies for this full
        # synthetic CAD E2E; an OPEN_SURFACE preview is not equivalent.
        from scan2cad_recovery.services.cad_service import CadService
        valid, reason = CadService(None).validate_step_bytes(step_bytes)
        details["step_sha256"] = hashlib.sha256(step_bytes).hexdigest()
        details["step_size_bytes"] = len(step_bytes)
        details["step_validation"] = reason
        if not valid:
            return False, {"error": "CAD_STEP_ROUNDTRIP_FAILED", "details": details}
        details["workflow"].append("DOWNLOAD_AND_VALIDATE_CLOSED_STEP")
        details["offline_e2e_complete"] = True
        return True, details
    except Exception as exc:
        details["exception_type"] = type(exc).__name__
        details["exception"] = str(exc)
        return False, details


def main():
    if not INSTALLER_PATH.is_file():
        raise FileNotFoundError(f"Installer not found at {INSTALLER_PATH}")
    installer_sha256 = compute_sha256(INSTALLER_PATH)
    print(f"Verified installer: {INSTALLER_PATH.name} (SHA-256: {installer_sha256})")

    evidence_dir = REPO_ROOT / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    install_log_path = evidence_dir / "install.log"
    offline_log_path = evidence_dir / "offline.log"

    env_kind = detect_environment_kind()
    print(f"[1/3] Environment kind: {env_kind}")

    install_root = Path(tempfile.mkdtemp(prefix="scan2cad-release-install-"))
    install_test_dir = install_root / "app"
    installation_cleaned = False

    def cleanup_installation():
        nonlocal installation_cleaned
        if installation_cleaned:
            return
        try:
            cleanup_nsis_installation(install_root, install_test_dir)
        finally:
            installation_cleaned = True

    atexit.register(cleanup_installation)
    payload_files = install_nsis(INSTALLER_PATH, install_test_dir)
    server_exe = install_test_dir / "scan2cad-server.exe"
    studio_exe = install_test_dir / "Scan2CAD Studio.exe"

    install_lines = [
        f"=== Scan2CAD Studio Windows Installation Receipt ===",
        f"Timestamp: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"Installer Path: {INSTALLER_PATH}",
        f"Installer SHA-256: {installer_sha256}",
        f"Target Installation Directory: {install_test_dir}",
        f"Receipt Kind: {env_kind}",
        f"Clean Environment Verified: {env_kind == 'CLEAN_VM_VERIFIED'}",
        f"Payload Files:",
        *[f"  - {name}: {size} bytes" for name, size in payload_files.items()],
        "Installation Status: SUCCESS (NSIS completed and required files verified)",
    ]

    session_token = "release-acceptance-offline-token-xyz123"
    print("[2/3] Launching backend server with non-blocking watchdog...")

    # Never test against a user's persistent projects or put auth tokens on
    # the process command line.
    verification_workspace = Path(tempfile.mkdtemp(prefix="scan2cad-release-verify-"))
    atexit.register(lambda: shutil.rmtree(verification_workspace, ignore_errors=True))
    proc = subprocess.Popen(
        [str(server_exe), "--port", "0", "--data-dir", str(verification_workspace)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env={**os.environ, "SCAN2CAD_SESSION_TOKEN": session_token},
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )

    port = None
    startup_lines = []
    owned_processes = []
    reader = NonBlockingLineReader(proc.stdout)
    start_time = time.monotonic()
    try:
        while time.monotonic() - start_time < 30:
            line = reader.readline(timeout=0.2)
            if not line:
                if proc.poll() is not None:
                    break
                continue
            line_clean = line.strip()
            startup_lines.append(line_clean)
            if "LISTEN_SOCKET_BOUND" in line_clean:
                try:
                    data = json.loads(line_clean)
                    port = int(data.get("port"))
                    break
                except Exception:
                    pass

        if port is None:
            raise RuntimeError(f"Failed to obtain loopback port from server output: {startup_lines}")

        print(f"Server bound to loopback 127.0.0.1:{port}")

        # Check health and version
        health_url = f"http://127.0.0.1:{port}/health"
        version_url = f"http://127.0.0.1:{port}/api/v1/version"

        with urllib.request.urlopen(health_url, timeout=5.0) as resp:
            health_status = resp.status
            health_data = json.loads(resp.read().decode("utf-8"))

        version_req = urllib.request.Request(
            version_url,
            headers={"Authorization": f"Bearer {session_token}", "User-Agent": "Scan2CAD-Release-Verify"},
        )
        with urllib.request.urlopen(version_req, timeout=5.0) as resp:
            version_status = resp.status
            version_data = json.loads(resp.read().decode("utf-8"))

        smoke_passed = health_status == 200 and version_status == 200

        # Execute full offline CAD workflow
        cad_e2e_passed, cad_details = execute_offline_cad_workflow(port, session_token)
        print(f"Offline CAD E2E Passed: {cad_e2e_passed}")

        # Network safety audit
        owned_processes = _process_descendants(_process_snapshot(), proc.pid)
        owned_pids = {proc.pid} | {int(row["ProcessId"]) for row in owned_processes}
        netstat_res = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, check=True)
        is_safe, external_conns, reasons = inspect_netstat_lines(netstat_res.stdout, owned_pids)

    finally:
        process_tree_shutdown = _shutdown_test_server(proc, reader, owned_processes)
        print(f"Backend process tree shutdown cleanly: {process_tree_shutdown}")

    desktop_test = verify_desktop_binary_lifecycle(studio_exe, verification_workspace)
    from scan2cad_recovery.release_manifest import redact_sensitive_tokens

    install_lines.extend([
        f"Server Launched: True (PID {proc.pid})",
        f"Loopback Bound: 127.0.0.1:{port}",
        f"Server Process Tree Shutdown Gracefully: {process_tree_shutdown}",
        f"Desktop Binary Tested: {desktop_test.get('desktop_binary_present', False)}",
        f"Desktop Binary Lifecycle Status: {desktop_test.get('status', 'SKIPPED')}",
        f"Desktop Binary Shutdown Gracefully: {desktop_test.get('clean_shutdown', True)}",
        f"Desktop Binary No Orphan Workers: {desktop_test.get('no_orphan_workers', True)}",
        f"Desktop Binary Error: {desktop_test.get('error', desktop_test.get('reason', ''))}",
    ])

    offline_lines = [
        f"=== Scan2CAD Studio Offline Workflow Verification Receipt ===",
        f"Timestamp: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"Installer SHA-256: {installer_sha256}",
        f"Bound Host: 127.0.0.1",
        f"Bound Port: {port}",
        f"Health Check: status={health_status}, response={json.dumps(health_data)}",
        f"Version Check: status={version_status}, response={json.dumps(version_data)}",
        f"External Network Connections Count: {external_conns}",
        f"Loopback Only: {is_safe}",
        f"Backend Startup Smoke Passed: {smoke_passed}",
        f"Offline CAD E2E Passed: {cad_e2e_passed}",
        f"Backend Process Tree Shutdown: {process_tree_shutdown}",
        f"Process Tree Cleanup Forced: {bool(owned_processes) and not process_tree_shutdown}",
    ]
    cleanup_installation()
    atexit.unregister(cleanup_installation)
    install_lines.append("Uninstallation Status: SUCCESS")
    raw_install_text = "\n".join(install_lines) + "\n"
    install_log_path.write_text(redact_sensitive_tokens(raw_install_text), encoding="utf-8")
    install_sha256 = compute_sha256(install_log_path)
    raw_offline_text = "\n".join(offline_lines) + "\n"
    offline_log_path.write_text(redact_sensitive_tokens(raw_offline_text), encoding="utf-8")
    offline_sha256 = compute_sha256(offline_log_path)

    install_receipt = {
        "schema_version": 2,
        "status": "PASS" if (smoke_passed and process_tree_shutdown and desktop_test.get("status") == "PASS") else "FAIL",
        "installer_sha256": installer_sha256,
        "receipt_kind": env_kind,
        "vm_attestation_verified": False,
        "clean_environment": env_kind == "CLEAN_VM_VERIFIED",
        "installed": True,
        "launched": desktop_test.get("launched") is True,
        "shutdown": desktop_test.get("clean_shutdown") is True and process_tree_shutdown,
        "desktop_binary_tested": desktop_test.get("desktop_binary_present", False),
        "desktop_lifecycle_passed": desktop_test.get("status") == "PASS",
        "tokens_redacted": True,
        "evidence_path": "evidence/install.log",
        "evidence_sha256": install_sha256,
    }
    install_receipt_path = evidence_dir / "windows_install_acceptance.json"
    install_receipt_path.write_text(json.dumps(install_receipt, indent=2) + "\n", encoding="utf-8")

    offline_receipt = {
        "schema_version": 2,
        "status": "PASS" if (smoke_passed and cad_e2e_passed and is_safe and process_tree_shutdown) else "FAIL",
        "installer_sha256": installer_sha256,
        "workflow_level": "OFFLINE_CAD_E2E" if cad_e2e_passed else "BACKEND_STARTUP_SMOKE",
        "workflow_passed": smoke_passed,
        "e2e_cad_passed": cad_e2e_passed,
        "loopback_only": is_safe,
        "external_network_connections": external_conns,
        "backend_process_tree_shutdown": process_tree_shutdown,
        "evidence_path": "evidence/offline.log",
        "evidence_sha256": offline_sha256,
    }
    offline_receipt_path = evidence_dir / "offline_acceptance.json"
    offline_receipt_path.write_text(json.dumps(offline_receipt, indent=2) + "\n", encoding="utf-8")

    print("[3/3] Generated and bound release receipts:")
    print(f"  - {install_receipt_path.name}")
    print(f"  - {offline_receipt_path.name}")
    passed = install_receipt["status"] == "PASS" and offline_receipt["status"] == "PASS" and not reasons
    print(f"Release receipts {'PASSED' if passed else 'FAILED'}.")
    return 0 if passed else 2


if __name__ == "__main__":
    main()
