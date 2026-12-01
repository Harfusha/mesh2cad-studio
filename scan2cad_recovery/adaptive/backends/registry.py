"""Backend registry, capability probing, GPU scheduler lease, and measured memory execution (F-020, F-021, F-025, F-066)."""

from __future__ import annotations

import contextlib
import logging
import math
import os
import time
import tracemalloc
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
    """Measure real process working set / RSS in MB (F-066)."""
    if os.name == "nt":
        try:
            import ctypes
            import ctypes.wintypes as wt

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wt.DWORD),
                    ("PageFaultCount", wt.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            hproc = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(
                hproc, ctypes.byref(counters), counters.cb
            ):
                return float(counters.WorkingSetSize) / (1024.0 * 1024.0)
        except Exception:
            pass
    return 0.0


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
        self, vram_limit_mb: float = 14000.0, ram_limit_mb: float = 14000.0
    ) -> None:
        self.vram_limit_mb = float(vram_limit_mb)
        self.ram_limit_mb = float(ram_limit_mb)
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
        effective_vram_budget = min(float(request.vram_budget_mb), self.vram_limit_mb)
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

        estimate = backend.estimate(req_exec)
        if estimate.estimated_ram_mb > self.ram_limit_mb:
            return BackendResult(
                backend_id=backend_id,
                status="FAILED",
                failure_code="RAM_BUDGET_EXCEEDED",
                warnings=[
                    f"Required RAM {estimate.estimated_ram_mb} MB exceeds budget {self.ram_limit_mb} MB."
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
        lease_ctx: Any = contextlib.nullcontext("cpu")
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
                lease_ctx = contextlib.nullcontext("cpu")

        # F-066: Measure actual RAM delta + peak VRAM allocation around execution
        rss_before = _measure_process_rss_mb()
        was_tracing = tracemalloc.is_tracing()
        if not was_tracing:
            tracemalloc.start()
        torch_mod = None
        vram_before = 0.0
        try:
            import torch

            if torch.cuda.is_available() and req_exec.vram_budget_mb > 0:
                torch_mod = torch
                torch.cuda.reset_peak_memory_stats()
                vram_before = float(torch.cuda.memory_allocated() / (1024.0 * 1024.0))
        except Exception:
            pass

        start_time = time.perf_counter()
        try:
            with lease_ctx as assigned_device:
                if assigned_device == "cpu":
                    req_exec.vram_budget_mb = 0.0
                    if estimate.gpu_required and not estimate.cpu_fallback_available:
                        return BackendResult(
                            backend_id=backend_id,
                            status="UNAVAILABLE",
                            failure_code="GPU_LEASE_UNAVAILABLE",
                            diagnostic_details={"scheduler_assigned_device": "cpu"},
                        )
                result = backend.execute(req_exec)
            elapsed = time.perf_counter() - start_time
            result.elapsed_seconds = elapsed
            if result.diagnostic_details is None:
                result.diagnostic_details = {}
            result.diagnostic_details["scheduler_assigned_device"] = (
                assigned_device or ("cuda" if req_exec.vram_budget_mb > 0 else "cpu")
            )
        except Exception as exc:
            elapsed = time.perf_counter() - start_time
            logger.exception("Backend %s execution failed: %s", backend_id, exc)
            result = BackendResult(
                backend_id=backend_id,
                status="FAILED",
                failure_code=type(exc).__name__,
                elapsed_seconds=elapsed,
                warnings=[str(exc)],
            )
        finally:
            _, peak_alloc_bytes = tracemalloc.get_traced_memory()
            if not was_tracing:
                tracemalloc.stop()
            rss_after = _measure_process_rss_mb()
            measured_ram = max(
                float(peak_alloc_bytes) / (1024.0 * 1024.0),
                max(0.0, rss_after - rss_before),
                rss_after,
            )
            measured_vram = 0.0
            if torch_mod is not None:
                try:
                    peak_b = float(
                        torch_mod.cuda.max_memory_allocated() / (1024.0 * 1024.0)
                    )
                    measured_vram = max(0.0, peak_b - vram_before)
                except Exception:
                    pass

        result.peak_ram_mb = round(measured_ram, 2)
        result.peak_vram_mb = round(measured_vram, 2)
        return result
