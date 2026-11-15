"""Bounded geometry worker, no DB writer lock during measurement [D]."""
from __future__ import annotations
import subprocess
import json
import threading
import time
from pathlib import Path
import pytest
from conftest import project_and_import
from scan2cad_recovery import api as api_module
from scan2cad_recovery import analysis_worker
pytestmark = pytest.mark.integration


def calibrated(c):
    pid,aid=project_and_import(c)
    base=f'/api/v1/projects/{pid}'
    result=c.post(base+'/calibrate',json={'expected_revision':1,'asset_id':aid,
       'scale_mm_per_source_unit':1.,'reference_id':'independent-test-mm','user_confirmed':True})
    assert result.status_code==200,result.text
    return pid,aid,base


def test_analysis_timeout_returns_504_without_project_mutation(monkeypatch,fixture_client):
    c,root=fixture_client
    pid,aid,base=calibrated(c)
    original=api_module.subprocess.run
    def expire(cmd,*args,**kwargs):
        if 'scan2cad_recovery.analysis_worker' in cmd:
            raise subprocess.TimeoutExpired(cmd,35)
        return original(cmd,*args,**kwargs)
    monkeypatch.setattr(api_module.subprocess,'run',expire)
    result=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid})
    assert result.status_code==504,result.text
    assert c.get(base).json()['revision']==2
    assert c.get(base+'/proposals?asset_id='+aid).json()==[]


@pytest.mark.parametrize('exit_code',[-9,0xC0000017],ids=['posix-sigkill','windows-status-no-memory'])
def test_analysis_worker_memory_kill_cleans_staging_without_database_mutation(
    monkeypatch,fixture_client,exit_code
):
    c,root=fixture_client
    pid,aid,base=calibrated(c)
    original=api_module.subprocess.run
    staged={}
    def memory_kill(cmd,*args,**kwargs):
        if 'scan2cad_recovery.analysis_worker' in cmd:
            staged['workspace']=Path(cmd[cmd.index('--workspace-root')+1])
            staged['source']=Path(cmd[cmd.index('--source')+1])
            staged['output']=Path(cmd[cmd.index('--output')+1])
            return subprocess.CompletedProcess(cmd,exit_code,'','memory exhausted')
        return original(cmd,*args,**kwargs)
    monkeypatch.setattr(api_module.subprocess,'run',memory_kill)

    result=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid})

    assert result.status_code==422,result.text
    assert c.get(base).json()['revision']==2
    assert c.get(base+'/proposals?asset_id='+aid).json()==[]
    assert staged and all(not path.exists() for path in staged.values())


def test_malformed_worker_output_cannot_create_proposal(monkeypatch,fixture_client):
    c,root=fixture_client
    pid,aid,base=calibrated(c)
    original=api_module.subprocess.run
    def invalid(cmd,*args,**kwargs):
        if 'scan2cad_recovery.analysis_worker' in cmd:
            return subprocess.CompletedProcess(cmd,0,'fake success','')
        return original(cmd,*args,**kwargs)
    monkeypatch.setattr(api_module.subprocess,'run',invalid)
    result=c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid})
    assert result.status_code==502,result.text
    assert c.get(base).json()['revision']==2
    assert not (root/'project_files'/pid/'proposals').exists()


def test_other_projects_can_write_while_geometry_worker_runs(monkeypatch,fixture_client):
    c,root=fixture_client
    pid,aid,base=calibrated(c)
    started=threading.Event()
    release=threading.Event()
    original=api_module.subprocess.run
    def slow(cmd,*args,**kwargs):
        if 'scan2cad_recovery.analysis_worker' in cmd:
            started.set()
            assert release.wait(12),'Geometry worker never released'
        return original(cmd,*args,**kwargs)
    monkeypatch.setattr(api_module.subprocess,'run',slow)
    responses=[]
    def analyze():
        responses.append(c.post(base+'/analyze',json={'expected_revision':2,'asset_id':aid}))
    background=threading.Thread(target=analyze,daemon=True)
    background.start()
    try:
        assert started.wait(6),'Geometry subprocess was not started'
        before=time.monotonic()
        other=c.post('/api/v1/projects',json={'name':'Independent concurrent project'})
        elapsed=time.monotonic()-before
        assert other.status_code==201,other.text
        assert elapsed<3.,'SQLite writer lock held during geometry computation'
    finally:
        release.set()
        background.join(timeout=22)
    assert not background.is_alive()
    assert len(responses)==1 and responses[0].status_code==201,responses
    assert c.get(base).json()['revision']==3

def test_analysis_worker_refuses_source_outside_workspace(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.ply"
    outside.write_bytes(b"ply\n")
    output = workspace / "proposal.json"

    result = analysis_worker.main([
        "--source", str(outside),
        "--kind", "ply",
        "--scale", "1",
        "--family", "GENERAL_ARBITRARY",
        "--output", str(output),
        "--workspace-root", str(workspace),
    ])

    assert result == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "REFUSED",
        "reason": "UNAPPROVED_WORKER_SOURCE",
    }
    assert not output.exists()
