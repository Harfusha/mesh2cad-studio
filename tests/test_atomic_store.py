"""Atomic same-filesystem publish with no overwrite and bounded reads."""
from __future__ import annotations
import os
import sqlite3
import threading
import time
from pathlib import Path
import pytest
from scan2cad_recovery.store import Store,Corrupt,sha,ident
pytestmark = pytest.mark.unit


def test_immutable_atomic_publish_and_no_overwrite(tmp_path):
    store=Store(tmp_path/'workspace');pid=ident('project');rel='raw/'+ident('asset')+'.ply'
    first=b'REAL-SCANNED-CONTENT'
    assert store.publish(pid,rel,first)==sha(first)
    assert store.read_checked(pid,rel,sha(first))==first
    with pytest.raises(FileExistsError):store.publish(pid,rel,b'MALICIOUS OVERWRITE')
    assert store.read_checked(pid,rel,sha(first))==first
    assert not list((tmp_path/'workspace'/'project_files'/pid/'raw').glob('.s2c-pending-*'))


def test_failed_atomic_link_cannot_expose_partial_final_file(tmp_path,monkeypatch):
    store=Store(tmp_path/'workspace');pid=ident('project');rel='raw/'+ident('asset')+'.ply'
    def refuse(*args,**kwargs):raise OSError('SIMULATED_FILESYSTEM_LINK_FAILURE')
    monkeypatch.setattr(os,'link',refuse)
    with pytest.raises(OSError,match='SIMULATED_FILESYSTEM_LINK_FAILURE'):
        store.publish(pid,rel,b'POINTS')
    assert not store.path(pid,rel).exists()
    assert not list(store.path(pid,rel).parent.glob('.s2c-pending-*'))


def test_bounded_read_rejects_externally_expanded_asset(tmp_path,monkeypatch):
    store=Store(tmp_path/'workspace');pid=ident('project');rel='raw/'+ident('asset')+'.ply'
    monkeypatch.setattr('scan2cad_recovery.store.MAX_BYTES',24)
    store.publish(pid,rel,b'OK')
    with store.path(pid,rel).open('wb') as f:f.truncate(25)
    with pytest.raises(Corrupt,match='REFERENCED_FILE_SIZE_LIMIT'):
        store.read_checked(pid,rel,sha(b'OK'))


def test_read_checked_reads_actual_asset_size_not_maximum_ceiling(tmp_path,monkeypatch):
    store=Store(tmp_path/'workspace');pid=ident('project');rel='raw/'+ident('asset')+'.ply'
    data=b'tiny raw scan'
    monkeypatch.setattr('scan2cad_recovery.store.MAX_BYTES',8*1024*1024)
    store.publish(pid,rel,data)
    read_sizes=[];original_fdopen=os.fdopen
    class Reader:
        def __init__(self,inner):self.inner=inner
        def __enter__(self):self.inner.__enter__();return self
        def __exit__(self,*args):return self.inner.__exit__(*args)
        def read(self,size=-1):read_sizes.append(size);return self.inner.read(size)
        def fileno(self):return self.inner.fileno()
    def tracked_fdopen(fd,*args,**kwargs):return Reader(original_fdopen(fd,*args,**kwargs))
    monkeypatch.setattr(os,'fdopen',tracked_fdopen)

    assert store.read_checked(pid,rel,sha(data))==data
    assert read_sizes==[len(data)+1]


def test_read_rejects_open_handle_outside_root(tmp_path,monkeypatch):
    if os.name!='nt':pytest.skip('Windows handle path verification')
    store=Store(tmp_path/'workspace');pid=ident('project');rel='raw/'+ident('asset')+'.ply'
    store.publish(pid,rel,b'INTERNAL')
    outside=tmp_path/'outside.ply';outside.write_bytes(b'SECRET')
    import scan2cad_recovery.path_policy as path_policy
    monkeypatch.setattr(path_policy,'_windows_handle_path',lambda fd:outside)

    with pytest.raises(Corrupt,match='UNSAFE_STORED_PATH'):
        store.read_checked(pid,rel,sha(b'INTERNAL'))


