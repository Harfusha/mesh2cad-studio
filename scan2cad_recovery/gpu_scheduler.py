"""GPU Scheduler, admission control, and robust CPU-only fallback (S2C-432).

Prevents OOM when llama.cpp and CAD workloads execute simultaneously.
Provides graceful CPU-only execution for machines without NVIDIA GPU,
and modular hooks for DirectML/ROCm/Metal backends.
"""

from __future__ import annotations

import contextlib
import contextvars
import logging
import os
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any, Generator, Literal

DeviceBackend = Literal["cpu", "cuda", "directml", "rocm", "metal"]

_LOCK = threading.Lock()
_ACTIVE_RESERVATIONS_MB = 0
_logger = logging.getLogger(__name__)
_TASK_BACKEND: contextvars.ContextVar[DeviceBackend | None] = contextvars.ContextVar(
    "scan2cad_task_backend",
    default=None,
)


def _reservation_database() -> Path:
    root = (
        os.environ.get("LOCALAPPDATA")
        if os.name == "nt"
        else os.environ.get("XDG_STATE_HOME")
    )
    if not root and os.name != "nt":
        root = str(Path.home() / ".local" / "state")
    if not root:
        raise OSError("GPU_RESERVATION_DATA_DIR_UNAVAILABLE")
    directory = Path(root) / "Scan2CAD"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "gpu_admission.sqlite3"
    if directory.is_symlink() or path.is_symlink():
        raise OSError("GPU_RESERVATION_PATH_REPARSE_POINT")
    return path


def _process_is_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.GetExitCodeProcess.argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_ulong),
        )
        kernel32.GetExitCodeProcess.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.CloseHandle.restype = ctypes.c_int
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            exit_code = ctypes.c_ulong()
            return bool(
                kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
                and exit_code.value == 259
            )
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


MAX_SHARED_VRAM_POOL_MB: int = (
    16384  # 16 GB ceiling for coexisting CAD + Ollama workloads (§32.3, S2C-126)
)


def _shared_gpu_reservation(
    required_mb: int,
    available_mb: int,
    *,
    client: str = "scan2cad",
    max_pool_mb: int = MAX_SHARED_VRAM_POOL_MB,
    caller_pid: int | None = None,
) -> str | None:
    """Reserve shared VRAM transactionally; stale process rows only reduce capacity."""
    path = _reservation_database()
    effective_pid = os.getpid() if caller_pid is None else caller_pid
    with sqlite3.connect(path, timeout=10) as connection:
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS reservations ("
            "lease_id TEXT PRIMARY KEY, pid INTEGER NOT NULL, reservation_mb INTEGER NOT NULL, client TEXT DEFAULT 'scan2cad')"
        )
        cols = [
            col[1]
            for col in connection.execute("PRAGMA table_info(reservations)").fetchall()
        ]
        if "client" not in cols:
            connection.execute(
                "ALTER TABLE reservations ADD COLUMN client TEXT DEFAULT 'scan2cad'"
            )

        rows = connection.execute(
            "SELECT lease_id, pid, reservation_mb, client FROM reservations"
        ).fetchall()
        stale = [lease_id for lease_id, pid, _, _ in rows if not _process_is_alive(pid)]
        if stale:
            connection.executemany(
                "DELETE FROM reservations WHERE lease_id=?", ((item,) for item in stale)
            )
        used_mb = sum(
            amount for lease_id, pid, amount, _ in rows if lease_id not in stale
        )
        if (available_mb - used_mb < required_mb) or (
            used_mb + required_mb > max_pool_mb
        ):
            connection.commit()
            return None
        lease_id = uuid.uuid4().hex
        connection.execute(
            "INSERT INTO reservations(lease_id,pid,reservation_mb,client) VALUES(?,?,?,?)",
            (lease_id, effective_pid, required_mb, client),
        )
        connection.commit()
        return lease_id


