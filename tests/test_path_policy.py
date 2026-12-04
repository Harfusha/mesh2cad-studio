from pathlib import Path
import os
import shutil
import subprocess
import stat
from types import SimpleNamespace

import pytest

from scan2cad_recovery.path_policy import resolve_approved_path
import scan2cad_recovery.path_policy as path_policy
pytestmark = pytest.mark.unit


def _create_directory_link(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
        return
    except OSError:
        if os.name != "nt":
            pytest.skip("filesystem does not allow symlinks")
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if not powershell:
        pytest.skip("PowerShell is unavailable for junction fallback")
    env = {
        **os.environ,
        "SCAN2CAD_JUNCTION_PATH": str(link),
        "SCAN2CAD_JUNCTION_TARGET": str(target),
    }
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command",
         "New-Item -ItemType Junction -Path $env:SCAN2CAD_JUNCTION_PATH "
         "-Target $env:SCAN2CAD_JUNCTION_TARGET | Out-Null"],
        env=env, capture_output=True, text=True, timeout=15, check=False,
    )
    if result.returncode != 0:
        pytest.skip("filesystem does not allow symlinks or junctions")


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


def test_reparse_metadata_errors_fail_closed(tmp_path, monkeypatch):
    target = tmp_path / "inaccessible"

    def deny_lstat(_path):
        raise PermissionError("metadata access denied")

    monkeypatch.setattr(Path, "is_symlink", lambda _path: False)
    monkeypatch.setattr(Path, "lstat", deny_lstat)

    assert path_policy._is_symlink_or_junction(target)


