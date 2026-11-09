import io
import json
import numpy as np
import pytest
import trimesh

from scan2cad_recovery.general_reconstruction import prepare_open_surface_draft, GeneralReconstructionError


def open_mesh():
    mesh=trimesh.creation.icosphere(subdivisions=1,radius=5.)
    mesh.update_faces(np.arange(len(mesh.faces)-1))
    return mesh


def test_draft_preserves_open_mesh_and_labels_unknowns(tmp_path):
    import cadquery as cq
    mesh=open_mesh();source=mesh.export(file_type='stl')
    out=tmp_path/'candidate'
    result=prepare_open_surface_draft(source,'stl',1.,out)
    shape=cq.importers.importStep(str(out/'model.step')).val()
    assert shape.isValid() and len(shape.Solids())==0 and len(shape.Faces())==len(mesh.faces)
    assert result['status']=='OPEN_SURFACE' and result['unknown_regions']
    validation=json.loads((out/'validation.json').read_text())
    assert validation['status']=='OPEN_SURFACE' and validation['certified'] is False
    assert validation['volume_mm3'] is None
    assert source==mesh.export(file_type='stl')


def test_draft_rejects_point_cloud_without_filling_holes(tmp_path):
    cloud=trimesh.points.PointCloud(np.asarray(open_mesh().vertices)).export(file_type='ply')
    with pytest.raises(GeneralReconstructionError,match='TOPOLOGY_REQUIRED'):
        prepare_open_surface_draft(cloud,'ply',1.,tmp_path/'candidate')


def test_draft_rejects_nonmanifold_input(tmp_path):
    mesh=open_mesh();mesh.faces=np.vstack([mesh.faces,mesh.faces[0]])
    with pytest.raises(GeneralReconstructionError,match='NONMANIFOLD_MESH'):
        prepare_open_surface_draft(mesh.export(file_type='stl'),'stl',1.,tmp_path/'candidate')


@pytest.mark.parametrize('tamper_before', [True, False])
def test_api_reconstructs_only_verified_source_snapshot(fixture_client, monkeypatch, tamper_before):
    from scan2cad_recovery.store import Store
    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name': 'integrity'}).json()['id']
    raw = open_mesh().export(file_type='stl')
    aid = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',
        content=raw, headers={'Content-Type':'application/octet-stream'}).json()['asset_id']
    assert client.post(f'/api/v1/projects/{pid}/calibrate', json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True}).status_code == 200
    store = Store(root)
    with store.connect() as c:
        asset = store.row(c, 'assets', aid, pid)
        original = store.path(pid, asset['relative_path'])
    called = []
    class Engine:
        def process_and_reconstruct(self, path, output, **kwargs):
            called.append(True)
            original.write_bytes(b'changed during processing')
            assert path.read_bytes() == raw
            return {'status':'SURFACE_TOPOLOGY_REQUIRED'}
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.SmartGPUEngine', Engine)
    if tamper_before:
        original.write_bytes(b'changed before processing')
    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})
    assert response.status_code == (409 if tamper_before else 422)
    assert bool(called) is not tamper_before
    with store.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM artifacts WHERE project_id=?',(pid,)).fetchone()[0] == 0


def test_api_publishes_open_surface_as_reviewable_draft(fixture_client,monkeypatch):
    client,root=fixture_client
    pid=client.post('/api/v1/projects',json={'name':'Otevřený povrch'}).json()['id']
    source=open_mesh().export(file_type='stl')
    upload=client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',content=source,
                       headers={'Content-Type':'application/octet-stream'}).json()
    aid=upload['asset_id']
    assert client.post(f'/api/v1/projects/{pid}/calibrate',json={'expected_revision':1,'asset_id':aid,
        'scale_mm_per_source_unit':1.,'reference_id':'test units','user_confirmed':True}).status_code==200
    class OpenEngine:
        def process_and_reconstruct(self,*args,**kwargs):return {'status':'OPEN_SURFACE'}
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.SmartGPUEngine',OpenEngine)
    response=client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct',json={
        'expected_revision':2,'asset_id':aid,'user_confirmed':True})
    assert response.status_code==201,response.text
    data=response.json()
    assert data['validation']['status']=='OPEN_SURFACE'
    assert data['validation']['unknown_regions'] and data['validation']['volume_mm3'] is None
    assert 'model.step' in data['artifacts']
    checked=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/validate")
    assert checked.status_code==200 and checked.json()['status']=='OPEN_SURFACE'
    assert checked.json()['solid_count']==0 and checked.json()['solids_count']==0
    assert checked.json()['volume_mm3'] is None
    preview=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/preview").json()
    assert preview['frame_id']=='SCAN_CALIBRATED'
    assert preview['bounds']['extents']==pytest.approx(open_mesh().extents)
    derived=client.post(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/derived-source",
                        json={'expected_revision':data['revision']})
    assert derived.status_code==200,derived.text
    assert derived.json()['source_kind']=='DERIVED_CAD' and derived.json()['unknown_regions']
    from scan2cad_recovery.store import Store
    store=Store(root)
    with store.connect() as c:
        asset=store.row(c,'assets',aid,pid)
        assert store.read_checked(pid,asset['relative_path'],asset['sha256'])==source
        step=store.row(c,'artifacts',data['artifacts']['model.step']['id'],pid)
    store.path(pid,step['relative_path']).write_bytes(b'tampered')
    corrupt=client.get(f"/api/v1/projects/{pid}/cad/candidates/{data['candidate_id']}/validate")
    assert corrupt.status_code==409