def get_shared_vram_status(
    max_pool_mb: int = MAX_SHARED_VRAM_POOL_MB,
) -> dict[str, Any]:
    """Query active multi-process VRAM reservations across Scan2CAD and Ollama."""
    path = _reservation_database()
    with sqlite3.connect(path, timeout=10) as connection:
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS reservations ("
            "lease_id TEXT PRIMARY KEY, pid INTEGER NOT NULL, reservation_mb INTEGER NOT NULL, client TEXT DEFAULT 'scan2cad')"
        )
        cols = [
            col[1]
            for col in connection.execute("PRAGMA table_info(reservations)").fetchall()
        ]
        if "client" not in cols:
            connection.execute(
                "ALTER TABLE reservations ADD COLUMN client TEXT DEFAULT 'scan2cad'"
            )
        rows = connection.execute(
            "SELECT lease_id, pid, reservation_mb, client FROM reservations"
        ).fetchall()
        stale = [lease_id for lease_id, pid, _, _ in rows if not _process_is_alive(pid)]
        active = [
            (lid, pid, amt, cli) for lid, pid, amt, cli in rows if lid not in stale
        ]
        used_mb = sum(amt for _, _, amt, _ in active)
        clients: dict[str, int] = {}
        for _, _, amt, cli in active:
            client_name = cli or "scan2cad"
            clients[client_name] = clients.get(client_name, 0) + amt
        return {
            "total_pool_mb": max_pool_mb,
            "allocated_mb": used_mb,
            "available_pool_mb": max(0, max_pool_mb - used_mb),
            "reservations_count": len(active),
            "client_usage_mb": clients,
        }


def _release_shared_gpu_reservation(lease_id: str) -> None:
    path = _reservation_database()
    with sqlite3.connect(path, timeout=10) as connection:
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM reservations WHERE lease_id=?", (lease_id,))
        connection.commit()


