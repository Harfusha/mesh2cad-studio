"""Explicit local-file allowlist for MCP tools and external workers."""

from __future__ import annotations

from pathlib import Path
import os
import stat


def _is_symlink_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
        lstat_fn = getattr(path, "lstat", None)
        if not callable(lstat_fn):
            return False
        file_attributes = getattr(lstat_fn(), "st_file_attributes", 0)
    except FileNotFoundError:
        return False
    except (OSError, RuntimeError):
        return True
    reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(file_attributes & reparse_point)


def _windows_handle_path_from_handle(handle: int) -> Path:
    """Return the canonical path bound to an open Windows handle."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_path = kernel32.GetFinalPathNameByHandleW
    get_path.argtypes = (
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
    )
    get_path.restype = ctypes.c_uint32
    size = get_path(handle, None, 0, 0)
    if not size:
        raise OSError(ctypes.get_last_error(), "GetFinalPathNameByHandleW failed")
    buffer = ctypes.create_unicode_buffer(size + 1)
    if not get_path(handle, buffer, len(buffer), 0):
        raise OSError(ctypes.get_last_error(), "GetFinalPathNameByHandleW failed")
    value = buffer.value
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return Path(value)


def _windows_handle_path(fd: int) -> Path:
    import msvcrt

    return _windows_handle_path_from_handle(msvcrt.get_osfhandle(fd))


def _windows_open_directory(path: Path) -> int:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    handle = create_file(
        str(path), 0x1 | 0x80, 0x3, None, 3, 0x02000000 | 0x00200000, None
    )
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return int(handle)


def _verify_windows_directory(handle: int, expected: Path, allowed_root: Path) -> None:
    import ctypes
    from ctypes import wintypes

    class FileAttributeTagInfo(ctypes.Structure):
        _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_info = kernel32.GetFileInformationByHandleEx
    get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    get_info.restype = wintypes.BOOL
    info = FileAttributeTagInfo()
    if not get_info(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if info.FileAttributes & 0x400 or not info.FileAttributes & 0x10:
        raise OSError("approved path component is not a plain directory")
    actual = _windows_handle_path_from_handle(handle)
    if actual != expected or not actual.is_relative_to(allowed_root):
        raise OSError("directory escaped its approved root")


def _verify_open_handle(fd: int, allowed_root: Path) -> None:
    details = os.fstat(fd)
    if not stat.S_ISREG(details.st_mode):
        raise OSError("opened object is not a regular file")
    actual: Path | None
    if os.name == "nt":
        if getattr(details, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400
        ):
            raise OSError("opened object is a reparse point")
        actual = _windows_handle_path(fd)
    else:
        actual = (
            Path(os.path.realpath(f"/proc/self/fd/{fd}"))
            if os.path.exists("/proc/self/fd")
            else None
        )
    if actual is not None and not actual.is_relative_to(allowed_root):
        raise OSError("opened object escaped its approved root")


def verify_open_handle(fd: int, allowed_root: str | Path) -> None:
    _verify_open_handle(fd, Path(allowed_root).resolve(strict=True))


def _windows_set_delete_on_close(handle: int) -> None:
    import ctypes
    from ctypes import wintypes

    class FileDispositionInfo(ctypes.Structure):
        _fields_ = [("DeleteFile", wintypes.BOOLEAN)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    set_info = kernel32.SetFileInformationByHandle
    set_info.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    set_info.restype = wintypes.BOOL
    info = FileDispositionInfo(True)
    if not set_info(handle, 4, ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())


def _windows_open_confined(
    path: Path, root: Path, flags: int, mode: int
) -> tuple[int, bool]:
    """Lock and verify parent directories before opening the final file."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    invalid_handle = wintypes.HANDLE(-1).value
    directory_handles = []
    fd = None
    created = False
    relative = path.relative_to(root)
    current = root

    try:
        for directory in (
            root,
            *(
                root.joinpath(*relative.parts[:index])
                for index in range(1, len(relative.parts))
            ),
        ):
            directory_handle = _windows_open_directory(directory)
            directory_handles.append(directory_handle)
            _verify_windows_directory(directory_handle, directory, root)
            current = directory

        access_mode = flags & getattr(os, "O_ACCMODE", 3)
        access = (
            0x00010000 if flags & os.O_CREAT else 0
        )  # DELETE, for exact-handle cleanup on rejection.
        if access_mode != os.O_WRONLY:
            access |= 0x80000000  # GENERIC_READ
        if access_mode != os.O_RDONLY:
            access |= 0x40000000  # GENERIC_WRITE
        share = 0x00000003  # Keep the file and its parent chain from being renamed while open.
        open_flags = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
        target = current / relative.parts[-1]

        file_handle: int | None = None
        if flags & os.O_CREAT:
            file_handle = create_file(
                str(target), access, share, None, 1, open_flags, None
            )  # CREATE_NEW
            if file_handle == invalid_handle:
                error = ctypes.get_last_error()
                if error not in (80, 183) or flags & os.O_EXCL:
                    raise ctypes.WinError(error)
                existing_access = access & ~0x00010000
                file_handle = create_file(
                    str(target), existing_access, share, None, 3, open_flags, None
                )  # OPEN_EXISTING
                if file_handle == invalid_handle:
                    raise ctypes.WinError(ctypes.get_last_error())
            else:
                created = True
        else:
            file_handle = create_file(
                str(target), access, share, None, 3, open_flags, None
            )  # OPEN_EXISTING
            if file_handle == invalid_handle:
                raise ctypes.WinError(ctypes.get_last_error())

        try:
            crt_flags = flags & (
                getattr(os, "O_ACCMODE", 3)
                | getattr(os, "O_APPEND", 0)
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_TEXT", 0)
            )
            fd = msvcrt.open_osfhandle(int(file_handle), crt_flags)
            file_handle = None
            return fd, created
        except Exception:
            if file_handle is not None:
                try:
                    if created:
                        _windows_set_delete_on_close(file_handle)
                finally:
                    kernel32.CloseHandle(file_handle)
            raise
    finally:
        for handle in reversed(directory_handles):
            kernel32.CloseHandle(handle)


