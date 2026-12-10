from __future__ import annotations

import json
from pathlib import Path
from queue import Empty, Queue
import threading
import time
from typing import Any, Callable, Literal, NoReturn

import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import PLY, project_and_import
from scan2cad_recovery import api
from scan2cad_recovery.reconstruction.errors import GeneralReconstructionError
from scan2cad_recovery.store import Store, utc

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("queued", [False, True])
def test_smart_face_budget_refusal_preserves_source_without_candidate(
    fixture_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
    queued: bool,
) -> None:
    client, workspace = fixture_client
    pid, aid = project_and_import(client)
    project = f"/api/v1/projects/{pid}"
    calibrated = client.post(f"{project}/calibrate", json={
        "expected_revision": 1, "asset_id": aid, "scale_mm_per_source_unit": 1.0,
        "reference_id": "test scale", "user_confirmed": True,
    })
    assert calibrated.status_code == 200, calibrated.text

    question = "Můžete dodat podrobnější sken?"

    class RefusedEngine:
        def process_and_reconstruct(
            self, *_args: Any, **_kwargs: Any
        ) -> dict[str, object]:
            return {
                "status": "REVIEW_REQUIRED",
                "reason_code": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "validation_reason": "BOUNDARY_GEOMETRY_CHANGED",
                "message": "SIMPLIFICATION_DEVIATION_TOO_HIGH",
                "question": question,
                "maximum_faces": 80_000,
            }

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(api, "_new_smart_gpu_engine", RefusedEngine)
    endpoint = f"{project}/smart-gpu/{'reconstruction-jobs' if queued else 'reconstruct'}"
    requested = client.post(endpoint, json={
        "expected_revision": 2, "asset_id": aid, "user_confirmed": True,
    })
    if queued:
        assert requested.status_code == 202, requested.text
        wid = requested.json()["id"]
        deadline = time.monotonic() + 10
        while True:
            state = client.get(f"{endpoint}/{wid}").json()
            if state["status"] == "FAILED_TERMINAL":
                break
            assert time.monotonic() < deadline, state
            time.sleep(0.02)
        assert state["result"] is None
        detail = state["error"]
    else:
        assert requested.status_code == 422, requested.text
        detail = requested.json()["detail"]

    assert detail["code"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
    assert detail["validation_reason"] == "BOUNDARY_GEOMETRY_CHANGED"
    assert detail["question"] == question
    assert detail["maximum_faces"] == 80_000
    store = Store(workspace)
    with store.connect() as connection:
        assert store.project(connection, pid)["revision"] == 2
        scan = store.row(connection, "assets", aid, pid)
        assert store.read_checked(pid, scan["relative_path"], scan["sha256"]) == PLY.read_bytes()
        assert not connection.execute("SELECT 1 FROM artifacts WHERE project_id=?", (pid,)).fetchone()


def test_reconstruction_jobs_queue_projects_in_order(
    fixture_client: tuple[TestClient, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, workspace = fixture_client
    jobs: dict[str, str] = {}
    releases: dict[str, threading.Event] = {}
    entered: Queue[str] = Queue()

    class ControlledEngine:
        def process_and_reconstruct(
            self,
            source: Path,
            _output: Path,
            *,
            progress_callback: Callable[[dict[str, Any]], None],
            **_kwargs: Any,
        ) -> NoReturn:
            project_id = source.parent.parent.name
            entered.put(project_id)
            if not releases[project_id].wait(15):
                raise TimeoutError("Test did not release the worker")
            progress_callback({
                "type": "STAGE_STARTED", "stage": "point_cloud_analyzed",
                "completed_stages": 1, "total_stages": 7,
            })
            raise RuntimeError("Controlled worker finished")

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(api, "_new_smart_gpu_engine", ControlledEngine)

    def job_url(project_id: str) -> str:
        return f"/api/v1/projects/{project_id}/smart-gpu/reconstruction-jobs"

    def chooser_statuses() -> dict[str, str]:
        result = client.get("/api/v1/quest/projects")
        assert result.status_code == 200, result.text
        return {row["id"]: row["reconstruction_status"] for row in result.json()["projects"]}

    projects = []
    for _ in range(5):
        pid, aid = project_and_import(client)
        calibrated = client.post(f"/api/v1/projects/{pid}/calibrate", json={
            "expected_revision": 1, "asset_id": aid,
            "scale_mm_per_source_unit": 1.0, "reference_id": "independent-measurement",
            "user_confirmed": True,
        })
        assert calibrated.status_code == 200, calibrated.text
        releases[pid] = threading.Event()
        projects.append((pid, aid))

    try:
        for index, (pid, aid) in enumerate(projects):
            request = {"expected_revision": 2, "asset_id": aid, "user_confirmed": True}
            if index == 1:
                declined = client.post(job_url(pid), json=request)
                assert declined.status_code == 409, declined.text
                assert declined.json()["error"]["code"] == "RECONSTRUCTION_JOB_ALREADY_RUNNING"
                unconfirmed = client.post(job_url(pid) + "?queue_if_busy=true",
                                          json={**request, "user_confirmed": False})
                assert unconfirmed.status_code == 409, unconfirmed.text
                assert unconfirmed.json()["error"]["code"] == "CAD_CONFIRMATION_REQUIRED"
            url = job_url(pid) + "?queue_if_busy=true"
            if index == 1:
                def forbid_full_scan_read(*_args: Any, **_kwargs: Any) -> None:
                    pytest.fail("Queue admission must verify the scan without loading it into memory")

                store = Store(workspace)
                with store.connect() as connection:
                    asset = store.row(connection, "assets", aid, pid)
                source_path = store.path(pid, asset["relative_path"])
                with monkeypatch.context() as patch:
                    patch.setattr(Store, "read_checked", forbid_full_scan_read)
                    original = source_path.read_bytes()
                    source_path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                    try:
                        refused = client.post(url, json=request)
                        assert refused.status_code == 409, refused.text
                        assert refused.json()["error"]["code"] == "REFERENCED_FILE_HASH_MISMATCH"
                    finally:
                        source_path.write_bytes(original)
                    admitted = client.post(url, json=request)
            else:
                admitted = client.post(url, json=request)
            assert admitted.status_code == 202, admitted.text
            job = admitted.json()
            assert job["status"] == ("RUNNING" if index == 0 else "QUEUED")
            assert job["project_id"] == pid
            jobs[pid] = job["id"]
            if index == 0:
                assert entered.get(timeout=5) == pid
            repeated = client.post(url, json=request)
            assert repeated.status_code == 202, repeated.text
            assert repeated.json()["id"] == job["id"]

        first, second, cancelled, fourth, fifth = (pid for pid, _ in projects)
        assert chooser_statuses() == {
            first: "RUNNING", second: "QUEUED", cancelled: "QUEUED",
            fourth: "QUEUED", fifth: "QUEUED",
        }
        assert client.get(f"{job_url(first)}/{jobs[second]}").status_code == 404
        assert client.get(f"{job_url(first)}/{jobs[second]}/events").status_code == 404
        catalog = client.get(f"/api/v1/projects/{second}/quest/workspace/catalog").json()
        queued = next(row for row in catalog["workflows"] if row["workflow_id"] == jobs[second])
        assert queued["status"] == "QUEUED"
        assert queued["asset_id"] == projects[1][1]
        assert not queued.get("result_candidate_id")

        assert client.post(f"/api/v1/workflows/{jobs[cancelled]}/cancel").json()["status"] == "CANCELLED"
        assert chooser_statuses()[cancelled] == ""
        assert client.post(f"/api/v1/workflows/{jobs[first]}/pause").json()["status"] == "PAUSE_REQUESTED"
        with pytest.raises(Empty):
            entered.get_nowait()
        for active, successor in ((first, second), (second, fourth), (fourth, fifth)):
            releases[active].set()
            assert entered.get(timeout=5) == successor
            assert chooser_statuses()[successor] == "RUNNING"

        releases[fifth].set()
        deadline = time.monotonic() + 5
        while client.get(f"{job_url(fifth)}/{jobs[fifth]}").json()["status"] == "RUNNING":
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert chooser_statuses() == {
            first: "PAUSED", second: "FAILED_TERMINAL", cancelled: "",
            fourth: "FAILED_TERMINAL", fifth: "FAILED_TERMINAL",
        }
        with pytest.raises(Empty):
            entered.get_nowait()
    finally:
        for release in releases.values():
            release.set()


def test_reconstruction_job_pause_and_resume_uses_saved_stage(
    fixture_client: tuple[TestClient, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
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
    calls: list[str | None] = []

    class PausableEngine:
        def process_and_reconstruct(
            self,
            _source: Path,
            _output: Path,
            *,
            checkpoint_store: Any,
            progress_callback: Callable[[dict[str, Any]], None],
            **_kwargs: Any,
        ) -> NoReturn:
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
    fixture_client: tuple[TestClient, Path],
    monkeypatch: pytest.MonkeyPatch,
    control_action: Literal["pause", "cancel"],
    expected_status: Literal["PAUSED", "CANCELLED"],
    open_draft: bool,
) -> None:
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
    calls: list[float] = []
    phase_preparations: list[str] = []
    open_surface_preflights: list[int] = []

    def write_candidate_files(stage: Path) -> None:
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

    def prepare_open_surface_draft(
        _source: Path, _kind: str, _scale: float, output: Path, **_kwargs: Any
    ) -> dict[str, object]:
        open_surface_preflights.append(1)
        if not open_draft:
            raise GeneralReconstructionError('SOURCE_NOT_OPEN_SURFACE')
        checkpoint_store = _kwargs.get('checkpoint_store')
        progress_callback = _kwargs.get('progress_callback')
        if checkpoint_store and checkpoint_store.load_latest() is None:
            entered_reconstruction.set()
            assert continue_reconstruction.wait(10)
            phase_preparations.append('mesh_prepared')
            checkpoint_store.save(
                'mesh_prepared', {'vertices': np.zeros((1, 3))}, {'phase': 'prepared'},
            )
            assert callable(progress_callback)
            progress_callback({
                'type': 'STAGE_COMPLETED', 'stage': 'mesh_prepared',
                'completed_stages': 2, 'total_stages': 4,
            })
        write_candidate_files(output)
        return {'unknown_regions': [], 'surface_representation': 'OPEN_SURFACE'}

    def reconstruct(
        _source: Path, output: Path, *, scale_mm: float, **_kwargs: Any
    ) -> dict[str, str]:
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
            assert callable(progress_callback)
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
    catalog = client.get(f'/api/v1/projects/{pid}/quest/workspace/catalog').json()
    completed = next(row for row in catalog['workflows'] if row['workflow_id'] == job_id)
    assert completed['asset_id'] == asset['asset_id']
    assert completed['result_candidate_id'] == status['result']['candidate_id']
    projects = client.get('/api/v1/quest/projects').json()['projects']
    assert next(row for row in projects if row['id'] == pid)['reconstruction_status'] == 'COMPLETED'
    assert calls == ([] if open_draft else [1.0])
    assert phase_preparations == ['mesh_prepared']
    assert len(open_surface_preflights) == (2 if open_draft else 1)


def test_app_restart_recovers_queued_job_and_interrupts_running_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / 'workspace'
    token = 'restart-test-' + ('R' * 40)
    with TestClient(
        api.create_app(root, token),
        base_url='http://127.0.0.1',
        headers={'Authorization': 'Bearer ' + token},
    ) as client:
        pid = client.post('/api/v1/projects',json={'name':'Restart recovery'}).json()['id']
        queued_project, queued_asset = project_and_import(client)
        calibrated = client.post(f'/api/v1/projects/{queued_project}/calibrate', json={
            'expected_revision': 1, 'asset_id': queued_asset,
            'scale_mm_per_source_unit': 1.0, 'reference_id': 'independent-measurement',
            'user_confirmed': True,
        })
        assert calibrated.status_code == 200, calibrated.text
    queued_job = 'wf-restart-queued'
    queued_request = {'expected_revision': 2, 'asset_id': queued_asset, 'user_confirmed': True}
    queued_payload = {
        'asset_id': queued_asset,
        'candidate_id': 'cad-queued-on-restart',
        'request': queued_request,
    }
    store = Store(root)
    with store.connect() as connection:
        now = utc()
        connection.execute(
            'INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
            ('wf-restart-test',pid,'SMART_GPU_RECONSTRUCTION','RUNNING','mesh_prepared',
             '{"progress":{"stage":"mesh_prepared"},"last_saved_stage":"primitives_segmented"}',now,now),
        )
        connection.execute(
            'INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
            (queued_job, queued_project, 'SMART_GPU_RECONSTRUCTION', 'QUEUED', 'scan_loaded',
             json.dumps(queued_payload), now, now),
        )

    class RestartedEngine:
        def process_and_reconstruct(
            self, source: Path, _output: Path, **_kwargs: Any
        ) -> NoReturn:
            assert source.parent.parent.name == queued_project
            raise RuntimeError('Worker recovered from queue')

    monkeypatch.setattr(api, 'SMART_RECONSTRUCTION_AVAILABLE', True)
    monkeypatch.setattr(api, '_new_smart_gpu_engine', RestartedEngine)

    app = api.create_app(root, token)
    with TestClient(app,base_url='http://127.0.0.1',headers={'Authorization':'Bearer '+token}) as reopened:
        status = reopened.get(
            f'/api/v1/projects/{pid}/smart-gpu/reconstruction-jobs/wf-restart-test'
        )
        deadline = time.monotonic() + 5
        while True:
            recovered = reopened.get(
                f'/api/v1/projects/{queued_project}/smart-gpu/reconstruction-jobs/{queued_job}'
            ).json()
            if recovered['status'] == 'FAILED_TERMINAL':
                break
            assert time.monotonic() < deadline, recovered
            time.sleep(0.01)
        assert recovered['error']['code'] == 'RuntimeError'

    assert status.status_code == 200, status.text
    assert status.json()['status'] == 'INTERRUPTED'
    assert status.json()['resume_available'] is True
    assert status.json()['last_saved_stage'] == 'primitives_segmented'
