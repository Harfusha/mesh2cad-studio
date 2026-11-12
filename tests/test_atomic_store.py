"""Atomic same-filesystem publish with no overwrite and bounded reads."""
from __future__ import annotations
import os
from pathlib import Path
import pytest
from scan2cad_recovery.store import Store,Corrupt,sha,ident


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


def test_verify_checked_hashes_large_artifact_in_bounded_chunks(tmp_path,monkeypatch):
    store=Store(tmp_path/'workspace');pid=ident('project');candidate=ident('cad')
    rel=f'cad/{candidate}/model.step';data=b'0123456789abcdef'*(192*1024)
    store.publish(pid,rel,data)
    read_sizes=[];original_open=Path.open
    class Reader:
        def __init__(self,inner):self.inner=inner
        def __enter__(self):self.inner.__enter__();return self
        def __exit__(self,*args):return self.inner.__exit__(*args)
        def read(self,size=-1):read_sizes.append(size);return self.inner.read(size)
    def tracked_open(path,*args,**kwargs):return Reader(original_open(path,*args,**kwargs))
    monkeypatch.setattr(Path,'open',tracked_open)

    assert store.verify_checked(pid,rel,sha(data))==len(data)
    assert len(read_sizes)>1 and all(0<size<=1024*1024 for size in read_sizes)


def test_step_uses_separate_bounded_size_ceiling(tmp_path,monkeypatch):
    import scan2cad_recovery.store as store_module

    monkeypatch.setattr(store_module,'STEP_ARTIFACT_MAX_BYTES',8)
    monkeypatch.setattr(store_module,'CAD_ARTIFACT_MAX_BYTES',4)
    store=Store(tmp_path/'workspace');pid=ident('project');candidate=ident('cad')
    source=tmp_path/'model.step';source.write_bytes(b'12345678')

    store.publish(pid,f'cad/{candidate}/model.step',source)
    with pytest.raises(Corrupt,match='ARTIFACT_SIZE_LIMIT'):
        store.publish(pid,f'cad/{candidate}/validation.json',b'12345')
