import hashlib
import json

import pytest

import scan2cad_recovery.mcp_server as mcp_server
from scan2cad_recovery.store import Store, utc
from scan2cad_recovery.services import candidate_validation_service
from scan2cad_recovery.result_quality import build_reconstruction_assessment_from_validation
pytestmark = pytest.mark.unit


def _candidate_store(*, corrupt_step=False):
    project_id = "project-1"
    candidate_id = "candidate-1"
    step_path = "cad/candidate-1/model.step"
    lineage_path = "cad/candidate-1/lineage.json"
    step_bytes = b"verified-step-bytes"
    step_sha = hashlib.sha256(step_bytes).hexdigest()
    lineage = {
        "candidate_id": candidate_id,
        "source_asset_id": "asset-1",
        "source_sha256": "a" * 64,
        "engine": "CPU_GENERAL_RECONSTRUCTION_V1",
    }
    lineage_bytes = json.dumps(lineage).encode("utf-8")
    lineage_sha = hashlib.sha256(lineage_bytes).hexdigest()

    class Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            if isinstance(self.row, list):
                return self.row[0] if self.row else None
            return self.row

        def fetchall(self):
            return self.row

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, _params):
            if "kind='lineage.json'" in query:
                return Cursor({"relative_path": lineage_path, "sha256": lineage_sha})
            if "kind='model.step'" in query:
                return Cursor({
                    "candidate_id": candidate_id,
                    "relative_path": step_path,
                    "sha256": step_sha,
                })
            if "FROM events" in query:
                if "CAD_COMPILED" in query:
                    return Cursor([])
                return Cursor(list(store.confirmation_events))
            raise AssertionError(f"Unexpected query: {query}")

    class Store:
        def __init__(self):
            self.confirmation_events = []
            self.revision = 1

        def connect(self):
            return Connection()

        def transaction(self):
            return ConnectionContext(Connection())

        def check(self, _connection, _project_id, expected_revision):
            if expected_revision != self.revision:
                raise ValueError("PROJECT_REVISION_CONFLICT")
            return {"revision": self.revision}

        def bump(self, _connection, _project_id, expected_revision):
            self.revision = expected_revision + 1
            return self.revision

        def event(self, _connection, _project_id, event_type, detail):
            self.confirmation_events.append({
                "type": event_type,
                "payload": json.dumps(detail, sort_keys=True),
            })

        def read_checked(self, _project_id, relative_path, expected_sha):
            assert relative_path == lineage_path
            assert expected_sha == lineage_sha
            return lineage_bytes

        def verify_checked(self, _project_id, relative_path, expected_sha):
            assert relative_path == step_path
            assert expected_sha == step_sha
            if corrupt_step:
                raise ValueError("HASH_MISMATCH")

    class ConnectionContext:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self):
            return self.connection

        def __exit__(self, *_):
            return False

    store = Store()
    return store, project_id, candidate_id, step_sha


def test_candidate_validation_assessment_binds_verified_step_and_source_hashes():
    store, project_id, candidate_id, step_sha = _candidate_store()
    validation = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }

    response = candidate_validation_service.candidate_validation_response(
        store, project_id, candidate_id, validation
    )

    assessment = response["result_assessment"]
    assert response["assessment_status"] == "AVAILABLE"
    assert assessment["candidate_sha256"] == step_sha
    assert assessment["source_sha256"] == "a" * 64
    assert assessment["geometry_status"] == "VALID_BREP"
    assert assessment["user_confirmed"] is False


def test_candidate_validation_does_not_publish_assessment_for_tampered_step():
    store, project_id, candidate_id, _ = _candidate_store(corrupt_step=True)
    validation = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }

    response = candidate_validation_service.candidate_validation_response(
        store, project_id, candidate_id, validation
    )

    assert response["result_assessment"] is None
    assert response["assessment_status"] == "PROVENANCE_INCOMPLETE"


