import hashlib
import json

import cadquery as cq
import pytest
import trimesh

from scan2cad_recovery import mcp_server
from scan2cad_recovery.general_reconstruction import HAS_OCP
from test_cross_mesh_evidence import mesh
from test_scan_cleaning_mcp import _project_with_scans
pytestmark = pytest.mark.unit


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_cross_preview_confirmation_creates_verified_new_candidate(tmp_path,monkeypatch):
    store,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    from scan2cad_recovery.gpu_scheduler import GPUScheduler
    from scan2cad_recovery.store import ident,utc
    previous=ident('cad');previous_path=f'cad/{previous}/model.step';previous_data=b'previous immutable candidate'
    previous_hash=store.publish(project,previous_path,previous_data)
    with store.transaction() as c:
        c.execute('INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)',
                  (ident('artifact'),project,previous,'model.step',previous_path,previous_hash,utc()))
    vertices,faces=mesh();path=tmp_path/'partial.stl'
    trimesh.Trimesh(vertices=vertices,faces=faces,process=False).export(path)
    original=path.read_bytes();digest=hashlib.sha256(original).hexdigest()
    scan=mcp_server.project_add_scan(project,str(path),3)
    calibrated=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'test scanner units')
    preview=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',calibrated['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    review=preview['mesh_review']
    assert review['status']=='REVIEW_REQUIRED' and review['mask_sha256']
    assert review['after_preview'] and preview['unknown_regions']
    refused=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],False,
        mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert refused['status']=='NEEDS_CONFIRMATION'
    stale=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True,
        mesh_mask_sha256='0'*64, proposal_sha256=preview['proposal_sha256'])
    assert stale['reason']=='MESH_REVIEW_MISMATCH' and not stale['candidate_created']
    from scan2cad_recovery.store import Conflict
    with pytest.raises(Conflict):
        mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision']-1,True,
            mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])

    def unexpected_gpu_admission(*args, **kwargs):
        pytest.fail('A small reviewed mesh must not wait for the shared GPU scheduler')

    monkeypatch.setattr(GPUScheduler, 'lease_vram', unexpected_gpu_admission)
    result=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],preview['revision'],True,
        mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert result['candidate_created'] and result['validation']['status']=='OPEN_SURFACE'
    assert result['unknown_regions'] and result['step_path']
    shape=cq.importers.importStep(result['step_path']).val()
    assert shape.isValid() and len(shape.Faces())==len(faces)+1
    with store.connect() as c:
        row=store.row(c,'assets',scan['asset_id'],project)
        assert store.read_checked(project,row['relative_path'],row['sha256'])==original
        assert store.read_checked(project,previous_path,previous_hash)==previous_data
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    lineage=json.loads(open(result['artifacts']['lineage.json']['path'],encoding='utf-8').read())
    assert lineage['engine']=='REVIEWED_CROSS_MESH' and lineage['unknown_regions']


