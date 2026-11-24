"""Backend registry, capability probing, and execution coordinator conforming to §3 A-03."""
from __future__ import annotations

import logging
import time
from typing import Any, Protocol, runtime_checkable
import numpy as np

from ..contracts import (
    BackendResult,
    CapabilityReport,
    ReconstructionRequest,
    Region,
    ResourceEstimate,
    TargetProfile,
)

logger = logging.getLogger(__name__)


@runtime_checkable
class ReconstructionBackend(Protocol):
    """Protocol that all reconstruction backends must satisfy."""

    def probe(self) -> CapabilityReport:
        """Report runtime capabilities, dependencies, and readiness."""
        ...

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        """Determine if this backend can handle the given region and request context."""
        ...

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        """Estimate execution duration, RAM, and VRAM requirements."""
        ...

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        """Execute the reconstruction algorithm and produce candidates or evidence."""
        ...


class BackendRegistry:
    """Central registry and execution manager for all adaptive reconstruction backends."""

    def __init__(self, vram_limit_mb: float = 14000.0, ram_limit_mb: float = 14000.0) -> None:
        self.vram_limit_mb = vram_limit_mb
        self.ram_limit_mb = ram_limit_mb
        self._backends: dict[str, ReconstructionBackend] = {}
        self._capabilities: dict[str, CapabilityReport] = {}

    def register(self, backend: ReconstructionBackend) -> None:
        """Register a backend and probe its capabilities."""
        report = backend.probe()
        self._backends[report.backend_id] = backend
        self._capabilities[report.backend_id] = report
        logger.info("Registered backend %s (available: %s)", report.backend_id, report.available)

    def get_backend(self, backend_id: str) -> ReconstructionBackend | None:
        """Retrieve a registered backend by ID."""
        return self._backends.get(backend_id)

    def list_capabilities(self) -> list[CapabilityReport]:
        """List capability reports of all registered backends."""
        return list(self._capabilities.values())

    def get_applicable_backends(self, request: ReconstructionRequest, region: Region) -> list[str]:
        """Find all available backends applicable to the specified region."""
        applicable: list[str] = []
        for backend_id, backend in self._backends.items():
            report = self._capabilities.get(backend_id)
            if report and report.available:
                try:
                    if backend.applicable(request, region):
                        applicable.append(backend_id)
                except Exception as exc:
                    logger.warning("Error checking applicability for %s: %s", backend_id, exc)
        return applicable

    def execute_backend(self, backend_id: str, request: ReconstructionRequest) -> BackendResult:
        """Safely execute a backend with resource checking, error boundary, and telemetry."""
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
                warnings=[f"Backend '{backend_id}' cannot run: {report.reason_unavailable}"],
            )

        # Resource estimation check
        estimate = backend.estimate(request)
        if estimate.gpu_required and estimate.estimated_vram_mb > self.vram_limit_mb:
            if not estimate.cpu_fallback_available:
                return BackendResult(
                    backend_id=backend_id,
                    status="FAILED",
                    failure_code="VRAM_BUDGET_EXCEEDED",
                    warnings=[f"Required VRAM {estimate.estimated_vram_mb} MB exceeds budget {self.vram_limit_mb} MB."],
                )

        start_time = time.perf_counter()
        try:
            result = backend.execute(request)
            elapsed = time.perf_counter() - start_time
            result.elapsed_seconds = elapsed
            return result
        except Exception as exc:
            elapsed = time.perf_counter() - start_time
            logger.exception("Backend %s execution failed: %s", backend_id, exc)
            return BackendResult(
                backend_id=backend_id,
                status="FAILED",
                failure_code=type(exc).__name__,
                elapsed_seconds=elapsed,
                warnings=[str(exc)],
            )
