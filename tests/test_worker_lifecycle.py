from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from scan2cad_recovery.worker_protocol import (
    ActiveJob,
    JobClass,
    JobExecutionError,
    JobLimits,
    JobManifest,
    worker_capability_profile,
)
pytestmark = pytest.mark.unit


def _manifest(**limit_overrides: Any) -> JobManifest:
    memory_budget_mb = limit_overrides.pop("memory_budget_mb", 0)
    limits = JobLimits(timeout_seconds=5, memory_budget_mb=memory_budget_mb)
    for name, value in limit_overrides.items():
        setattr(limits, name, value)
    job_class = JobClass.SAFE if memory_budget_mb == 0 else JobClass.CPU
    return JobManifest(
        job_id="job-test",
        project_id="project-test",
        project_revision=0,
        tool="test",
        limits=limits,
        job_class=job_class,
    )


@pytest.mark.parametrize(
    ("platform_name", "expected_name", "memory_limited"),
    [
        ("win32", "windows-job-object", True),
        ("linux", "posix-process-group", False),
        ("darwin", "posix-process-group", False),
        ("freebsd14", "posix-process-group", False),
        ("aix", "unsupported", False),
    ],
)
def test_worker_capability_profile_is_explicit(
    platform_name: str, expected_name: str, memory_limited: bool
) -> None:
    profile = worker_capability_profile(platform_name)

    assert profile.name == expected_name
    assert profile.memory_limit_enforced is memory_limited
    assert profile.cpu_thread_limit_enforced is False
    assert profile.library_thread_hint is (expected_name != "unsupported")
    assert profile.os_cpu_quota_enforced is False


def test_posix_profile_fails_closed_for_memory_limited_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    job = ActiveJob(_manifest(memory_budget_mb=512), [sys.executable, "-c", "pass"])

    with pytest.raises(JobExecutionError, match="JOB_MEMORY_GUARD_UNAVAILABLE"):
        job.start()

    assert job.process is None
    assert job._admission_lease is None


def test_unknown_profile_fails_closed_even_for_safe_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "aix")
    job = ActiveJob(_manifest(), [sys.executable, "-c", "pass"])

    with pytest.raises(JobExecutionError, match="JOB_PROCESS_TREE_GUARD_UNAVAILABLE"):
        job.start()

    assert job.process is None
    assert job._admission_lease is None


def test_cancelled_worker_preserves_caller_owned_output(tmp_path: Path) -> None:
    output_dir = tmp_path / "caller-output"
    output_dir.mkdir()
    output_file = output_dir / "accepted-result.bin"
    output_file.write_bytes(b"caller-owned-result")
    manifest = _manifest()
    manifest.output_directory = str(output_dir)
    job = ActiveJob(manifest, [sys.executable, "-c", "import time; time.sleep(60)"])

    job.start()
    job.cancel()

    assert job.process is not None
    assert job.process.poll() is not None
    assert output_file.read_bytes() == b"caller-owned-result"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("timeout_seconds", 0),
        ("timeout_seconds", -1),
        ("timeout_seconds", 1.5),
        ("timeout_seconds", True),
        ("memory_budget_mb", -1),
        ("memory_budget_mb", True),
        ("cpu_threads", 0),
        ("cpu_threads", 1.5),
        ("cpu_threads", (os.cpu_count() or 1) + 1),
        ("can_cancel", 1),
        ("requires_gpu", "false"),
    ],
)
def test_job_limits_reject_invalid_values(name: str, value: Any) -> None:
    with pytest.raises(ValueError):
        JobLimits(**{name: value})


def test_active_job_revalidates_mutated_limits_before_launch(tmp_path: Path) -> None:
    manifest = _manifest()
    manifest.limits.cpu_threads = 0
    job = ActiveJob(manifest, [sys.executable, "-c", "pass"], cwd=tmp_path)

    with pytest.raises(ValueError, match="JOB_CPU_THREAD_LIMIT_INVALID"):
        job.start()

    assert job.process is None


