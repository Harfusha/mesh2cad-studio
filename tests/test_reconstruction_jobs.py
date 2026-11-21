from __future__ import annotations

import json
import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery import api
from scan2cad_recovery.store import Store, utc

pytestmark = pytest.mark.integration


def test_reconstruction_job_pause_and_resume_uses_saved_stage(fixture_client, monkeypatch):
    client, _ = fixture_client
    project = client.post('/api/v1/projects', json={'name': 'Resumable reconstruction'}).json()
    pid = project['id']
    upload = client.post(
        f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=fixture.ply',
        content=PLY.read_bytes(), headers={'Content-Type': 'application/octet-stream'},
    )
    assert upload.status_code == 201, upload.text
    asset = upload.json()
    calibrated = client.post(
        f'/api/v1/projects/{pid}/calibrate',
        json={
            'expected_revision': 1, 'asset_id': asset['asset_id'],
            'scale_mm_per_source_unit': 1.0,
            'reference_id': 'independent-measurement', 'user_confirmed': True,
        },
    )
    assert calibrated.status_code == 200, calibrated.text

    entered_stage = threading.Event()
    continue_stage = threading.Event()
    calls = []

    class PausableEngine:
        def process_and_reconstruct(self, _source, _output, *, checkpoint_store, progress_callback, **_kwargs):
            latest = checkpoint_store.load_latest()
            calls.append(latest[0] if latest else None)
            if len(calls) == 1:
                checkpoint_store.save('scan_loaded', {'points': np.zeros((1, 3))}, {'kind': 'ply'})
                progress_callback({
                    'type': 'STAGE_COMPLETED', 'stage': 'scan_loaded',
                    'completed_stages': 1, 'total_stages': 7,
                })
                entered_stage.set()
                assert continue_stage.wait(10)
                progress_callback({
                    'type': 'STAGE_STARTED', 'stage': 'point_cloud_analyzed',
                    'completed_stages': 1, 'total_stages': 7,
                })
                pytest.fail('pause request should stop the worker at the next stage boundary')
            raise RuntimeError('RESUME_REACHED_SAVED_CHECKPOINT')

    monkeypatch.setattr(api, 'SMART_RECONSTRUCTION_AVAILABLE', True)
    monkeypatch.setattr(api, '_new_smart_gpu_engine', PausableEngine)
    created = client.post(
        f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs',
        json={
            'expected_revision': 2, 'asset_id': asset['asset_id'],
            'user_confirmed': True, 'enable_design_intent': False,
        },
    )
    assert created.status_code == 202, created.text
    job_id = created.json()['id']
    assert entered_stage.wait(5)
    duplicate = client.post(
        f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs',
        json={
            'expected_revision': 2, 'asset_id': asset['asset_id'],
            'user_confirmed': True, 'enable_design_intent': False,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()['error']['code'] == 'RECONSTRUCTION_JOB_ALREADY_RUNNING'

    paused = client.post(f'/api/v1/workflows/{job_id}/pause')
    assert paused.status_code == 200, paused.text
    continue_stage.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{job_id}').json()
        if status['status'] == 'PAUSED':
            break
        time.sleep(0.01)
    assert status['status'] == 'PAUSED'
    assert status['progress']['stage'] == 'point_cloud_analyzed'
    assert status['last_saved_stage'] == 'scan_loaded'
    events = client.get(created.json()['events_url']).json()
    assert any(event['type'] == 'RECONSTRUCTION_PAUSED' for event in events)

    resumed = client.post(f'/api/v1/workflows/{job_id}/resume')
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()['resumed_from_saved_stage'] is True
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{job_id}').json()
        if status['status'] == 'FAILED_TERMINAL':
            break
        time.sleep(0.01)
    assert calls == [None, 'scan_loaded']
    assert status['status'] == 'FAILED_TERMINAL'
    assert status['error']['code'] == 'RuntimeError'


@pytest.mark.parametrize(('control_action', 'expected_status', 'open_draft'), [
    ('pause', 'PAUSED', False), ('cancel', 'CANCELLED', False),
    ('pause', 'PAUSED', True),
])
def test_cpu_fallback_reconstruction_job_pause_and_resume_uses_saved_result(
    fixture_client, monkeypatch, control_action, expected_status, open_draft,
):
    from scan2cad_recovery import general_reconstruction

    client, root = fixture_client
    project = client.post('/api/v1/projects', json={'name': 'CPU fallback resume'}).json()
    pid = project['id']
    upload = client.post(
        f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=fixture.ply',
        content=PLY.read_bytes(), headers={'Content-Type': 'application/octet-stream'},
    )
    assert upload.status_code == 201, upload.text
    asset = upload.json()
    calibrated = client.post(
        f'/api/v1/projects/{pid}/calibrate',
        json={
            'expected_revision': 1, 'asset_id': asset['asset_id'],
            'scale_mm_per_source_unit': 1.0,
            'reference_id': 'independent-measurement', 'user_confirmed': True,
        },
    )
    assert calibrated.status_code == 200, calibrated.text

    entered_reconstruction = threading.Event()
    continue_reconstruction = threading.Event()
    calls = []
    phase_preparations = []
    open_surface_preflights = []

    def write_candidate_files(stage):
        stage.mkdir(parents=True, exist_ok=True)
        (stage / 'model.step').write_bytes(b'open surface STEP fixture')
        (stage / 'model.stl').write_bytes(b'open surface STL fixture')
        (stage / 'model.cad.json').write_text(
            '{"family":"GENERAL_ARBITRARY_BREP","schema_version":1}', encoding='utf-8',
        )
        (stage / 'model.py').write_text('# CPU fallback fixture\n', encoding='utf-8')
        (stage / 'validation.json').write_text(
            '{"status":"OPEN_SURFACE","surface_representation":"OPEN_SURFACE",'
            '"step_roundtrip_valid":true,"solid_count":0}', encoding='utf-8',
        )

    def prepare_open_surface_draft(_source, _kind, _scale, output, **_kwargs):
        open_surface_preflights.append(1)
        if not open_draft:
            raise general_reconstruction.GeneralReconstructionError('SOURCE_NOT_OPEN_SURFACE')
        checkpoint_store = _kwargs.get('checkpoint_store')
        progress_callback = _kwargs.get('progress_callback')
        if checkpoint_store and checkpoint_store.load_latest() is None:
            entered_reconstruction.set()
            assert continue_reconstruction.wait(10)
            phase_preparations.append('mesh_prepared')
            checkpoint_store.save(
                'mesh_prepared', {'vertices': np.zeros((1, 3))}, {'phase': 'prepared'},
            )
            progress_callback({
                'type': 'STAGE_COMPLETED', 'stage': 'mesh_prepared',
                'completed_stages': 2, 'total_stages': 4,
            })
        write_candidate_files(output)
        return {'unknown_regions': [], 'surface_representation': 'OPEN_SURFACE'}

    def reconstruct(_source, output, *, scale_mm, **_kwargs):
        checkpoint_store = _kwargs.get('checkpoint_store')
        progress_callback = _kwargs.get('progress_callback')
        if checkpoint_store and checkpoint_store.load_latest() is None:
            calls.append(scale_mm)
            entered_reconstruction.set()
            assert continue_reconstruction.wait(10)
            phase_preparations.append('mesh_prepared')
            checkpoint_store.save(
                'mesh_prepared', {'vertices': np.zeros((1, 3))}, {'phase': 'prepared'},
            )
            progress_callback({
                'type': 'STAGE_COMPLETED', 'stage': 'mesh_prepared',
                'completed_stages': 2, 'total_stages': 4,
            })
        write_candidate_files(output)
        return {'status': 'SUCCESS', 'candidate_kind': 'OPEN_SURFACE'}

    monkeypatch.setattr(api, 'SMART_RECONSTRUCTION_AVAILABLE', False)
    monkeypatch.setattr(api, 'CAD_RECONSTRUCTION_AVAILABLE', True)
    monkeypatch.setattr(general_reconstruction, 'prepare_open_surface_draft', prepare_open_surface_draft)
    monkeypatch.setattr(general_reconstruction, 'reconstruct_arbitrary_scan', reconstruct)
    created = client.post(
        f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs',
        json={
            'expected_revision': 2, 'asset_id': asset['asset_id'],
            'user_confirmed': True, 'enable_design_intent': False,
        },
    )
    assert created.status_code == 202, created.text
    job_id = created.json()['id']
    assert entered_reconstruction.wait(5)
    controlled = client.post(f'/api/v1/workflows/{job_id}/{control_action}')
    assert controlled.status_code == 200, controlled.text
    continue_reconstruction.set()

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(
            f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{job_id}'
        ).json()
        if status['status'] == expected_status:
            break
        time.sleep(0.01)
    assert status['status'] == expected_status
    assert status['last_saved_stage'] == 'mesh_prepared'
    assert status['result'] is None
    store = Store(root)
    with store.connect() as connection:
        workflow = connection.execute(
            'SELECT payload FROM workflows WHERE id=?', (job_id,),
        ).fetchone()
        payload = json.loads(workflow['payload'])
        assert 'cpu_fallback_result' not in payload
        assert 'cpu_fallback_output' not in payload
        assert connection.execute(
            'SELECT 1 FROM artifacts WHERE candidate_id=? LIMIT 1',
            (payload['candidate_id'],),
        ).fetchone() is None

    if control_action == 'cancel':
        assert calls == ([] if open_draft else [1.0])
        return

    resumed = client.post(f'/api/v1/workflows/{job_id}/resume')
    assert resumed.status_code == 200, resumed.text
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.get(
            f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/{job_id}'
        ).json()
        if status['status'] == 'COMPLETED':
            break
        time.sleep(0.01)
    assert status['status'] == 'COMPLETED'
    assert calls == ([] if open_draft else [1.0])
    assert phase_preparations == ['mesh_prepared']
    assert len(open_surface_preflights) == (2 if open_draft else 1)


def test_app_restart_marks_running_job_interrupted_and_resumable(fixture_client):
    client, root = fixture_client
    pid = client.post('/api/v1/projects',json={'name':'Restart recovery'}).json()['id']
    store = Store(root)
    with store.connect() as connection:
        now = utc()
        connection.execute(
            'INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
            ('wf-restart-test',pid,'SMART_GPU_RECONSTRUCTION','RUNNING','mesh_prepared',
             '{"progress":{"stage":"mesh_prepared"},"last_saved_stage":"primitives_segmented"}',now,now),
        )

    token = 'restart-test-' + ('R' * 40)
    app = api.create_app(root, token)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+token}) as reopened:
        status = reopened.get(
            f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/wf-restart-test'
        )

    assert status.status_code == 200, status.text
    assert status.json()['status'] == 'INTERRUPTED'
    assert status.json()['resume_available'] is True
    assert status.json()['last_saved_stage'] == 'primitives_segmented'
