"""Worker protocol and bounded process runner conforming to Master Spec v10.0 §29.

Provides manifest validation, JSONL streaming events (STARTED, PROGRESS,
HEARTBEAT, SUCCEEDED, FAILED, CANCELLED), execution limits, and cancellation.
"""

from __future__ import annotations
import json, os, subprocess, sys, time, signal, threading, queue, ctypes
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, BinaryIO, Callable, Literal, TYPE_CHECKING
import tempfile

if TYPE_CHECKING:
    from scan2cad_recovery.job_objects import JobObjectGuard

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def _default_cpu_threads() -> int:
    return min(4, max(1, os.cpu_count() or 1))


class JobClass(str, Enum):
    SAFE = "safe"
    CPU = "cpu"
    GPU = "gpu"


@dataclass(frozen=True)
class WorkerCapabilityProfile:
    name: str
    process_tree_isolated: bool
    memory_limit_enforced: bool
    cpu_thread_limit_enforced: bool = False
    library_thread_hint: bool = True
    os_cpu_quota_enforced: bool = False
    affinity_enforced: bool = False
    hard_memory_limit: bool = False
    job_tree_guard: bool = False
    cpu_thread_limit_mode: Literal["HARD_ENFORCED", "SOFT_HINT_ONLY", "UNSUPPORTED"] = (
        "SOFT_HINT_ONLY"
    )


def worker_capability_profile(
    platform_name: str | None = None,
) -> WorkerCapabilityProfile:
    """Report guarantees provided by the worker runner on this platform (§29, S2C-310)."""
    platform_name = platform_name or sys.platform
    if platform_name == "win32":
        return WorkerCapabilityProfile(
            name="windows-job-object",
            process_tree_isolated=True,
            memory_limit_enforced=True,
            cpu_thread_limit_enforced=False,
            library_thread_hint=True,
            os_cpu_quota_enforced=False,
            affinity_enforced=False,
            hard_memory_limit=True,
            job_tree_guard=True,
            cpu_thread_limit_mode="SOFT_HINT_ONLY",
        )
    if platform_name.startswith(("linux", "darwin", "freebsd")):
        return WorkerCapabilityProfile(
            name="posix-process-group",
            process_tree_isolated=True,
            memory_limit_enforced=False,
            cpu_thread_limit_enforced=False,
            library_thread_hint=True,
            os_cpu_quota_enforced=False,
            affinity_enforced=False,
            hard_memory_limit=False,
            job_tree_guard=True,
            cpu_thread_limit_mode="SOFT_HINT_ONLY",
        )
    return WorkerCapabilityProfile(
        name="unsupported",
        process_tree_isolated=False,
        memory_limit_enforced=False,
        cpu_thread_limit_enforced=False,
        library_thread_hint=False,
        os_cpu_quota_enforced=False,
        affinity_enforced=False,
        hard_memory_limit=False,
        job_tree_guard=False,
        cpu_thread_limit_mode="UNSUPPORTED",
    )


@dataclass(frozen=True)
class JobResourcePolicy:
    timeout_seconds: int
    memory_budget_mb: int
    cpu_threads: int
    requires_gpu: bool
    max_concurrent_jobs: int


def _job_resource_policy(job_class: JobClass) -> JobResourcePolicy:
    if job_class is JobClass.SAFE:
        return JobResourcePolicy(120, 0, _default_cpu_threads(), False, 1)
    if job_class is JobClass.CPU:
        return JobResourcePolicy(120, 4096, _default_cpu_threads(), False, 2)
    if job_class is JobClass.GPU:
        return JobResourcePolicy(
            120, 4096, min(2, max(1, os.cpu_count() or 1)), True, 1
        )
    raise ValueError("JOB_CLASS_INVALID")


class _JobClassAdmission:
    def __init__(self, handle: BinaryIO) -> None:
        self._handle = handle
        self._released = False

    @classmethod
    def acquire(cls, job_class: JobClass) -> _JobClassAdmission:
        policy = _job_resource_policy(job_class)
        lock_dir = Path(tempfile.gettempdir()) / "scan2cad-worker-admission-v1"
        lock_dir.mkdir(parents=True, exist_ok=True)
        for slot in range(policy.max_concurrent_jobs):
            handle = (lock_dir / f"{job_class.value}-{slot}.lock").open("a+b")
            try:
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(  # type: ignore[attr-defined]  # POSIX-only
                        handle.fileno(),
                        fcntl.LOCK_EX | fcntl.LOCK_NB,  # type: ignore[attr-defined]
                    )
                return cls(handle)
            except OSError:
                handle.close()
        raise JobExecutionError(
            "JOB_RESOURCE_CLASS_CONCURRENCY_EXCEEDED", exit_code=125
        )

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            self._handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(  # type: ignore[attr-defined]  # POSIX-only
                    self._handle.fileno(), fcntl.LOCK_UN  # type: ignore[attr-defined]
                )
        finally:
            self._handle.close()


