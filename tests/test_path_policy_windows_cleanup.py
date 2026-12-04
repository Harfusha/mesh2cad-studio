from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scan2cad_recovery import path_policy

pytestmark = pytest.mark.integration


def test_windows_open_confined_closes_file_if_directory_close_fails(
    tmp_path, monkeypatch
):
    root = tmp_path / "workspace"
    nested = root / "nested"
    nested.mkdir(parents=True)
    target = nested / "created.bin"
    directory_handles = []
    deleted_handles = []
    closed_fds = []
    create_calls = []

    def create_file(*args):
        create_calls.append(args)
        return 9876

    kernel32 = SimpleNamespace(CreateFileW=create_file)
    fake_msvcrt = SimpleNamespace(
        open_osfhandle=lambda handle, _flags: 77,
        get_osfhandle=lambda _fd: 9876,
    )

    def open_directory(path):
        handle = 100 + len(directory_handles)
        directory_handles.append(handle)
        return handle

    def close_directory(handle):
        raise OSError(5, f"synthetic CloseHandle failure {handle}")

    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: kernel32, raising=False)
    monkeypatch.setitem(sys.modules, "msvcrt", fake_msvcrt)
    monkeypatch.setattr(path_policy, "_windows_open_directory", open_directory)
    monkeypatch.setattr(path_policy, "_verify_windows_directory", lambda *_args: None)
    monkeypatch.setattr(path_policy, "_windows_close_handle", close_directory)
    monkeypatch.setattr(
        path_policy,
        "_windows_set_delete_on_close",
        lambda handle: deleted_handles.append(handle),
    )
    monkeypatch.setattr(path_policy.os, "close", closed_fds.append)

    with pytest.raises(OSError, match="synthetic CloseHandle failure"):
        path_policy._windows_open_confined(
            target, root, os.O_CREAT | os.O_RDWR, 0o600
        )

    assert [call[0] for call in create_calls] == [str(target)]
    assert directory_handles == [100, 101]
    assert deleted_handles == [9876]
    assert closed_fds == [77]
