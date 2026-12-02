"""Windows Job Objects process-tree and memory guard conforming to Master Spec v10.0 §29.3.

Provides OS-level process memory limits on Windows using Win32 Job Objects.
"""

from __future__ import annotations
import ctypes
import os
import signal
import sys
from typing import Any

# Windows Constants
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectExtendedLimitInformation = 9


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32_job_api() -> Any:
    """Declare HANDLE arguments and results explicitly on 64-bit Windows."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    dword = ctypes.c_uint32
    boolean = ctypes.c_int
    kernel.CreateJobObjectW.argtypes = [pointer, ctypes.c_wchar_p]
    kernel.CreateJobObjectW.restype = pointer
    kernel.SetInformationJobObject.argtypes = [pointer, ctypes.c_int, pointer, dword]
    kernel.SetInformationJobObject.restype = boolean
    kernel.OpenProcess.argtypes = [dword, boolean, dword]
    kernel.OpenProcess.restype = pointer
    kernel.AssignProcessToJobObject.argtypes = [pointer, pointer]
    kernel.AssignProcessToJobObject.restype = boolean
    kernel.CloseHandle.argtypes = [pointer]
    kernel.CloseHandle.restype = boolean
    kernel.QueryInformationJobObject.argtypes = [pointer, ctypes.c_int, pointer, dword, ctypes.POINTER(dword)]
    kernel.QueryInformationJobObject.restype = boolean
    return kernel


class JobObjectGuard:
    """Manages a Win32 Job Object or POSIX process group with enforced memory budget."""

    def __init__(self, memory_budget_mb: int = 4096) -> None:
        self.memory_budget_mb = memory_budget_mb
        self.job_handle: int | None = None
        self.is_windows = sys.platform == "win32"
        self._posix_pids: set[int] = set()
        if self.is_windows:
            self._init_job()

    def _init_job(self) -> None:
        kernel32 = _kernel32_job_api()
        handle = kernel32.CreateJobObjectW(None, None)
        self.job_handle = int(handle) if handle else None
        if not self.job_handle:
            return

        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if self.memory_budget_mb > 0:
            limit_bytes = int(self.memory_budget_mb * 1024 * 1024)
            info.BasicLimitInformation.LimitFlags |= (
                JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_JOB_MEMORY
            )
            info.ProcessMemoryLimit = limit_bytes
            info.JobMemoryLimit = limit_bytes

        success = kernel32.SetInformationJobObject(
            self.job_handle,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not success:
            kernel32.CloseHandle(self.job_handle)
            self.job_handle = None

    def assign_process(self, process_or_pid: Any) -> bool:
        """Assign subprocess or PID to this memory-bounded job object or POSIX process group."""
        if not self.is_windows:
            pid = getattr(process_or_pid, "pid", process_or_pid)
            if isinstance(pid, int) and pid > 0:
                self._posix_pids.add(pid)
                setpgid = getattr(os, "setpgid", None)
                if callable(setpgid):
                    try:
                        setpgid(pid, 0)
                    except (OSError, AttributeError):
                        pass
                return True
            return False

        if not self.job_handle:
            return False

        kernel32 = _kernel32_job_api()
        handle = None
        close_needed = False

        if hasattr(process_or_pid, "_handle") and process_or_pid._handle:
            handle = process_or_pid._handle
        elif hasattr(process_or_pid, "pid"):
            PROCESS_SET_QUOTA = 0x0100
            PROCESS_TERMINATE = 0x0001
            handle = kernel32.OpenProcess(
                PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, int(process_or_pid.pid)
            )
            close_needed = True
        elif isinstance(process_or_pid, int):
            PROCESS_SET_QUOTA = 0x0100
            PROCESS_TERMINATE = 0x0001
            handle = kernel32.OpenProcess(
                PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, process_or_pid
            )
            close_needed = True

        if not handle:
            return False

        try:
            res = kernel32.AssignProcessToJobObject(self.job_handle, handle)
            return bool(res)
        finally:
            if close_needed and handle:
                kernel32.CloseHandle(handle)

    def close(self) -> None:
        if self.is_windows and self.job_handle:
            _kernel32_job_api().CloseHandle(self.job_handle)
            self.job_handle = None
        elif not self.is_windows and self._posix_pids:
            for pid in list(self._posix_pids):
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
            self._posix_pids.clear()

    def query_stats(self) -> dict[str, Any]:
        """Query accounting and memory information for the job and all child processes (§29.3)."""
        if not self.is_windows:
            return {
                "platform": "posix",
                "active_child_pids": len(self._posix_pids),
                "memory_budget_mb": self.memory_budget_mb,
            }
        if not self.job_handle:
            return {}
        kernel32 = _kernel32_job_api()
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        success = kernel32.QueryInformationJobObject(
            self.job_handle,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        )
        if not success:
            return {}
        return {
            "peak_process_memory_bytes": int(info.PeakProcessMemoryUsed),
            "peak_job_memory_bytes": int(info.PeakJobMemoryUsed),
            "current_process_memory_limit_bytes": int(info.ProcessMemoryLimit),
            "current_job_memory_limit_bytes": int(info.JobMemoryLimit),
        }
