"""Fail-closed CUDA availability checks for optional acceleration paths."""

from __future__ import annotations


def cuda_is_usable(torch_module=None) -> bool:
    """Return true only when CUDA reports at least one visible device."""
    try:
        from .gpu_scheduler import GPUScheduler

        if GPUScheduler.is_cpu_forced() or GPUScheduler.task_backend() == "cpu":
            return False
        if torch_module is None:
            import torch

            torch_module = torch
        cuda = torch_module.cuda
        if not cuda.is_available() or cuda.device_count() <= 0:
            return False
        torch_module.empty(1, device="cuda").fill_(1)
        cuda.synchronize()
        return True
    except Exception:
        # Missing libraries, hidden devices, and driver/probe failures use CPU.
        return False
