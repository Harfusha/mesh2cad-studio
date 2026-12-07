"""Backend registry, capability probing, GPU scheduler lease, and measured memory execution (F-020, F-021, F-025, F-066)."""

from __future__ import annotations

import contextlib
import logging
import math
import os
import time
import threading
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from ..contracts import (
    BackendResult,
    CapabilityReport,
    ReconstructionRequest,
    Region,
    ResourceEstimate,
)

logger = logging.getLogger(__name__)


def _measure_process_rss_mb() -> float:
    """Sample actual process working set (not Python allocator totals)."""
    if os.name == "nt":
        try:
            import ctypes
            import ctypes.wintypes as wt

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ]
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.argtypes = []
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wt.DWORD,
            ]
            psapi.GetProcessMemoryInfo.restype = wt.BOOL
            if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return float(counters.WorkingSetSize) / (1024.0 * 1024.0)
        except Exception:
            pass
    else:
        try:
            pages = int(Path("/proc/self/statm").read_text().split()[1])
            page_size = int(os.sysconf("SC_PAGE_SIZE"))  # type: ignore[attr-defined]
            return pages * page_size / (1024.0 * 1024.0)
        except (OSError, ValueError, IndexError, AttributeError):
            pass
    return 0.0


def _available_ram_mb() -> float | None:
    if os.name == "nt":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    *[(name, ctypes.c_uint64) for name in (
                        "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                        "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual",
                    )],
                ]
            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(status)
            kernel = ctypes.WinDLL("kernel32")
            kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
            kernel.GlobalMemoryStatusEx.restype = ctypes.c_int
            if kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
                return float(status.ullAvailPhys) / (1024.0 * 1024.0)
        except Exception:
            pass
    else:
        try:
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return float(line.split()[1]) / 1024.0
        except (OSError, ValueError, IndexError):
            pass
    return None


def _automatic_ram_budget_mb() -> float:
    available = _available_ram_mb()
    if available is None:
        return 2048.0
    return max(0.0, min(available * 0.8, available - 512.0))


def _automatic_vram_budget_mb() -> float:
    from ...gpu_scheduler import GPUScheduler, MAX_SHARED_VRAM_POOL_MB
    from ...model_manager import VramBudget

    if not GPUScheduler.is_gpu_available():
        return 0.0
    try:
        budget = VramBudget.query_hardware()
        return float(max(0, min(MAX_SHARED_VRAM_POOL_MB, budget.usable_budget_mb - budget.current_used_mb)))
    except Exception:
        return 0.0


class _RssSampler:
    """Bounded process RSS sampling during native and Python execution."""
    def __init__(self) -> None:
        self.before = _measure_process_rss_mb()
        self.peak = self.before
        self.after = self.before
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._sample, name="scan2cad-rss", daemon=True)

    def _sample(self) -> None:
        while not self.stop_event.wait(0.05):
            self.peak = max(self.peak, _measure_process_rss_mb())

    def __enter__(self) -> _RssSampler:
        self.thread.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self.stop_event.set()
        self.thread.join(timeout=0.25)
        self.after = _measure_process_rss_mb()
        self.peak = max(self.peak, self.after)


@runtime_checkable
class ReconstructionBackend(Protocol):
    """Protocol that all reconstruction backends must satisfy."""

    def probe(self) -> CapabilityReport: ...
    def applicable(self, request: ReconstructionRequest, region: Region) -> bool: ...
    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate: ...
    def execute(self, request: ReconstructionRequest) -> BackendResult: ...


