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
