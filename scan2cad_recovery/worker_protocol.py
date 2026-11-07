"""Worker protocol and bounded process runner conforming to Master Spec v10.0 §29.

Provides manifest validation, JSONL streaming events (STARTED, PROGRESS,
HEARTBEAT, SUCCEEDED, FAILED, CANCELLED), execution limits, and cancellation.
"""
from __future__ import annotations
import json, os, subprocess, sys, time, signal
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


@dataclass
class JobLimits:
    timeout_seconds: int = 120
    memory_budget_mb: int = 4096
    cpu_threads: int = 4
    can_cancel: bool = True
    requires_gpu: bool = False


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

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "job_id": self.job_id,
            "project_id": self.project_id,
            "project_revision": self.project_revision,
            "tool": self.tool,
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
    def from_dict(cls, data: dict) -> JobManifest:
        lim_data = data.get("limits", {})
        limits = JobLimits(
            timeout_seconds=lim_data.get("timeout_seconds", 120),
            memory_budget_mb=lim_data.get("memory_budget_mb", 4096),
            cpu_threads=lim_data.get("cpu_threads", 4),
            can_cancel=lim_data.get("can_cancel", True),
            requires_gpu=lim_data.get("requires_gpu", False),
        )
        return cls(
            job_id=data["job_id"],
            project_id=data["project_id"],
            project_revision=data["project_revision"],
            tool=data["tool"],
            tool_version=data.get("tool_version", "1.0.0"),
            input_artifact_ids=data.get("input_artifact_ids", []),
            parameters=data.get("parameters", {}),
            limits=limits,
            output_directory=data.get("output_directory", ""),
        )


def emit_jsonl(event_type: str, **kwargs):
    """Write structured JSONL line to stdout per §29.2."""
    payload = {"type": event_type, **kwargs}
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


class JobExecutionError(Exception):
    def __init__(self, message: str, exit_code: int = -1, logs: str = ""):
        super().__init__(message)
        self.exit_code = exit_code
        self.logs = logs


class JobCancelledError(Exception):
    pass


class ActiveJob:
    """Manages execution and cancellation of a bounded worker subprocess."""

    def __init__(self, manifest: JobManifest, cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None):
        self.manifest = manifest
        self.cmd = cmd
        self.cwd = cwd or Path.cwd()
        self.env = env or {}
        self.process: subprocess.Popen | None = None
        self.events: list[dict] = []
        self.status: str = "CREATED"
        self._cancelled: bool = False
        self.error_message: str = ""
        self.exit_code: int | None = None
        self.job_guard = None

    def start(self):
        """Start subprocess without blocking."""
        safe_env = {
            k: v for k, v in os.environ.items()
            if k.lower() in ("path", "systemroot", "windir", "tmp", "temp", "home", "userprofile", "pythonpath")
        }
        safe_env.update(self.env)
        self.process = subprocess.Popen(
            self.cmd,
            cwd=str(self.cwd),
            env=safe_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        if sys.platform == "win32" and self.manifest.limits and getattr(self.manifest.limits, "memory_budget_mb", 0) > 0:
            try:
                from scan2cad_recovery.job_objects import JobObjectGuard
                self.job_guard = JobObjectGuard(memory_budget_mb=self.manifest.limits.memory_budget_mb)
                self.job_guard.assign_process(self.process)
            except Exception:
                pass
        self.status = "RUNNING"
        self.events.append({"type": "STARTED", "job_id": self.manifest.job_id, "timestamp": time.time()})

    def poll_events(self) -> list[dict]:
        """Read any ready stdout JSONL events."""
        if not self.process or not self.process.stdout:
            return []
        new_events = []
        while True:
            line = self.process.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
                new_events.append(ev)
                self.events.append(ev)
            except json.JSONDecodeError:
                pass
        return new_events

    def cancel(self):
        """Cancel running job per §29.4 & §30."""
        if not self.manifest.limits.can_cancel:
            raise ValueError("JOB_CANNOT_BE_CANCELLED")
        self._cancelled = True
        self.status = "CANCELLED"
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
                try:
                    self.process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2.0)
            except OSError:
                pass
        self.events.append({"type": "CANCELLED", "job_id": self.manifest.job_id, "timestamp": time.time()})
        if self.job_guard:
            self.job_guard.close()
            self.job_guard = None

    def wait(self, timeout: float | None = None) -> int:
        """Wait for completion with timeout."""
        if not self.process:
            raise RuntimeError("JOB_NOT_STARTED")
        to = timeout if timeout is not None else float(self.manifest.limits.timeout_seconds)
        try:
            try:
                stdout_data, stderr_data = self.process.communicate(timeout=to)
                self.exit_code = self.process.returncode
            except subprocess.TimeoutExpired:
                self.process.kill()
                stdout_data, stderr_data = self.process.communicate()
                self.status = "FAILED_TERMINAL"
                self.error_message = f"JOB_TIMEOUT_EXCEEDED ({to}s)"
                raise JobExecutionError(self.error_message, exit_code=124, logs=stderr_data)

            # Parse any remaining JSONL from stdout
            for line in stdout_data.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                    self.events.append(ev)
                except json.JSONDecodeError:
                    pass

            if self._cancelled:
                self.status = "CANCELLED"
                raise JobCancelledError("Job was cancelled by request")

            if self.exit_code != 0:
                self.status = "FAILED_TERMINAL"
                self.error_message = f"Process exited with {self.exit_code}: {stderr_data[-300:]}"
                raise JobExecutionError(self.error_message, exit_code=self.exit_code, logs=stderr_data)

            stats = self.job_guard.query_stats() if self.job_guard else {}
            self.status = "COMPLETED"
            self.events.append({"type": "COMPLETED", "job_id": self.manifest.job_id, "memory_stats": stats, "timestamp": time.time()})
            return self.exit_code
        finally:
            if self.job_guard:
                self.job_guard.close()
                self.job_guard = None
