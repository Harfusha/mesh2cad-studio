import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import verify_windows_release_receipts as receipts
from scan2cad_recovery.release_gate import _is_clean_install_verified, _is_offline_cad_verified

pytestmark = pytest.mark.unit


def test_installed_sidecar_startup_timeout_covers_cold_onefile_extract():
    assert receipts.SERVER_STARTUP_TIMEOUT_SECONDS >= 90


def test_desktop_lifecycle_budget_covers_sidecar_startup():
    assert receipts.DESKTOP_STARTUP_TIMEOUT_SECONDS >= receipts.SERVER_STARTUP_TIMEOUT_SECONDS + 30
    assert receipts.DESKTOP_CHILD_PROCESS_EXIT_TIMEOUT_SECONDS >= 30


def test_release_gate_requires_verified_desktop_restart():
    receipt = {
        "clean_environment": True,
        "installed": True,
        "launched": True,
        "shutdown": True,
        "desktop_lifecycle_passed": True,
        "pytorch_import_passed": True,
        "gpu_operation_passed": True,
    }

    assert not _is_clean_install_verified(receipt, is_clean_vm=True)
    receipt["desktop_restart_passed"] = False
    assert not _is_clean_install_verified(receipt, is_clean_vm=True)
    receipt["desktop_restart_passed"] = True
    assert not _is_clean_install_verified(receipt, is_clean_vm=True)
    receipt["desktop_project_persistence_passed"] = True
    assert _is_clean_install_verified(receipt, is_clean_vm=True)
    assert not _is_clean_install_verified(receipt, is_clean_vm=False)


def test_project_persistence_snapshot_requires_intact_cad_artifacts(tmp_path):
    from scan2cad_recovery.services.project_service import ProjectService
    from scan2cad_recovery.store import Store, ident, utc

    store = Store(tmp_path)
    project = ProjectService(store).create_project("Restart persistence")
    asset_id = ident("asset")
    candidate_id = ident("cad")
    raw = b"synthetic scan"
    raw_path = f"raw/{asset_id}.ply"
    raw_sha = store.publish(project["id"], raw_path, raw)
    step = b"synthetic closed STEP"
    step_path = f"cad/{candidate_id}/model.step"
    step_sha = store.publish(project["id"], step_path, step)

    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project["id"], "raw_scan", raw_path, raw_sha, "scan.ply", utc()),
        )
        for kind in ("model.step", "lineage.json", "validation.json"):
            content = step if kind == "model.step" else kind.encode()
            relative_path = step_path if kind == "model.step" else f"cad/{candidate_id}/{kind}"
            digest = step_sha if kind == "model.step" else store.publish(project["id"], relative_path, content)
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                (ident("artifact"), project["id"], candidate_id, kind, relative_path, digest, utc()),
            )

    details = {"project_id": project["id"], "asset_id": asset_id, "candidate_id": candidate_id, "step_sha256": step_sha}
    assert receipts._project_persistence_snapshot(tmp_path, details) is not None

    (tmp_path / "project_files" / project["id"] / step_path).write_bytes(b"modified STEP")
    assert receipts._project_persistence_snapshot(tmp_path, details) is None


def test_desktop_restart_reuses_data_and_checks_project_persistence(tmp_path, monkeypatch):
    calls = []
    snapshots = iter(({"revision": 4, "step_sha256": "a" * 64}, {"revision": 4, "step_sha256": "a" * 64}))

    def lifecycle(studio_exe, data_dir):
        calls.append((studio_exe, data_dir))
        return {
            "status": "PASS",
            "desktop_binary_present": True,
            "launched": True,
            "sidecar_started": True,
            "clean_shutdown": True,
            "no_orphan_workers": True,
        }

    monkeypatch.setattr(receipts, "verify_desktop_binary_lifecycle", lifecycle)
    monkeypatch.setattr(receipts, "_project_persistence_snapshot", lambda *_: next(snapshots))
    studio = tmp_path / "Scan2CAD Studio.exe"
    data_dir = tmp_path / "same-data"
    project = {"project_id": "project-123", "candidate_id": "cad-123", "step_sha256": "a" * 64}

    result = receipts.verify_desktop_binary_restart(studio, data_dir, project)

    assert result["status"] == "PASS"
    assert result["restart_passed"] is True
    assert result["project_persistence_passed"] is True
    assert result["launch_count"] == 2
    assert calls == [(studio, data_dir), (studio, data_dir)]


