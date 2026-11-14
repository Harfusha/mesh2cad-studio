"""Explicit local-file allowlist for MCP tools and external workers."""
from __future__ import annotations

from pathlib import Path
import os
import stat


def _is_symlink_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction) and is_junction():
        return True
    try:
        file_attributes = getattr(path.lstat(), "st_file_attributes", 0)
    except (OSError, RuntimeError):
        return False
    reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(file_attributes & reparse_point)


def _windows_handle_path(fd: int) -> Path:
    """Return the path bound to an open Windows handle, not its stale name."""
    import ctypes
    import msvcrt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_path = kernel32.GetFinalPathNameByHandleW
    get_path.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32)
    get_path.restype = ctypes.c_uint32
    handle = msvcrt.get_osfhandle(fd)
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


def _verify_open_handle(fd: int, allowed_root: Path) -> None:
    details = os.fstat(fd)
    if not stat.S_ISREG(details.st_mode):
        raise OSError("opened object is not a regular file")
    if os.name == "nt":
        if getattr(details, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise OSError("opened object is a reparse point")
        actual = _windows_handle_path(fd)
    else:
        actual = Path(os.path.realpath(f"/proc/self/fd/{fd}")) if os.path.exists("/proc/self/fd") else None
    if actual is not None and not actual.is_relative_to(allowed_root):
        raise OSError("opened object escaped its approved root")


def verify_open_handle(fd: int, allowed_root: str | Path) -> None:
    _verify_open_handle(fd, Path(allowed_root).resolve(strict=True))


def open_confined(path: str | Path, allowed_root: str | Path, flags: int, mode: int = 0o600) -> int:
    """Open a regular file under root and verify the resulting OS handle."""
    target = Path(path)
    root = Path(allowed_root).resolve(strict=True)
    if not target.is_absolute():
        raise OSError("confined path must be absolute")
    # Keep the existing explicit reparse-point policy as a fast rejection.
    if resolve_approved_path(target, [root], must_exist=not bool(flags & os.O_CREAT)) is None:
        raise OSError("path is outside its approved root")

    if os.name != "nt" and os.open in getattr(os, "supports_dir_fd", ()):
        relative = target.relative_to(root)
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        current_fd = os.open(root, directory_flags)
        try:
            for component in relative.parts[:-1]:
                next_fd = os.open(component, directory_flags, dir_fd=current_fd)
                os.close(current_fd)
                current_fd = next_fd
            fd = os.open(relative.parts[-1], flags | getattr(os, "O_NOFOLLOW", 0), mode, dir_fd=current_fd)
        finally:
            os.close(current_fd)
    else:
        fd = os.open(target, flags, mode)
    try:
        _verify_open_handle(fd, root)
        return fd
    except Exception:
        os.close(fd)
        raise


def resolve_approved_path(path: str | Path, allowed_roots: list[str | Path], *, must_exist: bool) -> Path | None:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        return None
    try:
        # Resolving first would hide symlinked parents, so inspect lexical components too.
        if any(_is_symlink_or_junction(part) for part in reversed((candidate, *candidate.parents))):
            return None
        resolved = candidate.resolve(strict=must_exist)
    except (OSError, RuntimeError):
        return None

    for raw_root in allowed_roots:
        root = Path(raw_root).expanduser()
        if not root.is_absolute():
            continue
        try:
            if any(_is_symlink_or_junction(part) for part in reversed((root, *root.parents))):
                continue
            resolved_root = root.resolve(strict=True)
            if not resolved_root.is_dir():
                continue
        except (OSError, RuntimeError):
            continue
        if resolved == resolved_root or resolved.is_relative_to(resolved_root):
            return resolved
    return None