def test_job_manifest_roundtrips_resource_class_and_rejects_limits_over_class_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limits = JobLimits(timeout_seconds=30, memory_budget_mb=1024, cpu_threads=2, requires_gpu=True)
    manifest = JobManifest(
        job_id="job-gpu",
        project_id="project-test",
        project_revision=0,
        tool="geometry.gpu_fit",
        limits=limits,
        job_class=JobClass.GPU,
    )

    payload = manifest.to_dict()
    assert payload["job_class"] == "gpu"
    assert JobManifest.from_dict(payload).job_class is JobClass.GPU

    # Keep the invalid value under the host's OS limit so this reaches the class cap.
    monkeypatch.setattr("scan2cad_recovery.worker_protocol.os.cpu_count", lambda: 4)
    manifest.limits.cpu_threads = 3
    with pytest.raises(ValueError, match="JOB_RESOURCE_CLASS_LIMIT_EXCEEDED"):
        manifest.validate_resource_policy()

    unbounded = JobManifest(
        job_id="job-cpu-unbounded",
        project_id="project-test",
        project_revision=0,
        tool="geometry.cpu_fit",
        limits=JobLimits(memory_budget_mb=0),
        job_class=JobClass.CPU,
    )
    with pytest.raises(ValueError, match="JOB_RESOURCE_CLASS_LIMIT_EXCEEDED"):
        unbounded.validate_resource_policy()


def test_job_manifest_requires_resource_class() -> None:
    payload = _manifest().to_dict()
    payload.pop("job_class", None)

    with pytest.raises(ValueError, match="JOB_CLASS_REQUIRED"):
        JobManifest.from_dict(payload)


@pytest.mark.parametrize("schema_version", [None, 0, 2, "1", True])
def test_job_manifest_rejects_missing_or_noncurrent_schema_version(
    schema_version: object,
) -> None:
    payload = _manifest().to_dict()
    if schema_version is None:
        payload.pop("schema_version")
    else:
        payload["schema_version"] = schema_version

    with pytest.raises(ValueError, match="JOB_SCHEMA_VERSION_UNSUPPORTED"):
        JobManifest.from_dict(payload)


