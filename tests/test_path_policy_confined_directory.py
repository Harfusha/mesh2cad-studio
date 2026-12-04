from __future__ import annotations

import os
from pathlib import Path

import pytest

from scan2cad_recovery import path_policy

pytestmark = pytest.mark.integration


def test_windows_handle_cleanup_attempts_all_handles_after_failure(monkeypatch):
    closed = []

    def close(handle):
        closed.append(handle)
        if handle == 2:
            raise OSError("synthetic close failure")

    monkeypatch.setattr(path_policy, "_windows_close_handle", close)
    with pytest.raises(OSError, match="synthetic close failure"):
        path_policy._windows_close_handles([1, 2, 3])
    assert closed == [3, 2, 1]


@pytest.mark.skipif(os.name != "nt", reason="Windows HANDLE ABI")
def test_windows_close_handle_uses_pointer_sized_argument(monkeypatch):
    import ctypes
    from ctypes import wintypes

    class Close:
        def __call__(self, value):
            self.value = value
            return True

    close = Close()
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: type("Kernel", (), {"CloseHandle": close})())
    path_policy._windows_close_handle(0x100000001)
    assert close.argtypes == (wintypes.HANDLE,)
    assert close.value == 0x100000001


def test_confined_directory_create_supports_missing_ancestors(tmp_path):
    root = tmp_path / "approved"
    root.mkdir()
    target = root / "nested" / "output"

    with path_policy.create_directory_confined(target, [root]) as created:
        assert created == target
        assert target.is_dir()


@pytest.mark.skipif(os.name == "nt", reason="POSIX dir_fd race regression")
def test_confined_directory_create_rejects_component_swapped_to_symlink(
    tmp_path, monkeypatch
):
    root = tmp_path / "approved"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    target = root / "nested" / "output"
    original_mkdir = path_policy.os.mkdir
    raced = False

    def race_first_component(path, mode=0o777, *, dir_fd=None):
        nonlocal raced
        if path == "nested" and dir_fd is not None and not raced:
            raced = True
            (root / "nested").symlink_to(outside, target_is_directory=True)
            return None
        return original_mkdir(path, mode, dir_fd=dir_fd)

    monkeypatch.setattr(path_policy.os, "mkdir", race_first_component)

    with pytest.raises(OSError):
        with path_policy.create_directory_confined(target, [root]):
            pytest.fail("symlinked output must never be yielded")

    assert raced
    assert not (outside / "output").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX root component walk")
def test_confined_directory_create_rejects_root_ancestor_swapped_to_symlink(
    tmp_path, monkeypatch
):
    root = tmp_path / "approved"
    moved_root = tmp_path / "moved-approved"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    target = root / "nested" / "output"
    original_open = path_policy.os.open
    raced = False

    def race_root_component(path, flags, mode=0o777, *, dir_fd=None):
        nonlocal raced
        if path == root.name and dir_fd is not None and not raced:
            raced = True
            root.rename(moved_root)
            root.symlink_to(outside, target_is_directory=True)
        if dir_fd is None:
            return original_open(path, flags, mode)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(path_policy.os, "open", race_root_component)
    monkeypatch.setattr(
        path_policy.os,
        "supports_dir_fd",
        set(os.supports_dir_fd) | {race_root_component},
    )

    with pytest.raises(OSError):
        with path_policy.create_directory_confined(target, [root]):
            pytest.fail("symlinked approved-root ancestor must not be used")

    assert raced
    assert not (outside / "nested").exists()
    assert not (moved_root / "nested").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX root component walk")
def test_open_confined_rejects_root_ancestor_swapped_before_create(
    tmp_path, monkeypatch
):
    parent = tmp_path / "approved-parent"
    root = parent / "approved"
    moved_parent = tmp_path / "moved-approved-parent"
    outside = tmp_path / "outside"
    parent.mkdir()
    root.mkdir()
    (outside / "approved").mkdir(parents=True)
    target = root / "created.lock"
    outside_target = outside / "approved" / target.name
    original_open = path_policy.os.open
    raced = False

    def race_root_open(path, flags, mode=0o777, *, dir_fd=None):
        nonlocal raced
        should_race = (
            path == parent.name and dir_fd is not None
        ) or (path == root and dir_fd is None)
        if should_race and not raced:
            raced = True
            parent.rename(moved_parent)
            parent.symlink_to(outside, target_is_directory=True)
        if dir_fd is None:
            return original_open(path, flags, mode)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(path_policy.os, "open", race_root_open)
    monkeypatch.setattr(
        path_policy.os,
        "supports_dir_fd",
        set(os.supports_dir_fd) | {race_root_open},
    )
    opened_fd = None
    try:
        with pytest.raises(OSError):
            opened_fd = path_policy.open_confined(
                target, root, os.O_CREAT | os.O_RDWR, 0o600
            )
    finally:
        if opened_fd is not None:
            os.close(opened_fd)
        if parent.is_symlink():
            parent.unlink()
        if moved_parent.exists() and not parent.exists():
            moved_parent.rename(parent)

    assert raced
    assert not outside_target.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows directory handle sharing")
def test_confined_directory_create_holds_parent_without_delete_sharing(tmp_path):
    root = tmp_path / "approved"
    root.mkdir()
    target = root / "nested" / "output"

    with path_policy.create_directory_confined(target, [root]):
        with pytest.raises(OSError):
            root.rename(tmp_path / "renamed-approved")

    root.rename(tmp_path / "renamed-approved")