def test_desktop_restart_fails_when_persisted_project_changes(tmp_path, monkeypatch):
    snapshots = iter(({"revision": 4, "step_sha256": "a" * 64}, {"revision": 0, "step_sha256": ""}))
    monkeypatch.setattr(receipts, "_project_persistence_snapshot", lambda *_: next(snapshots))
    monkeypatch.setattr(
        receipts,
        "verify_desktop_binary_lifecycle",
        lambda *_: {"status": "PASS", "launched": True, "sidecar_started": True, "clean_shutdown": True, "no_orphan_workers": True},
    )

    result = receipts.verify_desktop_binary_restart(
        tmp_path / "Studio.exe",
        tmp_path,
        {"project_id": "project-123", "candidate_id": "cad-123", "step_sha256": "a" * 64},
    )

    assert result["status"] == "FAIL"
    assert result["restart_passed"] is False
    assert result["project_persistence_passed"] is False


def test_desktop_restart_fails_when_second_launch_fails(tmp_path, monkeypatch):
    outcomes = iter((
        {"status": "PASS", "launched": True, "sidecar_started": True, "clean_shutdown": True, "no_orphan_workers": True},
        {"status": "FAIL", "launched": True, "sidecar_started": False, "clean_shutdown": False, "no_orphan_workers": True},
    ))
    monkeypatch.setattr(receipts, "verify_desktop_binary_lifecycle", lambda *_: next(outcomes))
    monkeypatch.setattr(receipts, "_project_persistence_snapshot", lambda *_: {"revision": 4})

    result = receipts.verify_desktop_binary_restart(
        tmp_path / "Studio.exe", tmp_path,
        {"project_id": "project-123", "candidate_id": "cad-123", "step_sha256": "a" * 64},
    )

    assert result["status"] == "FAIL"
    assert result["restart_passed"] is False
    assert result["launch_count"] == 2
    assert result["sidecar_started"] is False
    assert result["clean_shutdown"] is False


def test_studio_window_filter_excludes_framework_message_window():
    assert receipts._is_studio_main_window_title("Scan2CAD Studio v1.0")
    assert not receipts._is_studio_main_window_title("Tao Thread Event Target")


def test_close_requests_only_the_detected_studio_window(monkeypatch):
    import ctypes

    sent = []

    class User32:
        def PostMessageW(self, hwnd, message, wparam, lparam):
            sent.append((hwnd, message, wparam, lparam))
            return True

    monkeypatch.setattr(receipts, "_studio_window_handles", lambda _: [42])
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: User32())

    assert receipts._request_window_close(1234)
    assert sent == [(42, 0x0010, 0, 0)]


def test_install_nsis_uses_new_target_and_requires_installed_payload(tmp_path, monkeypatch):
    target = tmp_path / "Scan2CAD install"
    installer = tmp_path / "installer.exe"
    installer.write_bytes(b"installer")
    expected = ("Scan2CAD Studio.exe", "scan2cad-server.exe", "uninstall.exe")
    commands = []

    def install(command, **kwargs):
        commands.append(command)
        target.mkdir()
        for name in expected:
            (target / name).write_bytes(b"payload")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(receipts.subprocess, "run", install)

    assert receipts.install_nsis(installer, target) == {
        name: len(b"payload") for name in expected
    }
    assert commands == [[str(installer), "/S", f"/D={target}"]]


def test_install_nsis_refuses_existing_target(tmp_path, monkeypatch):
    target = tmp_path / "existing"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("keep")
    installer = tmp_path / "installer.exe"
    installer.write_bytes(b"installer")

    def unexpected_run(*args, **kwargs):
        pytest.fail("installer must not run into an existing directory")

    monkeypatch.setattr(receipts.subprocess, "run", unexpected_run)

    with pytest.raises(FileExistsError):
        receipts.install_nsis(installer, target)
    assert sentinel.read_text() == "keep"


