"""Crash-released per-workspace API process lock."""

from __future__ import annotations

import ctypes
import errno
import os
import stat
from pathlib import Path


class _Overlapped(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", ctypes.c_ulong),
        ("OffsetHigh", ctypes.c_ulong),
        ("hEvent", ctypes.c_void_p),
    ]


class WorkspaceApiLock:
    def __init__(self, workspace: Path):
        lock_path = workspace / ".scan2cad-api.lock"
        try:
            path_info = lock_path.lstat()
        except FileNotFoundError:
            path_info = None
        if path_info is not None and (
            stat.S_ISLNK(path_info.st_mode)
            or getattr(path_info, "st_file_attributes", 0) & 0x400
        ):
            raise OSError("API_WORKSPACE_LOCK_REPARSE_POINT")
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(lock_path, flags, 0o600)
        self._handle = os.fdopen(fd, "r+b")
        self._locked = False
        try:
            path_info = lock_path.lstat()
            opened_info = os.fstat(fd)
            if (
                stat.S_ISLNK(path_info.st_mode)
                or getattr(path_info, "st_file_attributes", 0) & 0x400
                or (opened_info.st_dev, opened_info.st_ino)
                != (path_info.st_dev, path_info.st_ino)
            ):
                raise OSError("API_WORKSPACE_LOCK_REPARSE_POINT")
            if os.name == "nt":
                import msvcrt

                self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                self._kernel32.LockFileEx.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                    ctypes.c_uint32,
                    ctypes.c_uint32,
                    ctypes.c_uint32,
                    ctypes.POINTER(_Overlapped),
                ]
                self._kernel32.LockFileEx.restype = ctypes.c_int
                self._kernel32.UnlockFileEx.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                    ctypes.c_uint32,
                    ctypes.c_uint32,
                    ctypes.POINTER(_Overlapped),
                ]
                self._kernel32.UnlockFileEx.restype = ctypes.c_int
                self._overlapped = _Overlapped()
                handle = msvcrt.get_osfhandle(self._handle.fileno())
                if not self._kernel32.LockFileEx(
                    handle, 0x1 | 0x2, 0, 1, 0, ctypes.byref(self._overlapped)
                ):
                    error = ctypes.get_last_error()
                    if error == 33:
                        raise BlockingIOError(errno.EAGAIN, "API_WORKSPACE_ALREADY_RUNNING")
                    raise ctypes.WinError(error)
            else:
                import fcntl

                # Windows' stdlib stubs omit POSIX-only flock attributes.
                fcntl.flock(  # type: ignore[attr-defined]
                    self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB  # type: ignore[attr-defined]
                )
            self._locked = True
        except OSError as exc:
            self._handle.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise RuntimeError("API_WORKSPACE_ALREADY_RUNNING") from exc
            raise

    def close(self) -> None:
        if self._handle.closed:
            return
        try:
            if self._locked:
                if os.name == "nt":
                    import msvcrt

                    handle = msvcrt.get_osfhandle(self._handle.fileno())
                    self._kernel32.UnlockFileEx(
                        handle, 0, 1, 0, ctypes.byref(self._overlapped)
                    )
                else:
                    import fcntl

                    fcntl.flock(  # type: ignore[attr-defined]
                        self._handle.fileno(), fcntl.LOCK_UN  # type: ignore[attr-defined]
                    )
        except OSError:
            pass
        finally:
            self._handle.close()