def test_candidate_write_failure_rolls_back_new_artifacts_and_preserves_history(tmp_path, monkeypatch):
    store, project, _, _, _ = _project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server, '_data_dir', tmp_path)
    monkeypatch.setattr(mcp_server, '_store_instance', store)
    from scan2cad_recovery.store import ident, utc

    previous = ident('cad')
    previous_path = f'cad/{previous}/model.step'
    previous_data = b'previous immutable candidate'
    previous_hash = store.publish(project, previous_path, previous_data)
    with store.transaction() as c:
        c.execute('INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)',
                  (ident('artifact'), project, previous, 'model.step', previous_path, previous_hash, utc()))

    vertices, faces = mesh()
    source = tmp_path / 'rollback-part.stl'
    trimesh.Trimesh(vertices=vertices, faces=faces, process=False).export(source)
    scan = mcp_server.project_add_scan(project, str(source), 3)
    calibrated = mcp_server.scan_set_scale(project, scan['asset_id'], scan['revision'], 1., 'test scanner units')
    preview = mcp_server.symmetry_repair_propose(project, scan['asset_id'], 'MIRROR_CROSS', calibrated['revision'],
        cross_origin=[0, 0, 0], normal_u=[1, 0, 0], normal_v=[0, 1, 0])
    review = preview['mesh_review']
    assert preview['status'] == 'REVIEW_REQUIRED' and review['status'] == 'REVIEW_REQUIRED'
    with store.connect() as c:
        source_row = store.row(c, 'assets', scan['asset_id'], project)
    assert hashlib.sha256(store.read_checked(project, source_row['relative_path'], source_row['sha256'])).hexdigest() == source_row['sha256']
    import scan2cad_recovery.general_reconstruction as reconstruction

    def fake_reconstruct(source_path, stage, **kwargs):
        stage.mkdir(parents=True)
        (stage / 'model.step').write_bytes(b'test step')
        (stage / 'model.stl').write_bytes(b'test mesh')
        (stage / 'model.cad.json').write_text(json.dumps({'family': 'GENERAL_ARBITRARY_BREP'}), encoding='utf-8')
        (stage / 'model.py').write_text('# test', encoding='utf-8')
        (stage / 'validation.json').write_text(json.dumps({'status': 'OPEN_SURFACE'}), encoding='utf-8')
        return {'status': 'SUCCESS', 'candidate_kind': 'OPEN_SURFACE'}

    monkeypatch.setattr(reconstruction, 'reconstruct_arbitrary_scan', fake_reconstruct)
    original_event = store.event

    event_calls = []

    def fail_candidate_event(c, project_id, kind, detail):
        event_calls.append(kind)
        if kind == 'SCAN_CLEANING_CANDIDATE_BUILT':
            raise RuntimeError('injected candidate event failure')
        return original_event(c, project_id, kind, detail)

    monkeypatch.setattr(store, 'event', fail_candidate_event)
    sequence = iter(range(20))
    monkeypatch.setattr(mcp_server, 'ident', lambda kind: f"{kind}-{next(sequence):024x}")
    failure_result = mcp_server.scan_cleaning_confirm(project, preview['workflow_id'], preview['revision'], True,
        mesh_mask_sha256=review['mask_sha256'], proposal_sha256=preview['proposal_sha256'])
    assert failure_result['status'] == 'RECONSTRUCTION_ERROR'
    assert event_calls[-1] == 'SCAN_CLEANING_CANDIDATE_BUILT'

    with store.connect() as c:
        project_row = c.execute('SELECT revision FROM projects WHERE id=?', (project,)).fetchone()
        workflow = store.row(c, 'workflows', preview['workflow_id'], project)
        candidate_ids = {row['candidate_id'] for row in c.execute(
            'SELECT DISTINCT candidate_id FROM artifacts WHERE project_id=?', (project,)).fetchall()}
    assert project_row['revision'] == preview['revision']
    assert 'candidate_id' not in json.loads(workflow['payload'])
    assert candidate_ids == {previous}
    assert store.read_checked(project, previous_path, previous_hash) == previous_data
    candidate_step = store.path(project, f"cad/cad-{0:024x}/model.step")
    assert not candidate_step.parent.exists() or not list(candidate_step.parent.iterdir())


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_cross_protected_region_invalidates_previous_mask(tmp_path,monkeypatch):
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    v,f=mesh();path=tmp_path/'part.stl';trimesh.Trimesh(vertices=v,faces=f,process=False).export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'test scanner units')
    preview=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',cal['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    old=preview['mesh_review']['mask_sha256']
    updated=mcp_server.scan_cleaning_resume(project,preview['workflow_id'],preview['revision'],
        excluded_regions=[{'center':[-5.1,-3.1,0],'radius':.03}])
    assert updated['mesh_review']['added_face_count']==0
    result=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],updated['revision'],True,mesh_mask_sha256=old, proposal_sha256=updated['proposal_sha256'])
    assert not result['candidate_created']


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_cross_moving_planes_requires_fresh_preview(tmp_path,monkeypatch):
    _,project,_,_,_=_project_with_scans(tmp_path)
    monkeypatch.setattr(mcp_server,'_data_dir',tmp_path);monkeypatch.setattr(mcp_server,'_store_instance',None)
    v,f=mesh();path=tmp_path/'part.stl';trimesh.Trimesh(vertices=v,faces=f,process=False).export(path)
    scan=mcp_server.project_add_scan(project,str(path),3)
    cal=mcp_server.scan_set_scale(project,scan['asset_id'],scan['revision'],1.,'test scanner units')
    preview=mcp_server.symmetry_repair_propose(project,scan['asset_id'],'MIRROR_CROSS',cal['revision'],
        cross_origin=[0,0,0],normal_u=[1,0,0],normal_v=[0,1,0])
    old=preview['mesh_review']['mask_sha256']
    updated=mcp_server.scan_cleaning_resume(project,preview['workflow_id'],preview['revision'],cross_origin=[.2,0,0])
    result=mcp_server.scan_cleaning_confirm(project,preview['workflow_id'],updated['revision'],True,mesh_mask_sha256=old, proposal_sha256=updated['proposal_sha256'])
    assert not result['candidate_created']