def open_confined(
    path: str | Path, allowed_root: str | Path, flags: int, mode: int = 0o600
) -> int:
    """Open a regular file under root and verify the resulting OS handle."""
    target = Path(path)
    root = Path(allowed_root).resolve(strict=True)
    if not target.is_absolute():
        raise OSError("confined path must be absolute")
    # Keep the existing explicit reparse-point policy as a fast rejection.
    approved_target = resolve_approved_path(
        target, [root], must_exist=not bool(flags & os.O_CREAT)
    )
    if approved_target is None:
        raise OSError("path is outside its approved root")

    created = False
    if os.name == "nt":
        fd, created = _windows_open_confined(approved_target, root, flags, mode)
    elif os.open in getattr(os, "supports_dir_fd", ()):
        relative = approved_target.relative_to(root)
        directory_flags = (
            os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        )
        current_fd = os.open(root, directory_flags)
        try:
            for component in relative.parts[:-1]:
                next_fd = os.open(component, directory_flags, dir_fd=current_fd)
                os.close(current_fd)
                current_fd = next_fd
            fd = os.open(
                relative.parts[-1],
                flags | getattr(os, "O_NOFOLLOW", 0),
                mode,
                dir_fd=current_fd,
            )
        finally:
            os.close(current_fd)
    else:
        fd = os.open(approved_target, flags, mode)
    try:
        _verify_open_handle(fd, root)
        if os.name == "nt" and flags & os.O_TRUNC:
            os.ftruncate(fd, 0)
        return fd
    except Exception:
        try:
            if created:
                import msvcrt

                _windows_set_delete_on_close(msvcrt.get_osfhandle(fd))
        finally:
            os.close(fd)
        raise


def resolve_approved_path(
    path: str | Path, allowed_roots: list[str | Path], *, must_exist: bool
) -> Path | None:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        return None
    try:
        # Resolving first would hide symlinked parents, so inspect lexical components too.
        if any(
            _is_symlink_or_junction(part)
            for part in reversed((candidate, *candidate.parents))
        ):
            return None
        resolved = candidate.resolve(strict=must_exist)
    except (OSError, RuntimeError):
        return None

    for raw_root in allowed_roots:
        root = Path(raw_root).expanduser()
        if not root.is_absolute():
            continue
        try:
            if any(
                _is_symlink_or_junction(part)
                for part in reversed((root, *root.parents))
            ):
                continue
            resolved_root = root.resolve(strict=True)
            if not resolved_root.is_dir():
                continue
        except (OSError, RuntimeError):
            continue
        if resolved == resolved_root or resolved.is_relative_to(resolved_root):
            return resolved
    return None
