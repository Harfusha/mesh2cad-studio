from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from scan2cad_recovery import mcp_server

pytestmark = pytest.mark.integration


def _configure_mcp(monkeypatch, root: Path) -> Path:
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    source = root / "scan.stl"
    source.write_bytes(b"synthetic scan")
    monkeypatch.setattr(mcp_server, "_data_dir", data_dir)
    monkeypatch.setenv("SCAN2CAD_ALLOWED_FILE_ROOTS", str(root))
    monkeypatch.setattr(
        mcp_server,
        "_with_gpu_admission",
        lambda operation, *args, **kwargs: operation(*args, **kwargs),
    )
    return source


def _call(source: Path, destination: Path) -> dict:
    return mcp_server.smart_gpu_reconstruct_scan(
        str(source), str(destination), scale_mm=1.0
    )


def test_smart_gpu_mcp_rejects_concurrent_same_output(tmp_path, monkeypatch):
    source = _configure_mcp(monkeypatch, tmp_path)
    destination = tmp_path / "output"
    entered = threading.Event()
    release = threading.Event()

    class BlockingEngine:
        def process_and_reconstruct(self, *_args, **_kwargs):
            entered.set()
            assert release.wait(timeout=10)
            return {"candidate_created": True}

    monkeypatch.setattr(mcp_server, "_new_smart_gpu_engine", BlockingEngine)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(_call, source, destination)
        try:
            assert entered.wait(timeout=5)
            assert _call(source, destination) == {
                "status": "ERROR",
                "error": "OUTPUT_BUSY",
            }
        finally:
            release.set()
        assert first.result(timeout=10) == {
            "status": "SUCCESS",
            "candidate_created": True,
        }

    assert (destination / ".scan2cad-workflow-locks").is_dir()
    assert not (tmp_path / ".scan2cad-workflow-locks").exists()


def test_smart_gpu_mcp_allows_distinct_output_directories(tmp_path, monkeypatch):
    source = _configure_mcp(monkeypatch, tmp_path)
    barrier = threading.Barrier(2)

    class BarrierEngine:
        def process_and_reconstruct(self, *_args, **_kwargs):
            barrier.wait(timeout=5)
            return {"candidate_created": True}

    monkeypatch.setattr(mcp_server, "_new_smart_gpu_engine", BarrierEngine)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda name: _call(source, tmp_path / name),
                ("output-a", "output-b"),
            )
        )

    assert results == [
        {"status": "SUCCESS", "candidate_created": True},
        {"status": "SUCCESS", "candidate_created": True},
    ]


def test_smart_gpu_mcp_releases_output_lock_after_engine_error(tmp_path, monkeypatch):
    source = _configure_mcp(monkeypatch, tmp_path)
    destination = tmp_path / "output"
    calls = 0

    class FailsOnceEngine:
        def process_and_reconstruct(self, *_args, **_kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("synthetic engine failure")
            return {"candidate_created": True}

    monkeypatch.setattr(mcp_server, "_new_smart_gpu_engine", FailsOnceEngine)
    assert _call(source, destination) == {
        "status": "ERROR",
        "error": "synthetic engine failure",
    }
    assert _call(source, destination) == {
        "status": "SUCCESS",
        "candidate_created": True,
    }


def test_smart_gpu_mcp_release_error_returns_structured_error(tmp_path, monkeypatch, caplog):
    source = _configure_mcp(monkeypatch, tmp_path)

    class FailedRelease:
        def release(self):
            raise OSError("synthetic unlock failure")

    class SuccessfulEngine:
        def process_and_reconstruct(self, *_args, **_kwargs):
            return {"candidate_created": True}

    monkeypatch.setattr(
        mcp_server.WorkflowAttemptLock,
        "acquire",
        lambda *_args, **_kwargs: FailedRelease(),
    )
    monkeypatch.setattr(mcp_server, "_new_smart_gpu_engine", SuccessfulEngine)

    assert _call(source, tmp_path / "output") == {
        "status": "ERROR",
        "error": "OUTPUT_LOCK_RELEASE_FAILED:synthetic unlock failure",
    }
    assert "Could not release SMART output lock" in caplog.text


@pytest.mark.skipif(os.name != "nt", reason="Windows path identity and msvcrt lock")
def test_smart_gpu_mcp_same_output_lock_crosses_processes_and_allow_roots(
    tmp_path, monkeypatch
):
    source = _configure_mcp(monkeypatch, tmp_path)
    destination = tmp_path / "output"
    destination.mkdir()
    started = tmp_path / "child-started"
    release = tmp_path / "child-release"
    child_result = tmp_path / "child-result.json"
    repo_root = Path(__file__).resolve().parents[1]
    script = r'''
import json, sys, time
from pathlib import Path
from scan2cad_recovery import mcp_server

source, destination, started, release, result_path = map(Path, sys.argv[1:])
mcp_server._data_dir = destination.parent / "child-data"
mcp_server._with_gpu_admission = lambda operation, *args, **kwargs: operation(*args, **kwargs)

class BlockingEngine:
    def process_and_reconstruct(self, *_args, **_kwargs):
        started.write_text("entered", encoding="utf-8")
        deadline = time.monotonic() + 10
        while not release.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("test release was not signalled")
            time.sleep(0.02)
        return {"candidate_created": True}

mcp_server._new_smart_gpu_engine = BlockingEngine
result = mcp_server.smart_gpu_reconstruct_scan(str(source), str(destination), scale_mm=1.0)
result_path.write_text(json.dumps(result), encoding="utf-8")
'''
    env = os.environ.copy()
    env["SCAN2CAD_ALLOWED_FILE_ROOTS"] = os.pathsep.join(
        (str(destination), str(source.parent))
    )
    env["PYTHONPATH"] = str(repo_root) + os.pathsep + env.get("PYTHONPATH", "")
    child_destination = destination
    if os.name == "nt":
        child_destination = destination.with_name(destination.name.upper())
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            str(source),
            str(child_destination),
            str(started),
            str(release),
            str(child_result),
        ],
        cwd=repo_root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10
    try:
        while not started.exists() and process.poll() is None:
            if time.monotonic() >= deadline:
                raise TimeoutError("child reconstruction did not enter engine")
            time.sleep(0.02)
        assert started.exists()
        assert _call(source, destination) == {
            "status": "ERROR",
            "error": "OUTPUT_BUSY",
        }
    finally:
        release.write_text("release", encoding="utf-8")
    stdout, stderr = process.communicate(timeout=15)
    assert process.returncode == 0, (stdout, stderr)
    assert json.loads(child_result.read_text(encoding="utf-8")) == {
        "status": "SUCCESS",
        "candidate_created": True,
    }
    assert (destination / ".scan2cad-workflow-locks").is_dir()
