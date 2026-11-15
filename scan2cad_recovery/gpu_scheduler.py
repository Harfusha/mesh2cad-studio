"""GPU Scheduler, admission control, and robust CPU-only fallback (S2C-432).

Prevents OOM when llama.cpp and CAD workloads execute simultaneously.
Provides graceful CPU-only execution for machines without NVIDIA GPU,
and modular hooks for DirectML/ROCm/Metal backends.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import threading
from typing import Generator, Literal

DeviceBackend = Literal["cpu", "cuda", "directml", "rocm", "metal"]

_LOCK = threading.Lock()
_ACTIVE_RESERVATIONS_MB = 0
_TASK_BACKEND: contextvars.ContextVar[DeviceBackend | None] = contextvars.ContextVar(
    "scan2cad_task_backend", default=None,
)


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
            if hasattr(torch, "backends") and hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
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
        if type(required_vram_mb) is not int or not (1 <= required_vram_mb <= 1_048_576):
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
                available_headroom = budget.usable_budget_mb - (budget.current_used_mb + _ACTIVE_RESERVATIONS_MB)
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
    def lease_vram(cls, required_vram_mb: int = 1024) -> Generator[DeviceBackend, None, None]:
        """Reserve atomically within this process; external GPU users are advisory.

        The capacity probe is performed outside the lock. The reservation decision
        and increment share one critical section, preventing local oversubscription.
        This is deliberately NOT described as cross-process or OS-hard enforcement.
        """
        global _ACTIVE_RESERVATIONS_MB
        cls.validate_reservation_mb(required_vram_mb)
        backend: DeviceBackend = "cpu"
        available = 0
        if cls.is_gpu_available():
            try:
                from .model_manager import VramBudget
                budget = VramBudget.query_hardware()
                available = max(0, int(budget.usable_budget_mb) - int(budget.current_used_mb))
            except Exception:
                available = 0
        with _LOCK:
            if not cls.is_cpu_forced() and available - _ACTIVE_RESERVATIONS_MB >= required_vram_mb:
                _ACTIVE_RESERVATIONS_MB += required_vram_mb
                backend = "cuda"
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
