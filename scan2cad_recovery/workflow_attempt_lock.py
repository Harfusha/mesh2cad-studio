"""Crash-released per-workflow attempt locks."""

from __future__ import annotations

import errno
import hashlib
import os
import stat
import threading
import weakref
from _thread import LockType
from contextlib import ExitStack
from pathlib import Path
from typing import BinaryIO, Protocol, cast

from scan2cad_recovery import path_policy


class WorkflowAttemptBusy(RuntimeError):
    pass


class _PosixFlock(Protocol):
    LOCK_EX: int
    LOCK_NB: int
    LOCK_UN: int

    def flock(self, fd: int, operation: int) -> None: ...


_thread_lock_guard = threading.Lock()
_thread_locks: weakref.WeakValueDictionary[str, threading.Lock] = (
    weakref.WeakValueDictionary()
)


class WorkflowAttemptLock:
    """Hold an OS lock for one workflow attempt; process exit releases it."""

    def __init__(
        self, handle: BinaryIO, thread_lock: LockType, directory_guard: ExitStack
    ) -> None:
        self._handle = handle
        self._thread_lock = thread_lock
        self._directory_guard = directory_guard
        self._released = False

    @classmethod
    def acquire(cls, workspace: Path | str, workflow_id: str) -> WorkflowAttemptLock:
        if not isinstance(workflow_id, str) or not workflow_id:
            raise ValueError("WORKFLOW_ID_INVALID")
        digest = hashlib.sha256(workflow_id.encode("utf-8")).hexdigest()
        root = Path(workspace).resolve()
        lock_dir = root / ".scan2cad-workflow-locks"
        lock_path = lock_dir / f"{digest}.lock"
        thread_key = str(lock_path)
        directory_guard = ExitStack()
        handle: BinaryIO | None = None
        fd: int | None = None
        thread_lock: LockType | None = None
        thread_lock_acquired = False
        try:
            try:
                directory_guard.enter_context(
                    path_policy.create_directory_confined(lock_dir, [root])
                )
            except ValueError as exc:
                if str(exc) == "UNAPPROVED_LOCAL_PATH":
                    raise OSError("WORKFLOW_LOCK_DIRECTORY_INVALID") from exc
                raise

            with _thread_lock_guard:
                thread_lock = _thread_locks.get(thread_key)
                if thread_lock is None:
                    thread_lock = threading.Lock()
                    _thread_locks[thread_key] = thread_lock

            if not thread_lock.acquire(blocking=False):
                raise WorkflowAttemptBusy("WORKFLOW_BUSY")
            thread_lock_acquired = True
            try:
                path_info = lock_path.lstat()
            except FileNotFoundError:
                path_info = None
            if path_info is not None and (
                stat.S_ISLNK(path_info.st_mode)
                or getattr(path_info, "st_file_attributes", 0) & 0x400
            ):
                raise OSError("WORKFLOW_LOCK_REPARSE_POINT")
            flags = (
                os.O_CREAT
                | os.O_RDWR
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
            )
            fd = path_policy.open_confined(lock_path, root, flags, 0o600)
            opened_info = os.fstat(fd)
            path_info = lock_path.lstat()
            if (
                stat.S_ISLNK(path_info.st_mode)
                or getattr(path_info, "st_file_attributes", 0) & 0x400
                or (opened_info.st_dev, opened_info.st_ino)
                != (path_info.st_dev, path_info.st_ino)
            ):
                raise OSError("WORKFLOW_LOCK_REPARSE_POINT")
            handle = os.fdopen(fd, "r+b")
            fd = None
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                posix_flock = cast(_PosixFlock, fcntl)
                posix_flock.flock(
                    handle.fileno(), posix_flock.LOCK_EX | posix_flock.LOCK_NB
                )
            assert thread_lock is not None
            return cls(handle, thread_lock, directory_guard)
        except BaseException as exc:
            try:
                if handle is not None:
                    handle.close()
                elif fd is not None:
                    os.close(fd)
            finally:
                try:
                    if thread_lock_acquired:
                        assert thread_lock is not None
                        thread_lock.release()
                finally:
                    directory_guard.close()
            if isinstance(exc, OSError) and exc.errno in (errno.EACCES, errno.EAGAIN):
                raise WorkflowAttemptBusy("WORKFLOW_BUSY") from exc
            raise

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            self._handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                posix_flock = cast(_PosixFlock, fcntl)
                posix_flock.flock(self._handle.fileno(), posix_flock.LOCK_UN)
        finally:
            try:
                self._handle.close()
            finally:
                try:
                    self._thread_lock.release()
                finally:
                    self._directory_guard.close()