def test_open_surface_draft_over_real_mcp_stdio(tmp_path):
    import anyio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    path=tmp_path/'open.stl';open_mesh().export(path); original=path.read_bytes()
    async def run():
        params=StdioServerParameters(command=sys.executable,args=['-m','scan2cad_recovery.mcp_server',
                                                                    '--data-dir',str(tmp_path/'store')])
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                await session.initialize()
                async def call(name,args):
                    result=await session.call_tool(name,args)
                    assert not result.isError
                    return json.loads(result.content[0].text)
                result=await call('scan_to_cad',{'input_path':str(path),
                    'scale_mm_per_source_unit':1.,'reference_id':'test scanner units'})
                assert result['status']=='REVIEW_REQUIRED', result
                assert result['validation']['status']=='OPEN_SURFACE' and result['unknown_regions']
                assert result['artifacts']['model.step']['path']
                checked=await call('cad_validate',{'project_id':result['project_id'],
                    'candidate_id':result['candidate_id']})
                assert checked['status']=='OPEN_SURFACE', checked
                assert checked['brep_valid'] is True and checked['solids_count']==0
                assert checked['volume_mm3'] is None
                assert path.read_bytes()==original
    anyio.run(run)


def test_open_surface_draft_in_browser(tmp_path):
    import os
    import socket
    import subprocess
    import sys
    import time
    import httpx
    from conftest import ROOT, find_chrome
    playwright=pytest.importorskip('playwright.sync_api');chrome=find_chrome()
    if not chrome:pytest.skip('Chromium unavailable')
    source=tmp_path/'open.stl';open_mesh().export(source)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env={**os.environ,'SCAN2CAD_SESSION_TOKEN':'open-draft-ui-'+'x'*40,'PYTHONPATH':str(ROOT)}
    server=subprocess.Popen([sys.executable,'-m','scan2cad_recovery.server','--data-dir',str(tmp_path/'store'),
        '--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        base=f'http://127.0.0.1:{port}'
        for _ in range(100):
            try:
                if httpx.get(base+'/health',timeout=1,trust_env=False).status_code==200:break
            except httpx.TransportError:pass
            time.sleep(.1)
        else:pytest.fail('server did not start')
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=chrome,headless=True)
            page=browser.new_page(accept_downloads=True);page.goto(base+'/studio/')
            page.locator('#wizard-file-input').set_input_files(str(source))
            page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
            page.reload();page.locator('#wizard-saved-projects > summary').click()
            page.wait_for_function("document.querySelector('#wizard-project-select').options.length > 1")
            page.locator('#wizard-project-select').select_option(index=1)
            page.wait_for_function("document.querySelector('#wizard-scan-select').options.length > 1")
            page.locator('#wizard-scan-select').select_option(index=1);page.locator('#wizard-open-scan').click()
            page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
            page.locator('.scale-preset-btn[data-unit="mm"]').click()
            page.locator('#wizard-run-btn').click()
            page.wait_for_function("document.querySelector('#wizard-step-4').style.display!=='none'",timeout=90000)
            assert 'otevřený povrch' in page.locator('#wizard-success-desc').inner_text()
            assert 'neznámá' in page.locator('#wizard-success-desc').inner_text()
            assert page.get_by_role('button',name='2D DXF Výkres (.dxf)').count()==0
            assert 'nejde o parametrický model' in page.locator('#wizard-downloads-grid').inner_text()
            button=page.get_by_role('button',name='Otevřený povrch (STEP)')
            with page.expect_download() as downloaded:button.click()
            step=tmp_path/'draft.step';downloaded.value.save_as(step)
            import cadquery as cq
            shape=cq.importers.importStep(str(step)).val()
            assert shape.isValid() and len(shape.Solids())==0 and len(shape.Faces())==len(open_mesh().faces)
            page.reload();page.locator('#wizard-saved-projects > summary').click()
            page.wait_for_function("document.querySelector('#wizard-project-select').options.length > 1")
            page.locator('#wizard-project-select').select_option(index=1)
            page.wait_for_function("document.querySelector('#wizard-scan-select').options.length > 1")
            page.locator('#wizard-scan-select').select_option(index=1);page.locator('#wizard-open-scan').click()
            page.wait_for_function("document.querySelector('#wizard-step-2').style.display!=='none'")
            assert page.locator('#wizard-scale-entry').count()==1 and page.locator('#wizard-scale-entry').is_hidden()
            assert 'Měřítko je uložené' in page.locator('#calibration-report').text_content()
            assert page.locator('#wizard-run-btn').is_enabled()
            source2=tmp_path/'other-open.stl';source2.write_bytes(source.read_bytes())
            page.locator('#wizard-change-file-btn').click()
            page.locator('#wizard-file-input').set_input_files(str(source2))
            page.wait_for_function("document.querySelector('#wizard-scale-entry') && !document.querySelector('#wizard-scale-entry').hidden")
            assert page.locator('#wizard-run-btn').is_disabled()
            assert page.locator('.scale-preset-btn[aria-pressed="true"]').count()==0
            page.reload()
            page.locator('#wizard-saved-projects > summary').click()
            page.wait_for_function("document.querySelector('#wizard-project-select').options.length > 1")
            page.locator('#wizard-project-select').select_option(index=1)
            page.wait_for_function("document.querySelector('#wizard-model-select').options.length > 1")
            page.locator('#wizard-model-select').select_option(index=1)
            page.route('**/validate',lambda route:route.fulfill(status=200,content_type='application/json',body='{"status":"INVALID"}'))
            page.locator('#wizard-open-model').click()
            page.wait_for_function("document.querySelector('#wizard-saved-status').textContent.includes('nepodařilo ověřit')")
            assert page.locator('#wizard-step-1').is_visible()
            page.unroute('**/validate')
            page.locator('#wizard-open-model').click()
            page.wait_for_function("document.querySelector('#wizard-step-4').style.display!=='none'",timeout=60000)
            assert 'otevřený povrch' in page.locator('#wizard-success-desc').inner_text()
            assert page.get_by_role('button',name='Otevřený povrch (STEP)').count()==1
            page.locator('#advanced-tools-section > summary').click()
            page.locator('#refresh-candidates').click()
            page.wait_for_function("document.querySelector('#candidate-list').options.length > 1")
            page.locator('#candidate-list').select_option(index=1)
            page.locator('#load-candidate').click()
            page.wait_for_function("document.querySelector('#lineage').textContent.includes('otevřený povrch')")
            assert 'CANDIDATE_REQUIRES_REVIEW' not in page.locator('#lineage').inner_text()
            assert page.locator('#rebuild').is_disabled()
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


def test_large_open_mesh_preflights_before_expensive_gpu_engine(tmp_path, monkeypatch):
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / 'open.stl'
    source.write_bytes(open_mesh().export(file_type='stl'))
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.OPEN_SURFACE_PREFLIGHT_BYTES', 1, raising=False)
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.load_scan',
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            RuntimeError('GPU analysis must not run for an open mesh')))

    result = None
    try:
        result = SmartGPUEngine().process_and_reconstruct(source, tmp_path / 'candidate', scale_mm=1.0)
    except RuntimeError as exc:
        assert str(exc) == 'GPU analysis must not run for an open mesh'

    assert result is not None, 'large open mesh must bypass expensive GPU analysis'
    assert result['status'] == 'OPEN_SURFACE_DRAFT'
    assert result['unknown_regions']
    assert (tmp_path / 'candidate' / 'model.step').is_file()