class GPUScheduler:
    """Admission controller for GPU point-cloud and CAD tasks."""

    def __init__(self, default_reservation_mb: int = 1024):
        self.default_reservation_mb = default_reservation_mb

    @staticmethod
    def task_backend() -> DeviceBackend | None:
        """Backend admitted for the current async/thread-local task, if leased."""
        return _TASK_BACKEND.get()

    @staticmethod
    def is_cpu_forced() -> bool:
        """Check if CPU-only mode is forced via environment."""
        val = os.environ.get("SCAN2CAD_FORCE_CPU", "").strip().lower()
        return val in ("1", "true", "yes", "on")

    @classmethod
    def is_gpu_available(cls) -> bool:
        """Return True only if GPU is physically available and not administratively disabled."""
        if cls.is_cpu_forced():
            return False
        try:
            import torch

            return bool(torch.cuda.is_available())
        except ImportError:
            return False

    @classmethod
    def detect_available_backends(cls) -> list[DeviceBackend]:
        """Detect all hardware backends supported on this machine."""
        backends: list[DeviceBackend] = ["cpu"]
        try:
            import torch

            if torch.cuda.is_available() and not cls.is_cpu_forced():
                backends.append("cuda")
            if (
                hasattr(torch, "backends")
                and hasattr(torch.backends, "mps")
                and torch.backends.mps.is_available()
            ):
                backends.append("metal")
        except ImportError:
            pass
        return backends

    @classmethod
    def active_backend(cls) -> DeviceBackend:
        """Return optimal execution backend under current admission policies."""
        if cls.is_cpu_forced():
            return "cpu"
        backends = cls.detect_available_backends()
        if "cuda" in backends:
            return "cuda"
        if "metal" in backends:
            return "metal"
        return "cpu"

    @staticmethod
    def validate_reservation_mb(required_vram_mb: int) -> None:
        if type(required_vram_mb) is not int or not (
            1 <= required_vram_mb <= 1_048_576
        ):
            raise ValueError("INVALID_VRAM_RESERVATION")

    @classmethod
    def admit_task(
        cls,
        task_type: str,
        required_vram_mb: int = 1024,
    ) -> tuple[bool, DeviceBackend, str]:
        """Advisory preview, *not* a reservation. Call lease_vram() to reserve."""
        cls.validate_reservation_mb(required_vram_mb)
        if cls.is_cpu_forced():
            return True, "cpu", "FORCE_CPU_REQUESTED"

        if not cls.is_gpu_available():
            return True, "cpu", "GPU_UNAVAILABLE_FALLBACK_CPU"

        try:
            from .model_manager import VramBudget

            budget = VramBudget.query_hardware()
            with _LOCK:
                available_headroom = budget.usable_budget_mb - (
                    budget.current_used_mb + _ACTIVE_RESERVATIONS_MB
                )
            if available_headroom < required_vram_mb:
                return (
                    True,
                    "cpu",
                    f"VRAM_HEADROOM_INSUFFICIENT ({available_headroom}MB < {required_vram_mb}MB); admitted on CPU",
                )
            return True, "cuda", f"ADMITTED_GPU ({available_headroom}MB headroom)"
        except Exception as exc:
            return True, "cpu", f"SCHEDULER_PROBE_ERROR ({exc}); admitted on CPU"

    @classmethod
    @contextlib.contextmanager
    def lease_vram(
        cls,
        required_vram_mb: int = 1024,
        *,
        client: str = "scan2cad",
        max_pool_mb: int = MAX_SHARED_VRAM_POOL_MB,
    ) -> Generator[DeviceBackend, None, None]:
        """Reserve atomically across Scan2CAD processes; external GPU users are advisory.

        A SQLite write transaction serializes capacity decisions and survives abrupt
        process exit; stale rows are removed when their owning process is gone.
        """
        # shortcut: PID reuse can retain a stale lease and force CPU; add process start identity if observed.
        global _ACTIVE_RESERVATIONS_MB
        cls.validate_reservation_mb(required_vram_mb)
        backend: DeviceBackend = "cpu"
        available = None
        if cls.is_gpu_available():
            try:
                from .model_manager import VramBudget

                budget = VramBudget.query_hardware()
                available = max(
                    0, int(budget.usable_budget_mb) - int(budget.current_used_mb)
                )
            except Exception as exc:
                _logger.warning("GPU admission probe failed; using CPU: %s", exc)
        with _LOCK:
            if not cls.is_cpu_forced() and available is not None:
                try:
                    lease_id = _shared_gpu_reservation(
                        required_vram_mb,
                        available,
                        client=client,
                        max_pool_mb=max_pool_mb,
                    )
                except (OSError, sqlite3.Error) as exc:
                    lease_id = None
                    _logger.warning("GPU shared admission failed; using CPU: %s", exc)
                if lease_id is not None:
                    _ACTIVE_RESERVATIONS_MB += required_vram_mb
                    backend = "cuda"
                else:
                    lease_id = None
            else:
                lease_id = None
        token = _TASK_BACKEND.set(backend)
        try:
            yield backend
        finally:
            _TASK_BACKEND.reset(token)
            if backend == "cuda":
                with _LOCK:
                    _ACTIVE_RESERVATIONS_MB -= required_vram_mb
                    if _ACTIVE_RESERVATIONS_MB < 0:
                        raise RuntimeError("GPU_RESERVATION_ACCOUNTING_UNDERFLOW")
                    if lease_id is not None:
                        try:
                            _release_shared_gpu_reservation(lease_id)
                        except (OSError, sqlite3.Error) as exc:
                            _logger.error(
                                "GPU shared reservation release failed: %s", exc
                            )

    @classmethod
    @contextlib.contextmanager
    def lease_vram_for_ollama(
        cls,
        model_name: str,
        required_vram_mb: int = 4096,
        *,
        max_pool_mb: int = MAX_SHARED_VRAM_POOL_MB,
        external_pid: int | None = None,
    ) -> Generator[bool, None, None]:
        """Reserve VRAM atomically for external Ollama inference within 16 GB pool (§32.3, S2C-126).

        Yields True if reservation was granted on GPU; False if pool is exhausted and Ollama must run on CPU.
        """
        cls.validate_reservation_mb(required_vram_mb)
        available = None
        if cls.is_gpu_available():
            try:
                from .model_manager import VramBudget

                budget = VramBudget.query_hardware()
                available = max(
                    0, int(budget.usable_budget_mb) - int(budget.current_used_mb)
                )
            except Exception as exc:
                _logger.warning(
                    "GPU admission probe failed for Ollama; using CPU: %s", exc
                )
        lease_id = None
        with _LOCK:
            if not cls.is_cpu_forced() and available is not None:
                try:
                    lease_id = _shared_gpu_reservation(
                        required_vram_mb,
                        available,
                        client=f"ollama:{model_name}",
                        max_pool_mb=max_pool_mb,
                        caller_pid=external_pid,
                    )
                except (OSError, sqlite3.Error) as exc:
                    _logger.warning(
                        "Shared VRAM reservation for Ollama failed: %s", exc
                    )
        admitted = lease_id is not None
        try:
            yield admitted
        finally:
            if lease_id is not None:
                with _LOCK:
                    try:
                        _release_shared_gpu_reservation(lease_id)
                    except (OSError, sqlite3.Error) as exc:
                        _logger.error("Releasing Ollama VRAM lease failed: %s", exc)


def execute_with_scheduler(
    fn,
    *args,
    task_type: str = "cad_task",
    required_vram_mb: int = 1024,
    **kwargs,
):
    """Run callable under GPU scheduler admission, falling back to CPU gracefully."""
    with GPUScheduler.lease_vram(required_vram_mb) as backend:
        return fn(*args, backend=backend, **kwargs)