def test_parent_traversal_cannot_escape_approved_root(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    private = tmp_path / "private.txt"
    private.write_text("private", encoding="ascii")

    traversal = approved / ".." / private.name
    assert resolve_approved_path(traversal, [approved], must_exist=True) is None


def test_reparse_output_directory_is_rejected(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = approved / "output-link"
    _create_directory_link(link, outside)

    assert resolve_approved_path(link / "result.step", [approved], must_exist=False) is None


def test_paths_reject_reparse_components(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    source = outside / "part.ply"
    source.write_text("ply", encoding="ascii")
    link = approved / "linked"
    _create_directory_link(link, outside)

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


@pytest.mark.skipif(os.name != "nt", reason="real junction creation requires Windows")
def test_real_windows_junction_cannot_escape_approved_root(tmp_path):
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if not powershell:
        pytest.skip("PowerShell is unavailable")

    approved = tmp_path / "approved"
    outside = tmp_path / "outside"
    approved.mkdir()
    outside.mkdir()
    source = outside / "part.ply"
    source.write_text("ply", encoding="ascii")
    junction = approved / "linked"
    env = {
        **os.environ,
        "SCAN2CAD_JUNCTION_PATH": str(junction),
        "SCAN2CAD_JUNCTION_TARGET": str(outside),
    }
    result = subprocess.run(
        [
            powershell,
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "New-Item -ItemType Junction -Path $env:SCAN2CAD_JUNCTION_PATH "
            "-Target $env:SCAN2CAD_JUNCTION_TARGET | Out-Null",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    try:
        assert result.returncode == 0, result.stderr
        assert resolve_approved_path(junction / source.name, [approved], must_exist=True) is None
        assert resolve_approved_path(junction / "future.step", [approved], must_exist=False) is None
        assert resolve_approved_path(source, [junction], must_exist=True) is None
    finally:
        if junction.exists():
            junction.rmdir()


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
    original_resolve = path_policy.resolve_approved_path
    check_completed = False

    def resolve_then_redirect(path, roots, *, must_exist):
        nonlocal check_completed
        resolved = original_resolve(path, roots, must_exist=must_exist)
        if Path(path) == target and must_exist:
            check_completed = True
        return resolved

    monkeypatch.setattr(path_policy, "resolve_approved_path", resolve_then_redirect)
    if os.name == "nt":
        native_open_directory = path_policy._windows_open_directory

        def raced_directory(path):
            assert check_completed
            return native_open_directory(outside.parent)

        monkeypatch.setattr(path_policy, "_windows_open_directory", raced_directory)
    else:
        real_open = os.open

        def raced_open(path, flags, mode=0o777, *, dir_fd=None):
            if path == target or path == target.name:
                assert check_completed
                return real_open(outside, flags, mode)
            if dir_fd is None:
                return real_open(path, flags, mode)
            return real_open(path, flags, mode, dir_fd=dir_fd)

        monkeypatch.setattr(path_policy.os, "open", raced_open)
        monkeypatch.setattr(
            path_policy.os,
            "supports_dir_fd",
            set(os.supports_dir_fd) | {raced_open},
        )

    with pytest.raises(OSError, match="escaped its approved root"):
        path_policy.open_confined(target, approved, os.O_RDONLY)

def test_reparse_detection_handles_symlinks_junctions_attributes_and_os_errors():
    assert path_policy._is_symlink_or_junction(SimpleNamespace(is_symlink=lambda: True))
    assert path_policy._is_symlink_or_junction(SimpleNamespace(
        is_symlink=lambda: False, is_junction=lambda: True,
    ))
    assert path_policy._is_symlink_or_junction(SimpleNamespace(
        is_symlink=lambda: False, is_junction=lambda: False,
        lstat=lambda: SimpleNamespace(st_file_attributes=0x400),
    ))
    assert path_policy._is_symlink_or_junction(SimpleNamespace(
        is_symlink=lambda: False, is_junction=lambda: False,
        lstat=lambda: (_ for _ in ()).throw(OSError("unavailable")),
    ))


def test_approved_path_rejects_invalid_roots_and_resolution_errors(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    approved.mkdir()
    target = approved / "part.ply"
    target.write_text("ply", encoding="ascii")
    root_file = tmp_path / "root-file"
    root_file.write_text("not a directory", encoding="ascii")

    assert resolve_approved_path(
        target, ["relative-root", root_file, tmp_path / "missing-root"], must_exist=True,
    ) is None

    original_resolve = Path.resolve

    def failing_resolve(path, *args, **kwargs):
        if path == target:
            raise OSError("cannot resolve target")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", failing_resolve)
    assert resolve_approved_path(target, [approved], must_exist=True) is None


def test_verify_open_handle_rejects_non_regular_and_reparse_objects(monkeypatch, tmp_path):
    from types import SimpleNamespace
    import stat

    monkeypatch.setattr(path_policy, "os", SimpleNamespace(
        name="nt", fstat=lambda fd: SimpleNamespace(st_mode=0),
    ))
    with pytest.raises(OSError, match="not a regular file"):
        path_policy._verify_open_handle(-1, tmp_path)

    path_policy.os.fstat = lambda fd: SimpleNamespace(
        st_mode=stat.S_IFREG | 0o600, st_file_attributes=0x400,
    )
    with pytest.raises(OSError, match="reparse point"):
        path_policy._verify_open_handle(-1, tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Windows handle semantics")
def test_windows_handle_path_normalizes_extended_and_unc_prefixes(monkeypatch):
    import ctypes
    import msvcrt

    current = {"value": ""}

    def get_path(handle, buffer, size, flags):
        if buffer is None:
            return len(current["value"])
        buffer.value = current["value"]
        return len(current["value"])

    get_path.argtypes = None
    get_path.restype = None
    monkeypatch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: SimpleNamespace(
        GetFinalPathNameByHandleW=get_path,
    ))
    monkeypatch.setattr(msvcrt, "get_osfhandle", lambda fd: fd)

    for value, expected in (
        (r"\\?\UNC\server\share\part.ply", r"\\server\share\part.ply"),
        (r"\\?\C:\workspace\part.ply", r"C:\workspace\part.ply"),
        (r"C:\workspace\part.ply", r"C:\workspace\part.ply"),
    ):
        current["value"] = value
        assert path_policy._windows_handle_path(1) == Path(expected)


@pytest.mark.parametrize("fail_initial_query", [True, False])
@pytest.mark.skipif(os.name != "nt", reason="Windows handle semantics")
def test_windows_handle_path_reports_failed_win32_queries(monkeypatch, fail_initial_query):
    import ctypes
    import msvcrt

    def get_path(handle, buffer, size, flags):
        if buffer is None:
            return 0 if fail_initial_query else 16
        return 0

    get_path.argtypes = None
    get_path.restype = None
    monkeypatch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: SimpleNamespace(
        GetFinalPathNameByHandleW=get_path,
    ))
    monkeypatch.setattr(msvcrt, "get_osfhandle", lambda fd: fd)

    with pytest.raises(OSError, match="GetFinalPathNameByHandleW failed"):
        path_policy._windows_handle_path(1)


def test_open_confined_rejects_relative_and_outside_paths(tmp_path):
    approved = tmp_path / "approved"
    approved.mkdir()
    outside = tmp_path / "outside.ply"
    outside.write_bytes(b"scan")

    with pytest.raises(OSError, match="must be absolute"):
        path_policy.open_confined("relative.ply", approved, os.O_RDONLY)
    with pytest.raises(OSError, match="outside its approved root"):
        path_policy.open_confined(outside, approved, os.O_RDONLY)


def test_approved_root_reparse_point_is_rejected(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    approved.mkdir()
    separate = tmp_path / "separate"
    separate.mkdir()
    target = separate / "part.ply"
    target.write_bytes(b"ply")
    monkeypatch.setattr(Path, "is_junction", lambda path: path == approved, raising=False)

    assert resolve_approved_path(target, [approved], must_exist=True) is None


def test_open_confined_uses_descriptor_relative_posix_path_walk(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    nested = root / "nested"
    nested.mkdir(parents=True)
    target = nested / "part.ply"
    target.write_bytes(b"ply")
    real_os = path_policy.os
    opened = []
    closed = []
    descriptors = {}

    def open_fd(path, flags, mode=0o777, *, dir_fd=None):
        opened.append((path, flags, dir_fd))
        fd = 10 + len(opened)
        if flags & fake_os.O_DIRECTORY:
            parent = Path(path) if dir_fd is None else descriptors[dir_fd]
            descriptors[fd] = parent if dir_fd is None else parent / path
        else:
            descriptors[fd] = target
        return fd

    def fake_fstat(fd):
        mode = stat.S_IFDIR | 0o700 if fd in directory_fds else stat.S_IFREG | 0o600
        return SimpleNamespace(st_mode=mode)

    def fake_realpath(fd_link):
        fd = int(str(fd_link).rsplit("/", 1)[-1])
        return str(descriptors[fd])

    fake_os = SimpleNamespace(
        name="posix", open=open_fd, supports_dir_fd={open_fd},
        O_RDONLY=real_os.O_RDONLY, O_CREAT=real_os.O_CREAT,
        O_DIRECTORY=0x10000000, O_NOFOLLOW=0x20000000,
        close=closed.append, fstat=fake_fstat,
        path=SimpleNamespace(
            exists=lambda path: str(path) == "/proc/self/fd",
            realpath=fake_realpath,
        ),
    )
    root_chain = [10 + index for index in range(1, len(root.parts) + 1)]
    directory_fds = set(root_chain) | {root_chain[-1] + 1}
    monkeypatch.setattr(path_policy, "os", fake_os)

    fd = path_policy.open_confined(target, root, real_os.O_RDONLY)

    directory_flags = fake_os.O_DIRECTORY | fake_os.O_NOFOLLOW
    expected_opened = [(root.anchor, directory_flags, None)]
    parent_fd = 11
    for component in root.parts[1:]:
        expected_opened.append((component, directory_flags, parent_fd))
        parent_fd += 1
    expected_opened.extend(
        [
            ("nested", directory_flags, parent_fd),
            ("part.ply", real_os.O_RDONLY | fake_os.O_NOFOLLOW, parent_fd + 1),
        ]
    )
    assert fd == 10 + len(expected_opened)
    assert opened == expected_opened
    assert closed == sorted(directory_fds, reverse=True)


@pytest.mark.skipif(os.name != "nt", reason="Windows handle semantics")
def test_open_confined_rejects_redirected_parent_before_creating_outside_file(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    nested = approved / "nested"
    outside = tmp_path / "outside"
    nested.mkdir(parents=True)
    outside.mkdir()
    target = nested / "future.step"
    native_open_directory = path_policy._windows_open_directory
    redirected = False

    def redirect_parent(path):
        nonlocal redirected
        if Path(path) == nested:
            redirected = True
            return native_open_directory(outside)
        return native_open_directory(path)

    monkeypatch.setattr(path_policy, "_windows_open_directory", redirect_parent)
    with pytest.raises(OSError, match="escaped its approved root"):
        path_policy.open_confined(target, approved, os.O_WRONLY | os.O_CREAT | os.O_EXCL)

    assert redirected
    assert not (outside / target.name).exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows handle semantics")
def test_open_confined_verified_windows_create_persists_and_defers_truncate(tmp_path, monkeypatch):
    approved = tmp_path / "approved"
    approved.mkdir()
    target = approved / "output.step"
    fd = path_policy.open_confined(target, approved, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        with pytest.raises(PermissionError):
            os.rename(approved, tmp_path / "moved-approved")
        os.write(fd, b"payload")
    finally:
        os.close(fd)
    assert target.read_bytes() == b"payload"
    with pytest.raises(FileExistsError):
        path_policy.open_confined(target, approved, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    fd = path_policy.open_confined(target, approved, os.O_WRONLY | os.O_CREAT)
    try:
        os.write(fd, b"again")
    finally:
        os.close(fd)
    assert target.read_bytes() == b"againad"
    fd = path_policy.open_confined(target, approved, os.O_WRONLY | os.O_TRUNC)
    os.close(fd)
    assert target.read_bytes() == b""

    target = approved / "redirected.step"
    target.write_bytes(b"inside")
    outside = tmp_path / "outside.step"
    outside.write_bytes(b"preserve")
    native_open_directory = path_policy._windows_open_directory
    resolve = path_policy.resolve_approved_path
    was_checked = False

    def checked_path(path, roots, *, must_exist):
        nonlocal was_checked
        result = resolve(path, roots, must_exist=must_exist)
        if Path(path) == target:
            was_checked = True
        return result

    def redirected_directory(path):
        assert was_checked
        return native_open_directory(outside.parent)

    monkeypatch.setattr(path_policy, "resolve_approved_path", checked_path)
    monkeypatch.setattr(path_policy, "_windows_open_directory", redirected_directory)
    with pytest.raises(OSError, match="escaped its approved root"):
        path_policy.open_confined(target, approved, os.O_WRONLY | os.O_TRUNC)
    assert outside.read_bytes() == b"preserve"
