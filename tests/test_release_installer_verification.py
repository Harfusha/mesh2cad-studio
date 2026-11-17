import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import verify_windows_release_receipts as receipts
from scan2cad_recovery.release_gate import _is_offline_cad_verified

pytestmark = pytest.mark.unit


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
    monkeypatch.setattr(receipts, "_request_window_close", lambda _: True)

    result = receipts.verify_desktop_binary_lifecycle(studio, data_dir)

    assert result["status"] == "PASS"
    assert result["sidecar_started"] is True
    assert result["no_orphan_workers"] is True
    assert captured["env"]["SCAN2CAD_DATA_DIR"] == str(data_dir.resolve())


def test_process_tree_finds_nested_pyinstaller_child():
    rows = [
        {"ProcessId": 20, "ParentProcessId": 10, "Name": "scan2cad-server.exe"},
        {"ProcessId": 30, "ParentProcessId": 20, "Name": "scan2cad-server.exe"},
        {"ProcessId": 40, "ParentProcessId": 99, "Name": "unrelated.exe"},
    ]

    assert [row["ProcessId"] for row in receipts._process_descendants(rows, 10)] == [20, 30]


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
    }

    assert _is_offline_cad_verified(receipt)
    receipt["backend_process_tree_shutdown"] = False
    assert not _is_offline_cad_verified(receipt)