@dataclass
class JobLimits:
    timeout_seconds: int = 120
    memory_budget_mb: int = 4096
    cpu_threads: int = field(default_factory=_default_cpu_threads)
    can_cancel: bool = True
    requires_gpu: bool = False

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        if (
            type(self.timeout_seconds) is not int
            or not 1 <= self.timeout_seconds <= threading.TIMEOUT_MAX
        ):
            raise ValueError("JOB_TIMEOUT_LIMIT_INVALID")
        if type(
            self.memory_budget_mb
        ) is not int or not 0 <= self.memory_budget_mb <= sys.maxsize // (1024 * 1024):
            raise ValueError("JOB_MEMORY_LIMIT_INVALID")
        cpu_limit = max(1, os.cpu_count() or 1)
        if type(self.cpu_threads) is not int or not 1 <= self.cpu_threads <= cpu_limit:
            raise ValueError("JOB_CPU_THREAD_LIMIT_INVALID")
        if type(self.can_cancel) is not bool or type(self.requires_gpu) is not bool:
            raise ValueError("JOB_FLAG_LIMIT_INVALID")


@dataclass
class JobManifest:
    job_id: str
    project_id: str
    project_revision: int
    tool: str
    tool_version: str = "1.0.0"
    input_artifact_ids: list[str] = field(default_factory=list)
    parameters: dict[str, Any] = field(default_factory=dict)
    limits: JobLimits = field(default_factory=JobLimits)
    output_directory: str = ""
    job_class: JobClass = JobClass.CPU

    def validate_resource_policy(self) -> None:
        try:
            job_class = JobClass(self.job_class)
        except (TypeError, ValueError) as exc:
            raise ValueError("JOB_CLASS_INVALID") from exc
        self.job_class = job_class
        self.limits.validate()
        policy = _job_resource_policy(job_class)
        if (
            self.limits.timeout_seconds > policy.timeout_seconds
            or self.limits.memory_budget_mb > policy.memory_budget_mb
            or (job_class is not JobClass.SAFE and self.limits.memory_budget_mb == 0)
            or self.limits.cpu_threads > policy.cpu_threads
            or self.limits.requires_gpu is not policy.requires_gpu
        ):
            raise ValueError("JOB_RESOURCE_CLASS_LIMIT_EXCEEDED")

    def to_dict(self) -> dict[str, Any]:
        self.validate_resource_policy()
        return {
            "schema_version": 1,
            "job_id": self.job_id,
            "project_id": self.project_id,
            "project_revision": self.project_revision,
            "tool": self.tool,
            "job_class": self.job_class.value,
            "tool_version": self.tool_version,
            "input_artifact_ids": self.input_artifact_ids,
            "parameters": self.parameters,
            "limits": {
                "timeout_seconds": self.limits.timeout_seconds,
                "memory_budget_mb": self.limits.memory_budget_mb,
                "cpu_threads": self.limits.cpu_threads,
                "can_cancel": self.limits.can_cancel,
                "requires_gpu": self.limits.requires_gpu,
            },
            "output_directory": self.output_directory,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JobManifest:
        if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
            raise ValueError("JOB_SCHEMA_VERSION_UNSUPPORTED")
        if "job_class" not in data:
            raise ValueError("JOB_CLASS_REQUIRED")
        lim_data = data.get("limits", {})
        limits = JobLimits(
            timeout_seconds=lim_data.get("timeout_seconds", 120),
            memory_budget_mb=lim_data.get("memory_budget_mb", 4096),
            cpu_threads=lim_data.get("cpu_threads", _default_cpu_threads()),
            can_cancel=lim_data.get("can_cancel", True),
            requires_gpu=lim_data.get("requires_gpu", False),
        )
        manifest = cls(
            job_id=data["job_id"],
            project_id=data["project_id"],
            project_revision=data["project_revision"],
            tool=data["tool"],
            tool_version=data.get("tool_version", "1.0.0"),
            input_artifact_ids=data.get("input_artifact_ids", []),
            parameters=data.get("parameters", {}),
            limits=limits,
            output_directory=data.get("output_directory", ""),
            job_class=data["job_class"],
        )
        manifest.validate_resource_policy()
        return manifest


def emit_jsonl(event_type: str, **kwargs: Any) -> None:
    """Write structured JSONL line to stdout per §29.2."""
    payload = {"type": event_type, **kwargs}
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


class JobExecutionError(Exception):
    def __init__(self, message: str, exit_code: int = -1, logs: str = "") -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.logs = logs


class JobCancelledError(Exception):
    pass


def _resume_suspended_process(
    process: subprocess.Popen[str] | subprocess.Popen[bytes],
) -> None:
    class THREADENTRY32(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.c_uint32),
            ("cntUsage", ctypes.c_uint32),
            ("th32ThreadID", ctypes.c_uint32),
            ("th32OwnerProcessID", ctypes.c_uint32),
            ("tpBasePri", ctypes.c_int32),
            ("tpDeltaPri", ctypes.c_int32),
            ("dwFlags", ctypes.c_uint32),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.Thread32First.argtypes = [ctypes.c_void_p, ctypes.POINTER(THREADENTRY32)]
    kernel32.Thread32First.restype = ctypes.c_int
    kernel32.Thread32Next.argtypes = [ctypes.c_void_p, ctypes.POINTER(THREADENTRY32)]
    kernel32.Thread32Next.restype = ctypes.c_int
    kernel32.OpenThread.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.OpenThread.restype = ctypes.c_void_p
    kernel32.ResumeThread.argtypes = [ctypes.c_void_p]
    kernel32.ResumeThread.restype = ctypes.c_uint32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int

    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000004, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    try:
        entry = THREADENTRY32()
        entry.dwSize = ctypes.sizeof(entry)
        found = bool(kernel32.Thread32First(snapshot, ctypes.byref(entry)))
        while found:
            if entry.th32OwnerProcessID == process.pid:
                thread = kernel32.OpenThread(0x0002, False, entry.th32ThreadID)
                if thread:
                    try:
                        if kernel32.ResumeThread(thread) != 0xFFFFFFFF:
                            return
                        raise OSError(ctypes.get_last_error(), "ResumeThread failed")
                    finally:
                        kernel32.CloseHandle(thread)
            found = bool(kernel32.Thread32Next(snapshot, ctypes.byref(entry)))
        raise OSError("Suspended worker thread not found")
    finally:
        kernel32.CloseHandle(snapshot)


class ActiveJob:
    """Manages execution and cancellation of a bounded worker subprocess."""

    def __init__(
        self,
        manifest: JobManifest,
        cmd: list[str],
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.manifest = manifest
        self.cmd = cmd
        self.cwd = cwd or Path.cwd()
        self.env = env or {}
        self.process: subprocess.Popen[str] | None = None
        self.events: list[dict[str, Any]] = []
        self.status: str = "CREATED"
        self._cancelled: bool = False
        self.error_message: str = ""
        self.exit_code: int | None = None
        self.job_guard: JobObjectGuard | None = None
        self._admission_lease: _JobClassAdmission | None = None
        self._event_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=2048)
        self._event_lock = threading.Lock()
        self._dropped_events = 0
        self._stderr_lock = threading.Lock()
        self._stderr_chunks: deque[str] = deque()
        self._stderr_chars = 0
        self._reader_threads: list[threading.Thread] = []
        self._max_event_history = 4096
        self._max_line_chars = 65_536
        self._max_stderr_chars = 65_536

    def _record_event(self, event: dict[str, Any], enqueue: bool = True) -> None:
        with self._event_lock:
            self.events.append(event)
            if len(self.events) > self._max_event_history:
                del self.events[: len(self.events) - self._max_event_history]
        if not enqueue:
            return
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            with self._event_lock:
                self._dropped_events += 1

    def _read_stdout(self) -> None:
        stream = self.process.stdout if self.process else None
        if stream is None:
            return
        while True:
            line = stream.readline(self._max_line_chars + 1)
            if not line:
                return
            truncated = len(line) > self._max_line_chars
            if truncated and not line.endswith("\n"):
                while line and not line.endswith("\n"):
                    line = stream.readline(self._max_line_chars + 1)
            bounded = line[: self._max_line_chars].strip()
            if not bounded:
                continue
            try:
                event = json.loads(bounded)
                if isinstance(event, dict) and not truncated:
                    self._record_event(event)
                    continue
            except json.JSONDecodeError:
                pass
            self._record_event(
                {
                    "type": "WORKER_LOG",
                    "stream": "stdout",
                    "message": bounded[:4096],
                    "truncated": truncated,
                }
            )

    def _read_stderr(self) -> None:
        stream = self.process.stderr if self.process else None
        if stream is None:
            return
        while True:
            line = stream.readline(self._max_line_chars + 1)
            if not line:
                return
            if len(line) > self._max_line_chars and not line.endswith("\n"):
                while line and not line.endswith("\n"):
                    line = stream.readline(self._max_line_chars + 1)
                line = line[: self._max_line_chars] + " [line truncated]"
            with self._stderr_lock:
                self._stderr_chunks.append(line)
                self._stderr_chars += len(line)
                while (
                    self._stderr_chars > self._max_stderr_chars and self._stderr_chunks
                ):
                    excess = self._stderr_chars - self._max_stderr_chars
                    first = self._stderr_chunks[0]
                    if len(first) <= excess:
                        self._stderr_chunks.popleft()
                        self._stderr_chars -= len(first)
                    else:
                        self._stderr_chunks[0] = first[excess:]
                        self._stderr_chars -= excess

    def _stderr_text(self) -> str:
        with self._stderr_lock:
            return "".join(self._stderr_chunks)

    def _start_readers(self) -> None:
        self._reader_threads = [
            threading.Thread(
                target=self._read_stdout,
                name=f"{self.manifest.job_id}-stdout",
                daemon=True,
            ),
            threading.Thread(
                target=self._read_stderr,
                name=f"{self.manifest.job_id}-stderr",
                daemon=True,
            ),
        ]
        for thread in self._reader_threads:
            thread.start()

    def _join_readers(self, timeout: float = 2.0) -> None:
        for thread in self._reader_threads:
            thread.join(timeout=timeout)

    def _close_guard(self) -> None:
        if self.job_guard:
            self.job_guard.close()
            self.job_guard = None

    def _release_admission(self) -> None:
        if self._admission_lease:
            self._admission_lease.release()
            self._admission_lease = None

    def _terminate_tree(self, force: bool = False) -> None:
        if self.process is None:
            return
        if os.name != "nt":
            try:
                os.killpg(  # type: ignore[attr-defined]  # POSIX-only
                    self.process.pid,
                    signal.SIGKILL if force else signal.SIGTERM,  # type: ignore[attr-defined]
                )
            except ProcessLookupError:
                pass
            except OSError:
                pass
        elif self.job_guard:
            self._close_guard()
        elif self.process.poll() is None:
            # Assignment can fail after the worker has already spawned children.
            # Windows terminate/kill only affect the direct child; taskkill /T
            # is the bounded fallback for that unguarded failure path.
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5.0,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.process.poll() is None:
            try:
                if force:
                    self.process.kill()
                else:
                    self.process.terminate()
                self.process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2.0)
            except OSError:
                pass

    def start(self) -> None:
        """Start subprocess without blocking."""
        self.manifest.validate_resource_policy()
        capabilities = worker_capability_profile()
        if not capabilities.process_tree_isolated or not (
            capabilities.cpu_thread_limit_enforced or capabilities.library_thread_hint
        ):
            raise JobExecutionError(
                "JOB_PROCESS_TREE_GUARD_UNAVAILABLE",
                exit_code=125,
                logs=f"{capabilities.name} lacks required worker isolation",
            )
        if (
            self.manifest.limits.memory_budget_mb > 0
            and not capabilities.memory_limit_enforced
        ):
            raise JobExecutionError(
                "UNSUPPORTED_PLATFORM_GUARD: JOB_MEMORY_GUARD_UNAVAILABLE",
                exit_code=125,
                logs=f"{capabilities.name} cannot enforce the requested memory limit",
            )
        self._admission_lease = _JobClassAdmission.acquire(self.manifest.job_class)
        safe_env = {
            k: v
            for k, v in os.environ.items()
            if k.lower()
            in (
                "path",
                "systemroot",
                "windir",
                "tmp",
                "temp",
                "home",
                "userprofile",
                "pythonpath",
            )
        }
        safe_env.update(self.env)
        popen_options: dict[str, Any] = {}
        if os.name != "nt":
            popen_options["start_new_session"] = True
        else:
            popen_options["creationflags"] = getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            ) | getattr(subprocess, "CREATE_SUSPENDED", 0x00000004)
        thread_count = str(max(1, int(self.manifest.limits.cpu_threads)))
        for key in (
            "OMP_NUM_THREADS",
            "MKL_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
        ):
            safe_env[key] = thread_count
        try:
            self.process = subprocess.Popen(
                self.cmd,
                cwd=str(self.cwd),
                env=safe_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="replace",
                **popen_options,
            )
        except Exception:
            self._release_admission()
            raise
        if sys.platform == "win32" and self.manifest.limits:
            guard: JobObjectGuard | None = None
            memory_budget_mb = int(getattr(self.manifest.limits, "memory_budget_mb", 0))
            try:
                from scan2cad_recovery.job_objects import JobObjectGuard

                guard = JobObjectGuard(memory_budget_mb=memory_budget_mb)
                assigned = bool(guard.assign_process(self.process))
            except Exception as exc:
                assigned = False
                self.error_message = str(exc)
            if guard is None or not assigned:
                if guard:
                    guard.close()
                self._terminate_tree(force=True)
                self.process = None
                self._release_admission()
                error_kind = (
                    "JOB_MEMORY_GUARD_UNAVAILABLE"
                    if memory_budget_mb > 0
                    else "JOB_PROCESS_TREE_GUARD_UNAVAILABLE"
                )
                raise JobExecutionError(
                    error_kind, exit_code=125, logs=self.error_message
                )
            self.job_guard = guard
            try:
                _resume_suspended_process(self.process)
            except Exception as exc:
                self.error_message = str(exc)
                self.job_guard = None
                guard.close()
                self._terminate_tree(force=True)
                self.process = None
                self._release_admission()
                raise JobExecutionError(
                    "JOB_WORKER_RESUME_FAILED", exit_code=125, logs=self.error_message
                ) from exc
        self.status = "RUNNING"
        self._record_event(
            {
                "type": "STARTED",
                "job_id": self.manifest.job_id,
                "timestamp": time.time(),
            },
            enqueue=False,
        )
        self._start_readers()

    def poll_events(self) -> list[dict[str, Any]]:
        """Read any ready stdout JSONL events."""
        new_events: list[dict[str, Any]] = []
        while True:
            try:
                new_events.append(self._event_queue.get_nowait())
            except queue.Empty:
                break
        with self._event_lock:
            dropped, self._dropped_events = self._dropped_events, 0
        if dropped:
            new_events.append({"type": "EVENTS_DROPPED", "count": dropped})
        return new_events

    def cancel(self) -> None:
        """Cancel running job per §29.4 & §30."""
        if not self.manifest.limits.can_cancel:
            raise ValueError("JOB_CANNOT_BE_CANCELLED")
        self._cancelled = True
        self.status = "CANCELLED"
        self._terminate_tree(force=False)
        self._close_guard()
        self._join_readers()
        self._release_admission()
        self._record_event(
            {
                "type": "CANCELLED",
                "job_id": self.manifest.job_id,
                "timestamp": time.time(),
            },
            enqueue=False,
        )

    def wait(self, timeout: float | None = None) -> int:
        """Wait for completion with timeout."""
        if not self.process:
            raise RuntimeError("JOB_NOT_STARTED")
        to = (
            timeout
            if timeout is not None
            else float(self.manifest.limits.timeout_seconds)
        )
        try:
            try:
                self.process.wait(timeout=to)
                self.exit_code = self.process.returncode
            except subprocess.TimeoutExpired:
                self._terminate_tree(force=True)
                self.status = "FAILED_TERMINAL"
                self.error_message = f"JOB_TIMEOUT_EXCEEDED ({to}s)"
                raise JobExecutionError(
                    self.error_message, exit_code=124, logs=self._stderr_text()
                )

            if self._cancelled:
                self.status = "CANCELLED"
                raise JobCancelledError("Job was cancelled by request")

            if self.exit_code != 0:
                self.status = "FAILED_TERMINAL"
                stderr_data = self._stderr_text()
                self.error_message = (
                    f"Process exited with {self.exit_code}: {stderr_data[-300:]}"
                )
                raise JobExecutionError(
                    self.error_message, exit_code=self.exit_code, logs=stderr_data
                )

            stats: dict[str, Any] = (
                self.job_guard.query_stats() if self.job_guard else {}
            )
            self.status = "COMPLETED"
            self._record_event(
                {
                    "type": "COMPLETED",
                    "job_id": self.manifest.job_id,
                    "memory_stats": stats,
                    "timestamp": time.time(),
                },
                enqueue=False,
            )
            return self.exit_code
        finally:
            # The worker owns its descendants; do not leave helpers behind after
            # the parent exits or times out.
            self._terminate_tree(force=True)
            self._close_guard()
            self._join_readers()
            self._release_admission()
