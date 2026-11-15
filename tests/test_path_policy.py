from pathlib import Path
import os
from types import SimpleNamespace

import pytest

from scan2cad_recovery.path_policy import resolve_approved_path
import scan2cad_recovery.path_policy as path_policy
pytestmark = pytest.mark.unit


def test_paths_must_be_absolute_and_inside_approved_root(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    scan = approved / "part.ply"
    scan.write_text("ply", encoding="ascii")
    outside = tmp_path / "private.txt"
    outside.write_text("private", encoding="ascii")

    assert resolve_approved_path(scan, [approved], must_exist=True) == scan
    assert resolve_approved_path(outside, [approved], must_exist=True) is None
    assert resolve_approved_path("relative.ply", [approved], must_exist=False) is None
    assert resolve_approved_path(approved / "new-output", [approved], must_exist=False) == approved / "new-output"


def test_parent_traversal_cannot_escape_approved_root(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    private = tmp_path / "private.txt"
    private.write_text("private", encoding="ascii")

    traversal = approved / ".." / private.name
    assert resolve_approved_path(traversal, [approved], must_exist=True) is None


def test_symlinked_output_directory_is_rejected(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = approved / "output-link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("filesystem does not allow symlinks")

    assert resolve_approved_path(link / "result.step", [approved], must_exist=False) is None


def test_paths_reject_symlinked_components(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    source = outside / "part.ply"
    source.write_text("ply", encoding="ascii")
    link = approved / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("filesystem does not allow symlinks")

    assert resolve_approved_path(link / source.name, [approved], must_exist=True) is None


def test_junctioned_path_components_and_roots_are_rejected(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    approved.mkdir()
    junction = approved / "junction"
    junction.mkdir()
    source = junction / "part.ply"
    source.write_text("ply", encoding="ascii")
    monkeypatch.setattr(Path, "is_junction", lambda path: path == junction, raising=False)

    assert resolve_approved_path(source, [approved], must_exist=True) is None
    assert resolve_approved_path(source, [junction], must_exist=True) is None


def test_reparse_point_attributes_are_rejected_without_is_junction(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    approved.mkdir()
    junction = approved / "junction"
    junction.mkdir()
    monkeypatch.setattr(Path, "is_symlink", lambda path: False)
    monkeypatch.setattr(Path, "is_junction", lambda path: False, raising=False)
    monkeypatch.setattr(
        Path,
        "lstat",
        lambda path: SimpleNamespace(st_file_attributes=0x400 if path == junction else 0),
    )

    assert resolve_approved_path(junction / "part.ply", [approved], must_exist=False) is None

def test_open_confined_rejects_handle_redirected_after_path_check(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    approved.mkdir()
    target = approved / "part.ply"
    target.write_bytes(b"safe")
    outside = tmp_path / "outside.ply"
    outside.write_bytes(b"outside")

    real_open = os.open
    original_resolve = path_policy.resolve_approved_path
    check_completed = False

    def resolve_then_redirect(path, roots, *, must_exist):
        nonlocal check_completed
        resolved = original_resolve(path, roots, must_exist=must_exist)
        if Path(path) == target and must_exist:
            check_completed = True
        return resolved

    def raced_open(path, flags, mode=0o777, *, dir_fd=None):
        if path == target or path == target.name:
            assert check_completed
            return real_open(outside, flags, mode)
        if dir_fd is None:
            return real_open(path, flags, mode)
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(path_policy, "resolve_approved_path", resolve_then_redirect)
    monkeypatch.setattr(path_policy.os, "open", raced_open)

    with pytest.raises(OSError, match="escaped its approved root"):
        path_policy.open_confined(target, approved, os.O_RDONLY)