def test_mcp_cad_validate_returns_the_shared_hash_bound_assessment(monkeypatch):
    store, project_id, candidate_id, step_sha = _candidate_store()
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    monkeypatch.setattr(
        mcp_server,
        "validate_candidate_geometry",
        lambda *_: {
            "status": "VALID",
            "brep_valid": True,
            "step_roundtrip_valid": True,
            "solid_count": 1,
            "volume_mm3": 12.0,
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "_cad_candidate_unknown_regions",
        lambda *_: {"unknown_regions": [], "unknown_regions_status": "AVAILABLE"},
    )

    response = mcp_server.cad_validate(project_id, candidate_id)

    assert response["result_assessment"]["candidate_sha256"] == step_sha
    assert response["assessment_status"] == "AVAILABLE"


def test_reported_open_surface_overrides_conflicting_brep_flag():
    assessment = build_reconstruction_assessment_from_validation(
        {
            "brep_valid": True,
            "step_roundtrip_valid": True,
            "solid_count": 1,
            "volume_mm3": 12.0,
        },
        source_asset_id="asset-1",
        source_sha256="a" * 64,
        candidate_id="candidate-1",
        candidate_sha256="b" * 64,
        reported_surface=True,
    )

    assert assessment["artifact_kind"] == "MESH_PREVIEW"
    assert assessment["geometry_status"] == "FAILED"
    assert assessment["validation_status"] == "INVALID"


def test_open_surface_without_step_roundtrip_proof_stays_reviewable():
    assessment = build_reconstruction_assessment_from_validation(
        {
            "status": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242",
            "solid_count": 0,
            "step_roundtrip_valid": None,
            "volume_mm3": None,
            "brep_valid": True,
        },
        source_asset_id="asset-1",
        source_sha256="a" * 64,
        candidate_id="candidate-1",
        candidate_sha256="b" * 64,
    )

    assert assessment["artifact_kind"] == "OPEN_SURFACE_STEP"
    assert assessment["geometry_status"] == "OPEN_SURFACE"
    assert assessment["validation_status"] == "REVIEW_REQUIRED"
    assert assessment["transport_status"] == "NOT_CHECKED"


def test_open_surface_with_zero_solids_and_positive_volume_is_rejected():
    assessment = build_reconstruction_assessment_from_validation(
        {
            "status": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242",
            "solid_count": 0,
            "step_roundtrip_valid": None,
            "volume_mm3": 12.0,
        },
        source_asset_id="asset-1",
        source_sha256="a" * 64,
        candidate_id="candidate-1",
        candidate_sha256="b" * 64,
    )

    assert assessment["artifact_kind"] == "MESH_PREVIEW"
    assert assessment["geometry_status"] == "FAILED"
    assert assessment["validation_status"] == "INVALID"


def test_open_surface_with_explicit_step_roundtrip_failure_stays_failed():
    assessment = build_reconstruction_assessment_from_validation(
        {
            "status": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242",
            "step_roundtrip_valid": False,
            "solid_count": 0,
            "volume_mm3": None,
        },
        source_asset_id="asset-1",
        source_sha256="a" * 64,
        candidate_id="candidate-1",
        candidate_sha256="b" * 64,
    )

    assert assessment["artifact_kind"] == "MESH_PREVIEW"
    assert assessment["geometry_status"] == "FAILED"
    assert assessment["validation_status"] == "INVALID"
    assert assessment["transport_status"] == "STEP_ROUNDTRIP_FAILED"


def test_candidate_confirmation_persists_for_exact_verified_brep(monkeypatch):
    store, project_id, candidate_id, step_sha = _candidate_store()
    validation = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    monkeypatch.setattr(candidate_validation_service, "validate_candidate_geometry", lambda *_: validation)

    confirmed = candidate_validation_service.confirm_candidate(
        store,
        project_id,
        candidate_id,
        expected_revision=1,
        candidate_sha256=step_sha,
        validation=validation,
    )
    revalidated = candidate_validation_service.candidate_validation_response(
        store, project_id, candidate_id, validation
    )

    assert confirmed["result_assessment"]["user_confirmed"] is True
    assert revalidated["result_assessment"]["user_confirmed"] is True
    assert store.confirmation_events[0]["type"] == f"CAD_CANDIDATE_CONFIRMED:{candidate_id}"
    assert store.revision == 2


def test_candidate_confirmation_is_bound_to_geometry_and_hash(monkeypatch):
    store, project_id, candidate_id, step_sha = _candidate_store()
    valid = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }
    monkeypatch.setattr(candidate_validation_service, "validate_candidate_geometry", lambda *_: valid)
    candidate_validation_service.confirm_candidate(
        store,
        project_id,
        candidate_id,
        expected_revision=1,
        candidate_sha256=step_sha,
        validation=valid,
    )

    changed = {**valid, "volume_mm3": 13.0}
    revalidated = candidate_validation_service.candidate_validation_response(
        store, project_id, candidate_id, changed
    )

    assert revalidated["result_assessment"]["user_confirmed"] is False