def test_desktop_lifecycle_uses_temporary_data_and_closes_sidecar(tmp_path, monkeypatch):
    studio = tmp_path / "Scan2CAD Studio.exe"
    studio.write_bytes(b"studio")
    data_dir = tmp_path / "verification-data"
    data_dir.mkdir()
    captured = {}

    class Process:
        pid = 1234
        returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout):
            self.returncode = 0

    process = Process()

    def popen(command, **kwargs):
        captured.update(kwargs)
        return process

    snapshots = iter((
        [{"ProcessId": 5678, "ParentProcessId": 1234, "Name": "scan2cad-server.exe", "ExecutablePath": str(tmp_path / "scan2cad-server.exe")}],
        [],
    ))
    monkeypatch.setattr(receipts.subprocess, "Popen", popen)
    monkeypatch.setattr(receipts, "_process_snapshot", lambda: next(snapshots))
    monkeypatch.setattr(receipts, "_has_visible_window", lambda _: True)
    monkeypatch.setattr(receipts, "_request_window_close", lambda _: True)

    result = receipts.verify_desktop_binary_lifecycle(studio, data_dir)

    assert result["status"] == "PASS"
    assert result["sidecar_started"] is True
    assert result["no_orphan_workers"] is True
    assert captured["env"]["SCAN2CAD_DATA_DIR"] == str(data_dir.resolve())


def test_desktop_lifecycle_waits_for_visible_window_before_closing(tmp_path, monkeypatch):
    studio = tmp_path / "Scan2CAD Studio.exe"
    studio.write_bytes(b"studio")
    process = SimpleNamespace(pid=1234, returncode=None)
    visible = iter((False, True))
    visible_checks = []
    snapshots = iter((
        [{"ProcessId": 5678, "ParentProcessId": 1234, "Name": "scan2cad-server.exe"}],
        [{"ProcessId": 5678, "ParentProcessId": 1234, "Name": "scan2cad-server.exe"}],
        [],
    ))
    close_calls = []

    def wait(timeout):
        process.returncode = 0

    process.wait = wait
    process.poll = lambda: process.returncode
    monkeypatch.setattr(receipts.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(receipts, "_process_snapshot", lambda: next(snapshots))
    def has_visible_window(pid):
        visible_checks.append(pid)
        return next(visible)

    monkeypatch.setattr(receipts, "_has_visible_window", has_visible_window, raising=False)
    monkeypatch.setattr(receipts, "_request_window_close", lambda pid: close_calls.append(pid) or True)
    monkeypatch.setattr(receipts.time, "sleep", lambda _: None)

    result = receipts.verify_desktop_binary_lifecycle(studio, tmp_path)

    assert result["status"] == "PASS"
    assert len(visible_checks) == 2
    assert close_calls == [process.pid]


def test_desktop_receipt_keeps_launched_true_after_forced_shutdown(tmp_path, monkeypatch):
    studio = tmp_path / "Scan2CAD Studio.exe"
    studio.write_bytes(b"studio")

    class HungProcess:
        pid = 1234
        returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout):
            if self.returncode is not None:
                return self.returncode
            raise subprocess.TimeoutExpired("studio", timeout)

        def kill(self):
            self.returncode = -9

    process = HungProcess()
    monkeypatch.setattr(receipts.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(
        receipts,
        "_process_snapshot",
        lambda: [{"ProcessId": 5678, "ParentProcessId": process.pid, "Name": "scan2cad-server.exe"}],
    )
    monkeypatch.setattr(receipts, "_has_visible_window", lambda _: True)
    monkeypatch.setattr(receipts, "_request_window_close", lambda _: True)
    monkeypatch.setattr(receipts, "_stop_test_descendants", lambda *_: True)
    monkeypatch.setattr(receipts.time, "sleep", lambda _: None)

    result = receipts.verify_desktop_binary_lifecycle(studio, tmp_path)

    assert result["status"] == "FAIL"
    assert result["launched"] is True
    assert result["clean_shutdown"] is False


def test_process_tree_finds_nested_pyinstaller_child():
    rows = [
        {"ProcessId": 20, "ParentProcessId": 10, "Name": "scan2cad-server.exe"},
        {"ProcessId": 30, "ParentProcessId": 20, "Name": "scan2cad-server.exe"},
        {"ProcessId": 40, "ParentProcessId": 99, "Name": "unrelated.exe"},
    ]

    assert [row["ProcessId"] for row in receipts._process_descendants(rows, 10)] == [20, 30]


@pytest.mark.parametrize(
    "stdout",
    [
        '{"ProcessId":"not-an-id","ParentProcessId":1}',
        '[{"ProcessId":1,"ParentProcessId":"not-a-parent-id"}]',
    ],
)
def test_process_snapshot_rejects_malformed_windows_rows(stdout, monkeypatch):
    monkeypatch.setattr(receipts, "_process_snapshot_win32", lambda: None)
    monkeypatch.setattr(
        receipts.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stderr="", stdout=stdout
        ),
    )

    with pytest.raises(RuntimeError, match="Invalid Windows process snapshot"):
        receipts._process_snapshot()