def test_api_publishes_large_open_preflight_draft_with_safe_validation(fixture_client, monkeypatch):
    import hashlib
    from scan2cad_recovery.store import Store

    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name': 'Open surface preflight'}).json()['id']
    source = open_mesh().export(file_type='stl')
    upload = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=open.stl',
                         content=source, headers={'Content-Type': 'application/octet-stream'}).json()
    aid = upload['asset_id']
    calibrated = client.post(f'/api/v1/projects/{pid}/calibrate', json={
        'expected_revision': 1, 'asset_id': aid, 'scale_mm_per_source_unit': 1.0,
        'reference_id': 'Creality Ferret confirmed units', 'user_confirmed': True})
    assert calibrated.status_code == 200

    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.OPEN_SURFACE_PREFLIGHT_BYTES', 1)
    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.load_scan',
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            RuntimeError('GPU analysis must not run for an open mesh')))
    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct', json={
        'expected_revision': 2, 'asset_id': aid, 'user_confirmed': True})

    assert response.status_code == 201, response.text
    candidate = response.json()
    assert candidate['validation']['status'] == 'OPEN_SURFACE'
    assert candidate['validation']['volume_mm3'] is None
    assert candidate['validation']['unknown_regions']
    assert 'model.step' in candidate['artifacts']
    checked = client.get(f"/api/v1/projects/{pid}/cad/candidates/{candidate['candidate_id']}/validate")
    assert checked.status_code == 200
    assert checked.json()['status'] == 'OPEN_SURFACE'
    assert checked.json()['solids_count'] == 0
    assert checked.json()['volume_mm3'] is None
    with Store(root).connect() as connection:
        stored = connection.execute('SELECT sha256 FROM assets WHERE id=?', (aid,)).fetchone()
        assert stored['sha256'] == hashlib.sha256(source).hexdigest()