def test_candidate_confirmation_refuses_hash_mismatch_and_conflicting_open_surface_metrics():
    store, project_id, candidate_id, step_sha = _candidate_store()
    valid = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }
    with pytest.raises(ValueError, match="CANDIDATE_HASH_MISMATCH"):
        candidate_validation_service.confirm_candidate(
            store,
            project_id,
            candidate_id,
            expected_revision=1,
            candidate_sha256="c" * 64,
            validation=valid,
        )

    open_surface = {
        "status": "OPEN_SURFACE",
        "surface_representation": "OPEN_SURFACE",
        "brep_valid": False,
        "step_roundtrip_valid": True,
        "solid_count": 0,
        "volume_mm3": 12.0,
    }
    with pytest.raises(ValueError, match="CANDIDATE_NOT_APPROVABLE"):
        candidate_validation_service.confirm_candidate(
            store,
            project_id,
            candidate_id,
            expected_revision=1,
            candidate_sha256=step_sha,
            validation=open_surface,
        )
    assert store.confirmation_events == []


def test_candidate_confirmation_uses_project_revision_cas():
    store, project_id, candidate_id, step_sha = _candidate_store()
    validation = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }

    with pytest.raises(ValueError, match="PROJECT_REVISION_CONFLICT"):
        candidate_validation_service.confirm_candidate(
            store,
            project_id,
            candidate_id,
            expected_revision=0,
            candidate_sha256=step_sha,
            validation=validation,
        )

    assert store.confirmation_events == []
    assert store.revision == 1


def test_candidate_confirmation_survives_store_reopen(tmp_path):
    store = Store(tmp_path)
    project_id = "project-" + "1" * 24
    candidate_id = "cad-" + "2" * 24
    step_path = f"cad/{candidate_id}/model.step"
    lineage_path = f"cad/{candidate_id}/lineage.json"
    step_bytes = b"verified-brep-step"
    step_sha = hashlib.sha256(step_bytes).hexdigest()
    lineage = {
        "candidate_id": candidate_id,
        "source_asset_id": "asset-1",
        "source_sha256": "a" * 64,
        "engine": "CPU_GENERAL_RECONSTRUCTION_V1",
    }
    lineage_bytes = json.dumps(lineage).encode("utf-8")
    store.publish(project_id, step_path, step_bytes)
    store.publish(project_id, lineage_path, lineage_bytes)
    with store.transaction() as c:
        c.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Test", 1, utc()),
        )
        c.execute(
            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            ("artifact-step", project_id, candidate_id, "model.step", step_path, step_sha, utc()),
        )
        c.execute(
            "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            ("artifact-lineage", project_id, candidate_id, "lineage.json", lineage_path,
             hashlib.sha256(lineage_bytes).hexdigest(), utc()),
        )
    validation = {
        "status": "VALID",
        "brep_valid": True,
        "step_roundtrip_valid": True,
        "solid_count": 1,
        "volume_mm3": 12.0,
    }

    confirmed = candidate_validation_service.confirm_candidate(
        store,
        project_id,
        candidate_id,
        expected_revision=1,
        candidate_sha256=step_sha,
        validation=validation,
    )
    reopened = Store(tmp_path)
    reread = candidate_validation_service.candidate_validation_response(
        reopened, project_id, candidate_id, validation
    )

    assert confirmed["revision"] == 2
    assert confirmed["result_assessment"]["user_confirmed"] is True
    assert reread["result_assessment"]["user_confirmed"] is True