def test_process_snapshot_accepts_a_single_windows_row(monkeypatch):
    row = {"ProcessId": 2, "ParentProcessId": 1, "Name": "worker.exe"}
    monkeypatch.setattr(receipts, "_process_snapshot_win32", lambda: None)
    monkeypatch.setattr(
        receipts.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stderr="", stdout=json.dumps(row)
        ),
    )

    assert receipts._process_snapshot() == [row]


def test_process_cleanup_finds_orphan_after_parent_exit(tmp_path, monkeypatch):
    executable = str(tmp_path / "scan2cad-server.exe")
    orphan = {
        "ProcessId": 20,
        "ParentProcessId": 999,
        "Name": "scan2cad-server.exe",
        "ExecutablePath": executable,
    }
    snapshots = iter(([orphan], []))
    commands = []
    monkeypatch.setattr(receipts, "_process_snapshot", lambda: next(snapshots))
    monkeypatch.setattr(
        receipts.subprocess,
        "run",
        lambda command, **_: commands.append(command),
    )

    assert receipts._stop_test_descendants(
        10, [dict(orphan, ParentProcessId=10)]
    )
    assert commands == [["taskkill.exe", "/PID", "20", "/T", "/F"]]


def test_process_cleanup_fails_closed_when_executable_is_unknown(monkeypatch):
    orphan = {
        "ProcessId": 20,
        "ParentProcessId": 999,
        "Name": "scan2cad-server.exe",
        "ExecutablePath": None,
    }
    snapshots = iter(([orphan], [orphan]))
    monkeypatch.setattr(receipts, "_process_snapshot", lambda: next(snapshots))
    monkeypatch.setattr(
        receipts.subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("unknown process must not be terminated"),
    )

    assert not receipts._stop_test_descendants(
        10, [dict(orphan, ParentProcessId=10)]
    )


def test_process_tree_cleanup_runs_when_parent_shutdown_is_not_graceful(monkeypatch):
    calls = []
    monkeypatch.setattr(
        receipts,
        "_stop_test_descendants",
        lambda pid, rows: calls.append((pid, rows)) or True,
    )

    assert not receipts._finish_process_tree_shutdown(10, [], parent_graceful=False)
    assert calls == [(10, [])]


def test_process_tree_cleanup_runs_after_terminate_timeout(monkeypatch):
    calls = []

    class Process:
        pid = 10
        returncode = None

        def send_signal(self, _signal):
            raise OSError("graceful shutdown unavailable")

        def poll(self):
            return self.returncode

        def terminate(self):
            calls.append("terminate")

        def kill(self):
            calls.append("kill")

        def wait(self, timeout):
            calls.append(("wait", timeout))
            if timeout == 5:
                raise subprocess.TimeoutExpired("server", timeout)
            self.returncode = -9

    class Reader:
        def stop(self):
            calls.append("reader.stop")

    monkeypatch.setattr(
        receipts,
        "_stop_test_descendants",
        lambda pid, rows: calls.append(("descendants", pid, rows)) or True,
    )

    assert not receipts._shutdown_test_server(Process(), Reader(), [])
    assert calls == [
        "reader.stop",
        "terminate",
        ("wait", 5),
        "kill",
        ("wait", 2),
        ("descendants", 10, []),
    ]


def test_network_audit_includes_child_process_ids():
    connections = "TCP 127.0.0.1:50000 127.0.0.1:50001 ESTABLISHED 20\nTCP 127.0.0.1:50002 203.0.113.8:443 ESTABLISHED 30"

    safe, external, reasons = receipts.inspect_netstat_lines(connections, {10, 20, 30})

    assert not safe
    assert external == 1
    assert "EXTERNAL_CONNECTION: 203.0.113.8:443" in reasons[0]


def test_offline_release_receipt_requires_process_tree_shutdown():
    receipt = {
        "schema_version": 2,
        "status": "PASS",
        "workflow_level": "OFFLINE_CAD_E2E",
        "workflow_passed": True,
        "e2e_cad_passed": True,
        "loopback_only": True,
        "external_network_connections": 0,
        "backend_process_tree_shutdown": True,
        "pytorch_import_passed": True,
        "gpu_operation_passed": True,
    }

    assert _is_offline_cad_verified(receipt)
    receipt["backend_process_tree_shutdown"] = False
    assert not _is_offline_cad_verified(receipt)
