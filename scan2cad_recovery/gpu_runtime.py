"""Fail-closed CUDA availability checks for optional acceleration paths."""

from __future__ import annotations

from types import ModuleType
from typing import Protocol, cast


class _CudaRuntime(Protocol):
    def is_available(self) -> bool: ...

    def device_count(self) -> int: ...

    def synchronize(self) -> None: ...


class _Tensor(Protocol):
    def fill_(self, value: int) -> object: ...


class _TorchRuntime(Protocol):
    cuda: _CudaRuntime

    def empty(self, size: int, *, device: str) -> _Tensor: ...


def cuda_is_usable(torch_module: _TorchRuntime | ModuleType | None = None) -> bool:
    """Return true only when CUDA reports at least one visible device."""
    try:
        from .gpu_scheduler import GPUScheduler

        if GPUScheduler.is_cpu_forced() or GPUScheduler.task_backend() == "cpu":
            return False
        if torch_module is None:
            import torch

            torch_module = torch
        runtime = cast(_TorchRuntime, torch_module)
        cuda = runtime.cuda
        if not cuda.is_available() or cuda.device_count() <= 0:
            return False
        runtime.empty(1, device="cuda").fill_(1)
        cuda.synchronize()
        return True
    except Exception:
        # Missing libraries, hidden devices, and driver/probe failures use CPU.
        return False