@pytest.mark.skipif(not HAS_OCP, reason='OpenCASCADE required')
def test_cross_candidate_over_real_mcp_stdio(tmp_path):
    import anyio
    import sys
    from contextlib import asynccontextmanager
    from datetime import timedelta
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    _,project,_,_,_=_project_with_scans(tmp_path)
    v,f=mesh();path=tmp_path/'cross.stl';trimesh.Trimesh(vertices=v,faces=f,process=False).export(path)
    assert len(f) < 25_000
    reservation_attempt = tmp_path / 'gpu-reservation-attempted'
    bootstrap = f'''\
from pathlib import Path
from scan2cad_recovery.gpu_scheduler import GPUScheduler
from scan2cad_recovery import mcp_server

def reject_reservation(*args, **kwargs):
    Path({str(reservation_attempt)!r}).touch()
    raise AssertionError('small reviewed mesh attempted shared GPU reservation')

GPUScheduler.lease_vram = staticmethod(reject_reservation)
mcp_server.main()
'''
    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-c',bootstrap,'--data-dir',str(tmp_path)])
        step='stdio startup'
        with (tmp_path/'mcp-stderr.log').open('w+',encoding='utf-8',errors='replace') as server_stderr:
            try:
                @asynccontextmanager
                async def connected(phase):
                    nonlocal step
                    step=f'{phase}: stdio startup'
                    async with stdio_client(params,errlog=server_stderr) as (reader,writer):
                        async with ClientSession(reader,writer,read_timeout_seconds=timedelta(seconds=30)) as session:
                            step=f'{phase}: initialize'
                            await session.initialize()
                            yield session
                async def call(session,name,args,label=None):
                    nonlocal step
                    label=label or name
                    step=label
                    result=await session.call_tool(name,args)
                    payload=[getattr(item,'text',repr(item)) for item in result.content]
                    assert not result.isError, f'{label}: {name} returned MCP error payload {payload!r}'
                    assert payload, f'{label}: {name} returned no content'
                    try:
                        return json.loads(payload[0])
                    except (TypeError,json.JSONDecodeError) as exc:
                        raise AssertionError(f'{label}: {name} returned invalid JSON payload {payload!r}') from exc

                # Persist the proposal, then lose the stdio session before confirmation.
                async with connected('initial') as session:
                    scan=await call(session,'project_add_scan',{'project_id':project,'input_path':str(path),'expected_revision':3})
                    cal=await call(session,'scan_set_scale',{'project_id':project,'asset_id':scan['asset_id'],
                        'expected_revision':scan['revision'],'scale_mm_per_source_unit':1.,'reference_id':'test scanner units'})
                    preview=await call(session,'symmetry_repair_propose',{'project_id':project,'asset_id':scan['asset_id'],
                        'expected_revision':cal['revision'],'mode':'MIRROR_CROSS','cross_origin':[0,0,0],
                        'normal_u':[1,0,0],'normal_v':[0,1,0]})
                    args={'project_id':project,'workflow_id':preview['workflow_id'],'expected_revision':preview['revision'],
                          'mesh_mask_sha256':preview['mesh_review']['mask_sha256'],
                          'proposal_sha256':preview['proposal_sha256']}

                # A fresh server process must recover the same proposal before confirmation.
                async with connected('restarted') as session:
                    recovered=await call(session,'scan_cleaning_status',{'project_id':project,'workflow_id':args['workflow_id']})
                    assert recovered.get('status')=='REVIEW_REQUIRED', f'proposal after restart: {recovered!r}'
                    assert recovered.get('proposal',{}).get('proposal_sha256')==args['proposal_sha256'], recovered
                    assert recovered.get('proposal',{}).get('candidate_id') is None, recovered
                    refused=await call(session,'scan_cleaning_confirm',{**args,'confirmed':False},label='confirm false after restart')
                    assert refused.get('status')=='NEEDS_CONFIRMATION', f'confirmation refusal payload: {refused!r}'
                    result=await call(session,'scan_cleaning_confirm',{**args,'confirmed':True},label='confirm true after restart')
                    assert (result.get('candidate_created') and result.get('candidate_id')
                            and result.get('validation',{}).get('status')=='OPEN_SURFACE'
                            and result.get('step_path') and result.get('unknown_regions')), f'candidate confirmation payload: {result!r}'
                    built=await call(session,'scan_cleaning_status',{'project_id':project,'workflow_id':args['workflow_id']})
                    retry_args={**args,'expected_revision':result['revision'],'confirmed':True}
                    retry=await call(session,'scan_cleaning_confirm',retry_args,label='duplicate confirm after restart')
                    after_retry=await call(session,'scan_cleaning_status',{'project_id':project,'workflow_id':args['workflow_id']})
                    assert retry.get('status')=='ALREADY_BUILT' and retry.get('candidate_created') is False, retry
                    assert after_retry['proposal']['candidate_id']==built['proposal']['candidate_id']==result['candidate_id']
                    assert built['artifacts'], 'first confirmation did not record candidate artifacts'
                    assert after_retry['artifacts']==built['artifacts'], 'retry changed persisted candidate artifacts'
            except Exception as exc:
                server_stderr.flush()
                server_stderr.seek(0)
                stderr=server_stderr.read()[-4000:].strip() or '<empty>'
                raise AssertionError(f'MCP step {step} failed: {type(exc).__name__}: {exc}\nserver stderr (last 4 KB):\n{stderr}') from exc
    anyio.run(run)
    assert not reservation_attempt.exists(), 'small reviewed mesh attempted shared GPU reservation'