def test_verify_checked_hashes_large_artifact_in_bounded_chunks(tmp_path,monkeypatch):
    store=Store(tmp_path/'workspace');pid=ident('project');candidate=ident('cad')
    rel=f'cad/{candidate}/model.step';data=b'0123456789abcdef'*(192*1024)
    store.publish(pid,rel,data)
    read_sizes=[];original_fdopen=os.fdopen
    class Reader:
        def __init__(self,inner):self.inner=inner
        def __enter__(self):self.inner.__enter__();return self
        def __exit__(self,*args):return self.inner.__exit__(*args)
        def read(self,size=-1):read_sizes.append(size);return self.inner.read(size)
        def fileno(self):return self.inner.fileno()
    def tracked_fdopen(fd,*args,**kwargs):return Reader(original_fdopen(fd,*args,**kwargs))
    monkeypatch.setattr(os,'fdopen',tracked_fdopen)

    assert store.verify_checked(pid,rel,sha(data))==len(data)
    assert len(read_sizes)>1 and all(0<size<=1024*1024 for size in read_sizes)


def test_junctioned_project_storage_is_rejected(tmp_path,monkeypatch):
    store=Store(tmp_path/'workspace');pid=ident('project')
    junction=store.root/'project_files'/pid
    monkeypatch.setattr(Path,'is_junction',lambda path:path==junction,raising=False)

    with pytest.raises(Corrupt,match='SYMLINKED_WORKSPACE_PATH'):
        store.path(pid,'raw/'+ident('asset')+'.ply')


def test_step_uses_separate_bounded_size_ceiling(tmp_path,monkeypatch):
    import scan2cad_recovery.store as store_module

    monkeypatch.setattr(store_module,'STEP_ARTIFACT_MAX_BYTES',8)
    monkeypatch.setattr(store_module,'CAD_ARTIFACT_MAX_BYTES',4)
    store=Store(tmp_path/'workspace');pid=ident('project');candidate=ident('cad')
    source=tmp_path/'model.step';source.write_bytes(b'12345678')

    store.publish(pid,f'cad/{candidate}/model.step',source)
    with pytest.raises(Corrupt,match='ARTIFACT_SIZE_LIMIT'):
        store.publish(pid,f'cad/{candidate}/validation.json',b'12345')


def test_store_and_create_app_accept_string_path(tmp_path):
    from scan2cad_recovery.api import create_app
    str_path = str(tmp_path / 'str_workspace')
    store = Store(str_path)
    assert isinstance(store.root, Path)
    assert store.root.is_dir()
    app = create_app(str_path, 'T' * 48)
    assert app is not None
    assert app.state.project_store.root == store.root


def test_transaction_waits_for_a_contended_sqlite_writer(tmp_path):
    store = Store(tmp_path / 'workspace')
    blocker = sqlite3.connect(store.db, timeout=1)
    blocker.execute('BEGIN IMMEDIATE')
    errors = []
    wait_seconds = []
    attempting_write = threading.Event()

    def write_after_lock_release():
        try:
            started = time.monotonic()
            attempting_write.set()
            with store.transaction() as connection:
                wait_seconds.append(time.monotonic() - started)
                connection.execute("INSERT INTO projects VALUES('project-test','test',0,'now')")
        except Exception as exc:
            errors.append(exc)

    writer = threading.Thread(target=write_after_lock_release)
    writer.start()
    assert attempting_write.wait(timeout=2)
    time.sleep(0.25)
    time.sleep(6.5)
    blocker.commit()
    blocker.close()
    writer.join(timeout=10)

    assert not writer.is_alive()
    assert errors == []
    assert wait_seconds and wait_seconds[0] >= 6.0