def test_gpu_job_class_allows_only_one_active_worker_per_installation(tmp_path: Path) -> None:
    def gpu_manifest(job_id: str) -> JobManifest:
        return JobManifest(
            job_id=job_id,
            project_id="project-test",
            project_revision=0,
            tool="geometry.gpu_fit",
            limits=JobLimits(timeout_seconds=30, memory_budget_mb=1024, cpu_threads=1, requires_gpu=True),
            job_class=JobClass.GPU,
        )

    script = tmp_path / "gpu_worker.py"
    script.write_text("import time; time.sleep(10)\n", encoding="utf-8")
    first = ActiveJob(gpu_manifest("gpu-1"), [sys.executable, str(script)], cwd=tmp_path)
    second = ActiveJob(gpu_manifest("gpu-2"), [sys.executable, str(script)], cwd=tmp_path)
    first.start()
    try:
        code = (
            "from scan2cad_recovery.worker_protocol import JobClass, JobExecutionError, _JobClassAdmission; "
            "\ntry: _JobClassAdmission.acquire(JobClass.GPU)\n"
            "except JobExecutionError: print('BUSY')\n"
            "else: print('ACQUIRED')"
        )
        contender = subprocess.run(
            [sys.executable, "-c", code],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert contender.returncode == 0
        assert contender.stdout.strip() == "BUSY"
        with pytest.raises(JobExecutionError, match="JOB_RESOURCE_CLASS_CONCURRENCY_EXCEEDED"):
            second.start()
        assert second.process is None
    finally:
        first.cancel()

    third = ActiveJob(gpu_manifest("gpu-3"), [sys.executable, str(script)], cwd=tmp_path)
    third.start()
    third.cancel()


def test_worker_environment_receives_manifest_cpu_thread_limit(tmp_path: Path) -> None:
    thread_env_keys = (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    )
    script = tmp_path / "thread_limits.py"
    script.write_text(
        "import json, os\n"
        f"keys = {thread_env_keys!r}\n"
        "print(json.dumps({'type': 'THREAD_LIMITS', 'values': {key: os.environ.get(key) for key in keys}}), flush=True)\n",
        encoding="utf-8",
    )
    job = ActiveJob(
        _manifest(cpu_threads=2), [sys.executable, str(script)], cwd=tmp_path
    )

    job.start()
    assert job.wait(timeout=5) == 0

    event = next(event for event in job.events if event.get("type") == "THREAD_LIMITS")
    assert event["values"] == {key: "2" for key in thread_env_keys}


def test_poll_events_is_nonblocking_while_worker_is_silent(tmp_path: Path) -> None:
    script = tmp_path / "silent.py"
    script.write_text("import time; time.sleep(10)\n", encoding="utf-8")
    job = ActiveJob(_manifest(), [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    try:
        started = time.monotonic()
        assert job.poll_events() == []
        assert time.monotonic() - started < 0.1
        assert job.wait(timeout=20) == 0
    finally:
        if job.process and job.process.poll() is None:
            job.cancel()


def test_worker_drains_both_pipes_and_preserves_bounded_invalid_stdout(
    tmp_path: Path,
) -> None:
    script = tmp_path / "noisy.py"
    script.write_text(
        "import sys\n"
        "print('{not json}', flush=True)\n"
        "print('{\\\"type\\\":\\\"PROGRESS\\\",\\\"value\\\":1}', flush=True)\n"
        "for i in range(10000): print('x'*128, file=sys.stderr)\n",
        encoding="utf-8",
    )
    job = ActiveJob(_manifest(), [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    assert job.wait(timeout=5) == 0
    worker_events = job.poll_events()
    assert any(event.get("type") == "PROGRESS" for event in worker_events)
    logs = [event for event in worker_events if event.get("type") == "WORKER_LOG"]
    assert logs and logs[0]["stream"] == "stdout"
    assert len(job._stderr_text()) <= 65_536


def test_worker_event_history_and_queue_stay_bounded_for_10000_events(
    tmp_path: Path,
) -> None:
    script = tmp_path / "many_events.py"
    script.write_text(
        "for i in range(10000): print('{\\\"type\\\":\\\"PROGRESS\\\",\\\"sequence\\\":%d}' % i, flush=True)\n",
        encoding="utf-8",
    )
    job = ActiveJob(_manifest(), [sys.executable, str(script)], cwd=tmp_path)
    job.start()

    assert job.wait(timeout=5) == 0
    events = job.poll_events()

    assert len(job.events) <= 4096
    dropped = [event for event in events if event.get("type") == "EVENTS_DROPPED"]
    assert len(events) <= 2049
    assert dropped and dropped[0]["count"] > 0


def test_worker_hard_timeout_terminates_process(tmp_path: Path) -> None:
    script = tmp_path / "timeout.py"
    script.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    job = ActiveJob(_manifest(memory_budget_mb=0), [sys.executable, str(script)], cwd=tmp_path)
    job.start()

    with pytest.raises(JobExecutionError, match="JOB_TIMEOUT_EXCEEDED"):
        job.wait(timeout=0.1)

    assert job.status == "FAILED_TERMINAL"
    assert job.process is not None and job.process.poll() is not None


def test_worker_nonzero_exit_is_terminal_failure(tmp_path: Path) -> None:
    script = tmp_path / "crash.py"
    script.write_text("import sys; print('worker-crashed', file=sys.stderr, flush=True); sys.exit(7)\n", encoding="utf-8")
    job = ActiveJob(_manifest(), [sys.executable, str(script)], cwd=tmp_path)
    job.start()

    with pytest.raises(JobExecutionError, match="Process exited with 7"):
        job.wait(timeout=3)

    assert job.status == "FAILED_TERMINAL"


def test_windows_job_object_assignment_failure_stops_worker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import scan2cad_recovery.job_objects as objects
    import scan2cad_recovery.worker_protocol as protocol

    marker = tmp_path / "failed-assignment-worker-ran.txt"

    class FailedGuard:
        def __init__(self, **_kwargs: Any) -> None:
            self.closed = False

        def assign_process(self, process: subprocess.Popen[Any]) -> bool:
            assert process.poll() is None
            deadline = time.monotonic() + 0.5
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not marker.exists(), "worker payload ran before failed Job Object assignment"
            return False

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(objects, "JobObjectGuard", FailedGuard)
    script = tmp_path / "should_not_run.py"
    script.write_text(
        f"import pathlib, time; pathlib.Path({str(marker)!r}).write_text('running'); time.sleep(5)\n",
        encoding="utf-8",
    )
    job = ActiveJob(_manifest(memory_budget_mb=16), [sys.executable, str(script)], cwd=tmp_path)
    with pytest.raises(JobExecutionError, match="JOB_MEMORY_GUARD_UNAVAILABLE"):
        job.start()
    assert job.process is None or job.process.poll() is not None
    assert not marker.exists(), "failed Job Object assignment let the worker run"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Job Object startup contract")
def test_windows_job_object_is_assigned_before_worker_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import scan2cad_recovery.job_objects as objects

    marker = tmp_path / "worker-ran.txt"

    class TrackingGuard:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def assign_process(self, process: subprocess.Popen[Any]) -> bool:
            assert process.poll() is None
            deadline = time.monotonic() + 0.5
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not marker.exists(), "worker payload ran before Job Object assignment"
            return True

        def close(self) -> None:
            pass

    monkeypatch.setattr(objects, "JobObjectGuard", TrackingGuard)
    script = tmp_path / "mark_started.py"
    script.write_text(
        f"import pathlib, time; pathlib.Path({str(marker)!r}).write_text('running'); time.sleep(30)\n",
        encoding="utf-8",
    )
    job = ActiveJob(_manifest(memory_budget_mb=16), [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    try:
        deadline = time.monotonic() + 3.0
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists(), "assigned worker did not resume"
    finally:
        if job.process and job.process.poll() is None:
            job.cancel()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process-tree contract")
def test_cancel_without_memory_budget_stops_worker_descendants(tmp_path: Path) -> None:
    marker = tmp_path / "descendant-ran.txt"
    pid_file = tmp_path / "descendant.pid"
    child_code = (
        "import pathlib, time; time.sleep(1.0); "
        f"pathlib.Path({str(marker)!r}).write_text('alive', encoding='utf-8')"
    )
    script = tmp_path / "parent.py"
    script.write_text(
        "import subprocess, sys, time\n"
        f"child = subprocess.Popen([sys.executable, '-c', {child_code!r}])\n"
        f"open({str(pid_file)!r}, 'w', encoding='ascii').write(str(child.pid))\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    job = ActiveJob(_manifest(memory_budget_mb=0), [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    deadline = time.monotonic() + 3.0
    try:
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert pid_file.exists(), "worker did not start its descendant"
        job.cancel()
        time.sleep(1.5)
        assert not marker.exists(), "cancel left a worker descendant running"
    finally:
        if job.process and job.process.poll() is None:
            job.cancel()


def test_noisy_llm_worker_streams_heartbeat_and_cancels_cleanly(tmp_path: Path) -> None:
    script = tmp_path / "noisy_llm.py"
    script.write_text(
        "import json, sys, time\n"
        "print(json.dumps({'type': 'HEARTBEAT', 'job_id': 'job-test'}), flush=True)\n"
        "for _ in range(10000): print('x' * 128, file=sys.stderr)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    job = ActiveJob(_manifest(), [sys.executable, str(script)], cwd=tmp_path)
    job.start()
    observed: list[dict[str, Any]] = []
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not any(
        event.get("type") == "HEARTBEAT" for event in observed
    ):
        observed.extend(job.poll_events())
        time.sleep(0.01)

    try:
        assert any(event.get("type") == "HEARTBEAT" for event in observed)
        assert job.status == "RUNNING"
        assert job.process and job.process.poll() is None
        assert len(job._stderr_text()) <= job._max_stderr_chars
    finally:
        job.cancel()

    assert job.status == "CANCELLED"
    assert job.process and job.process.poll() is not None
