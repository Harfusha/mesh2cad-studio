"""Fast NVML VRAM query and existing fallback behavior."""

from __future__ import annotations

import ctypes
import os
from types import SimpleNamespace

import pytest

from scan2cad_recovery import model_manager

pytestmark = pytest.mark.unit


@pytest.mark.skipif(os.name != "nt", reason="NVML DLL is Windows-only")
def test_nvml_query_initializes_once_and_returns_memory_and_name(monkeypatch):
    class NvmlMemory(ctypes.Structure):
        _fields_ = [
            ("total", ctypes.c_ulonglong),
            ("free", ctypes.c_ulonglong),
            ("used", ctypes.c_ulonglong),
        ]

    class NvmlFunction:
        def __init__(self, callback):
            self.callback = callback

        def __call__(self, *args):
            return self.callback(*args)

    calls = {"init": 0}

    def set_output(pointer, value, ctype):
        ctypes.cast(pointer, ctypes.POINTER(ctype))[0] = value

    def set_name(_device, buffer, _length):
        ctypes.memmove(buffer, b"Test GPU\0", 9)
        return 0

    library = SimpleNamespace(
        nvmlInit_v2=NvmlFunction(
            lambda: calls.__setitem__("init", calls["init"] + 1) or 0
        ),
        nvmlDeviceGetCount_v2=NvmlFunction(
            lambda pointer: set_output(pointer, 1, ctypes.c_uint) or 0
        ),
        nvmlDeviceGetHandleByIndex_v2=NvmlFunction(
            lambda _index, pointer: (
                set_output(pointer, ctypes.c_void_p(1234), ctypes.c_void_p) or 0
            )
        ),
        nvmlDeviceGetMemoryInfo=NvmlFunction(
            lambda _device, pointer: _set_memory(pointer, NvmlMemory) or 0
        ),
        nvmlDeviceGetName=NvmlFunction(set_name),
    )
    monkeypatch.setattr(model_manager.ctypes, "WinDLL", lambda _name: library)
    monkeypatch.setattr(model_manager, "_nvml_initialized", False)
    monkeypatch.setattr(model_manager, "_nvml_library", None)
    monkeypatch.setattr(model_manager, "_nvml_device", None)

    assert model_manager._query_nvml_memory_mb() == (16_384, 6_144, "Test GPU")
    assert model_manager._query_nvml_memory_mb() == (16_384, 6_144, "Test GPU")
    assert calls["init"] == 1


def _set_memory(pointer, memory_type):
    memory = ctypes.cast(pointer, ctypes.POINTER(memory_type))[0]
    memory.total = 16_384 * 1024 * 1024
    memory.free = 10_240 * 1024 * 1024
    memory.used = 6_144 * 1024 * 1024


def test_vram_budget_prefers_nvml_over_spawning_nvidia_smi(monkeypatch):
    monkeypatch.setattr(
        model_manager, "_query_nvml_memory_mb", lambda: (16_384, 6_144, "Test GPU")
    )

    def reject_subprocess(*_args, **_kwargs):
        pytest.fail("NVML query should avoid launching nvidia-smi")

    monkeypatch.setattr(model_manager.subprocess, "run", reject_subprocess)
    budget = model_manager.VramBudget.query_hardware()

    assert budget.total_vram_mb == 16_384
    assert budget.current_used_mb == 6_144
    assert budget.gui_reserve_mb == 2_560
    assert budget.usable_budget_mb == 13_824
    assert budget.device_name == "Test GPU"


def test_vram_budget_keeps_nvidia_smi_fallback_when_nvml_is_unavailable(monkeypatch):
    monkeypatch.setattr(model_manager, "_query_nvml_memory_mb", lambda: None)
    monkeypatch.setattr(
        model_manager.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stdout="16384, 4096, Fallback GPU\n"
        ),
    )

    budget = model_manager.VramBudget.query_hardware()

    assert budget.total_vram_mb == 16_384
    assert budget.current_used_mb == 4_096
    assert budget.device_name == "Fallback GPU"