class BackendRegistry:
    """Central registry and execution manager integrating GPUScheduler & input validation."""

    def __init__(
        self, vram_limit_mb: float | None = None, ram_limit_mb: float | None = None
    ) -> None:
        for limit in (vram_limit_mb, ram_limit_mb):
            if limit is not None and (not math.isfinite(limit) or limit < 0):
                raise ValueError("INVALID_RECONSTRUCTION_RESOURCE_LIMIT")
        self.vram_limit_mb = vram_limit_mb
        self.ram_limit_mb = ram_limit_mb
        self._backends: dict[str, ReconstructionBackend] = {}
        self._capabilities: dict[str, CapabilityReport] = {}

    def register(self, backend: ReconstructionBackend) -> None:
        """Safely probe and register a backend; ImportError/runtime probe failures become UNAVAILABLE (F-021)."""
        try:
            report = backend.probe()
        except Exception as exc:
            bid = getattr(backend, "backend_id", type(backend).__name__)
            report = CapabilityReport(
                backend_id=bid,
                available=False,
                version="0.0.0",
                description=f"Probe raised {type(exc).__name__}",
                supported_representations=[],
                supported_evidence_kinds=[],
                reason_unavailable=f"PROBE_ERROR: {exc}",
            )
        self._backends[report.backend_id] = backend
        self._capabilities[report.backend_id] = report
        logger.info(
            "Registered backend %s (available: %s)", report.backend_id, report.available
        )

    def get_backend(self, backend_id: str) -> ReconstructionBackend | None:
        return self._backends.get(backend_id)

    def list_capabilities(self) -> list[CapabilityReport]:
        return list(self._capabilities.values())

    def available_backend_ids(self) -> set[str]:
        return {bid for bid, cap in self._capabilities.items() if cap.available}

    def get_applicable_backends(
        self, request: ReconstructionRequest, region: Region
    ) -> list[str]:
        """Find available backends whose supported evidence kinds & applicability match (F-025)."""
        applicable: list[str] = []
        obs_kinds = {obs.evidence_kind for obs in request.observations}
        for backend_id, backend in self._backends.items():
            report = self._capabilities.get(backend_id)
            if not report or not report.available:
                continue
            if report.supported_evidence_kinds and not (
                obs_kinds & set(report.supported_evidence_kinds)
            ):
                continue
            try:
                if backend.applicable(request, region):
                    applicable.append(backend_id)
            except Exception as exc:
                logger.warning(
                    "Error checking applicability for %s: %s", backend_id, exc
                )
        return applicable

    def execute_backend(
        self, backend_id: str, request: ReconstructionRequest
    ) -> BackendResult:
        """Execute backend with GPUScheduler lease, evidence compatibility gate, and real peak measurement."""
        backend = self._backends.get(backend_id)
        report = self._capabilities.get(backend_id)
        if not backend or not report:
            return BackendResult(
                backend_id=backend_id,
                status="UNAVAILABLE",
                failure_code="BACKEND_NOT_FOUND",
                warnings=[f"Backend '{backend_id}' is not registered."],
            )
        if not report.available:
            return BackendResult(
                backend_id=backend_id,
                status="UNAVAILABLE",
                failure_code=report.reason_unavailable or "BACKEND_UNAVAILABLE",
                warnings=[
                    f"Backend '{backend_id}' unavailable: {report.reason_unavailable}"
                ],
            )

        # F-025: Reject calls when no observation evidence kind matches backend's declared support
        if report.supported_evidence_kinds and request.observations:
            obs_kinds = {obs.evidence_kind for obs in request.observations}
            if not (obs_kinds & set(report.supported_evidence_kinds)):
                return BackendResult(
                    backend_id=backend_id,
                    status="FAILED",
                    failure_code="UNSUPPORTED_INPUT_EVIDENCE_KIND",
                    warnings=[
                        f"Backend '{backend_id}' requires {[k.value for k in report.supported_evidence_kinds]}"
                    ],
                )

        # F-020: Enforce registry VRAM/RAM limits & integrate existing GPUScheduler lease
        from ...gpu_scheduler import GPUScheduler

        ram_limit = self.ram_limit_mb if self.ram_limit_mb is not None else _automatic_ram_budget_mb()
        vram_limit = self.vram_limit_mb if self.vram_limit_mb is not None else _automatic_vram_budget_mb()
        effective_vram_budget = min(float(request.vram_budget_mb), vram_limit)
        if not math.isfinite(effective_vram_budget) or effective_vram_budget < 0:
            return BackendResult(backend_id=backend_id, status="FAILED", failure_code="INVALID_VRAM_BUDGET")
        req_exec = ReconstructionRequest(
            request_id=request.request_id,
            observations=request.observations,
            target_regions=request.target_regions,
            profile=request.profile,
            parameters=request.parameters,
            vram_budget_mb=effective_vram_budget,
            cancellation_token=request.cancellation_token,
        )

        try:
            estimate = backend.estimate(req_exec)
        except Exception as exc:
            return BackendResult(backend_id=backend_id, status="FAILED", failure_code="RESOURCE_ESTIMATE_FAILED", warnings=[str(exc)])
        if any(not math.isfinite(value) or value < 0 for value in (estimate.estimated_ram_mb, estimate.estimated_vram_mb, estimate.estimated_duration_s)):
            return BackendResult(backend_id=backend_id, status="FAILED", failure_code="INVALID_RESOURCE_ESTIMATE")
        if estimate.estimated_ram_mb > ram_limit:
            return BackendResult(
                backend_id=backend_id,
                status="FAILED",
                failure_code="RAM_BUDGET_EXCEEDED",
                warnings=[
                    f"Required RAM {estimate.estimated_ram_mb} MB exceeds budget {ram_limit} MB."
                ],
            )
        if estimate.estimated_vram_mb > effective_vram_budget or (
            estimate.gpu_required and effective_vram_budget <= 0
        ):
            if not estimate.cpu_fallback_available:
                return BackendResult(
                    backend_id=backend_id,
                    status="FAILED",
                    failure_code="VRAM_BUDGET_EXCEEDED",
                    warnings=[
                        f"Required VRAM {estimate.estimated_vram_mb} MB exceeds budget {effective_vram_budget} MB."
                    ],
                )
            req_exec.vram_budget_mb = 0.0

        # Lease VRAM via existing scan2cad_recovery.gpu_scheduler when GPU allocation is possible
        lease_ctx: Any = GPUScheduler.cpu_scope()
        if req_exec.vram_budget_mb > 0 and estimate.estimated_vram_mb > 0:
            try:
                from ...gpu_scheduler import GPUScheduler

                lease_ctx = GPUScheduler.lease_vram(
                    max(1, math.ceil(estimate.estimated_vram_mb)),
                    client=f"adaptive:{backend_id}",
                )
            except Exception as exc:
                logger.debug(
                    "GPUScheduler lease unavailable (%s), constraining to CPU.", exc
                )
                req_exec.vram_budget_mb = 0.0
                lease_ctx = GPUScheduler.cpu_scope()

        # Sample native allocations in the actual process. CUDA counters are
        # process/device scoped, not independent per-job hardware receipts.
        sampler = _RssSampler()
        start_time = time.perf_counter()
        assigned_device = "cpu"
        measured_vram = 0.0
        measured_reserved_vram = 0.0
        try:
            with sampler, lease_ctx as assigned_device:
                if assigned_device == "cpu":
                    req_exec.vram_budget_mb = 0.0
                    if estimate.gpu_required and not estimate.cpu_fallback_available:
                        return BackendResult(
                            backend_id=backend_id, status="UNAVAILABLE",
                            failure_code="GPU_LEASE_UNAVAILABLE",
                            diagnostic_details={"scheduler_assigned_device": "cpu"},
                        )
                torch_mod = None
                if assigned_device == "cuda":
                    try:
                        import torch

                        if torch.cuda.is_available():
                            torch_mod = torch
                            torch.cuda.reset_peak_memory_stats()
                    except Exception:
                        torch_mod = None
                try:
                    # An explicitly CPU-assigned backend may call nested
                    # accelerated primitives, so propagate the CPU policy.
                    with (GPUScheduler.cpu_scope() if assigned_device == "cpu" else contextlib.nullcontext()):
                        result = backend.execute(req_exec)
                finally:
                    if torch_mod is not None:
                        try:
                            measured_vram = float(torch_mod.cuda.max_memory_allocated()) / (1024.0 * 1024.0)
                            measured_reserved_vram = float(torch_mod.cuda.max_memory_reserved()) / (1024.0 * 1024.0)
                        except Exception:
                            pass
        except Exception as exc:
            logger.exception("Backend %s execution failed: %s", backend_id, exc)
            result = BackendResult(
                backend_id=backend_id, status="FAILED", failure_code=type(exc).__name__,
                warnings=[str(exc)],
            )
        result.elapsed_seconds = time.perf_counter() - start_time
        result.peak_ram_mb = round(sampler.peak, 2)
        result.peak_vram_mb = round(measured_vram, 2)
        result.diagnostic_details = result.diagnostic_details or {}
        result.diagnostic_details.update({
            "scheduler_assigned_device": assigned_device,
            "ram_budget_mb": ram_limit,
            "vram_budget_mb": req_exec.vram_budget_mb,
            "rss_before_mb": round(sampler.before, 2),
            "rss_after_mb": round(sampler.after, 2),
            "rss_sampled_peak_mb": result.peak_ram_mb,
            "memory_measurement_scope": "PROCESS_SAMPLED",
            "cuda_peak_measurement_scope": "PROCESS_DEVICE" if assigned_device == "cuda" else "NOT_USED",
            "cuda_peak_reserved_mb": round(measured_reserved_vram, 2),
        })
        return result
