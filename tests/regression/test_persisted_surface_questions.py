"""Surface clarification answers remain typed and resume their bound workflow."""
from __future__ import annotations

import json
import hashlib
import sys
from pathlib import Path
from types import ModuleType

import pytest

from scan2cad_recovery.store import Store, ident
import scan2cad_recovery.mcp_server as ms


@pytest.fixture
def pending_surface_question(tmp_path, monkeypatch):
    store = Store(tmp_path / "workspace")
    monkeypatch.setattr(ms, "_store_instance", store)
    project_id, workflow_id, question_id = "project-question", "workflow-question", "question-surface"
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Question test", 1, "now"),
        )
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            ("asset-1", project_id, "ply", "raw/asset-1.ply", "abc", "scan.ply", "now"),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (workflow_id, project_id, "REVERSE_ENGINEERING", "WAITING_FOR_INPUT", "ASK_USER",
             json.dumps({"next_action": "ASK_USER", "scan_to_cad": {"asset_id": "asset-1", "asset_sha256": "abc"}}), "now", "now"),
        )
        connection.execute(
            "INSERT INTO questions(id,project_id,workflow_id,prompt,status,options,created_at) VALUES(?,?,?,?,?,?,?)",
            (question_id, project_id, workflow_id, "Jak naložit s neúplnou plochou?", "PENDING",
             json.dumps({"field": "surface_topology", "asset_id": "asset-1", "asset_sha256": "abc"}), "now"),
        )
    return store, project_id, workflow_id, question_id


def test_surface_answer_rejects_invalid_value_without_resuming(pending_surface_question):
    store, project_id, workflow_id, question_id = pending_surface_question

    result = ms.question_resolve(
        project_id, question_id,
        json.dumps({"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 0}),
    )

    assert result["status"] == "INVALID_ANSWER"
    with store.connect() as connection:
        assert connection.execute("SELECT status FROM questions WHERE id=?", (question_id,)).fetchone()[0] == "PENDING"
        workflow = connection.execute("SELECT status,current_step FROM workflows WHERE id=?", (workflow_id,)).fetchone()
        assert tuple(workflow) == ("WAITING_FOR_INPUT", "ASK_USER")


def test_surface_answer_rejects_changed_source_hash(pending_surface_question):
    store, project_id, workflow_id, question_id = pending_surface_question
    with store.transaction() as connection:
        connection.execute("UPDATE assets SET sha256='changed' WHERE id='asset-1'")

    result = ms.question_resolve(
        project_id, question_id,
        json.dumps({"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 2.4}),
    )

    assert result["status"] == "SOURCE_CHANGED"
    with store.connect() as connection:
        assert connection.execute("SELECT status FROM questions WHERE id=?", (question_id,)).fetchone()[0] == "PENDING"
        assert connection.execute("SELECT status FROM workflows WHERE id=?", (workflow_id,)).fetchone()[0] == "WAITING_FOR_INPUT"


def test_add_scan_answer_requires_confirmed_merge_containing_original_source(pending_surface_question):
    store, project_id, workflow_id, question_id = pending_surface_question
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            ("asset-2", project_id, "ply", "raw/asset-2.ply", "def", "second-scan.ply", "now"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            ("asset-2", project_id, 1.0, "known gauge", "now"),
        )

    result = ms.question_resolve(
        project_id, question_id,
        json.dumps({"intent": "ADD_SCAN", "asset_id": "asset-2"}),
    )

    assert result["status"] == "REGISTRATION_REQUIRED"
    assert result["workflow_id"] == workflow_id
    with store.connect() as connection:
        question = connection.execute("SELECT status FROM questions WHERE id=?", (question_id,)).fetchone()
        workflow = connection.execute("SELECT status,current_step FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    assert question["status"] == "PENDING"
    assert tuple(workflow) == ("WAITING_FOR_INPUT", "ASK_USER")


def test_surface_answer_is_persisted_as_user_assertion_and_resumes_same_workflow(pending_surface_question):
    store, project_id, workflow_id, question_id = pending_surface_question
    answer = {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 2.4}

    result = ms.question_resolve(project_id, question_id, json.dumps(answer))

    assert result["status"] == "RESOLVED"
    assert result["workflow_id"] == workflow_id
    with store.connect() as connection:
        question = connection.execute("SELECT status,answer FROM questions WHERE id=?", (question_id,)).fetchone()
        workflow = connection.execute("SELECT status,current_step,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    assert question["status"] == "RESOLVED"
    assert json.loads(question["answer"]) == answer
    assert workflow["status"] == "RUNNING"
    assert workflow["current_step"] == "RESUME_SCAN_TO_CAD"
    payload = json.loads(workflow["payload"])
    assert payload["resolved_questions"][question_id] == answer
    assert payload["answer_provenance"][question_id] == "USER_ASSERTED_NOT_VERIFIED"


def test_http_surface_answer_uses_typed_same_workflow_contract(tmp_path):
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    data_dir = tmp_path / "api-workspace"
    store = Store(data_dir)
    project_id, workflow_id, question_id = "api-project", "api-workflow", "api-question"
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "API question test", 1, "now"),
        )
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            ("api-asset", project_id, "ply", "raw/api-asset.ply", "api-sha", "scan.ply", "now"),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (workflow_id, project_id, "REVERSE_ENGINEERING", "WAITING_FOR_INPUT", "ASK_USER",
             json.dumps({"next_action": "ASK_USER", "scan_to_cad": {"asset_id": "api-asset", "asset_sha256": "api-sha"}}), "now", "now"),
        )
        connection.execute(
            "INSERT INTO questions(id,project_id,workflow_id,prompt,status,options,created_at) VALUES(?,?,?,?,?,?,?)",
            (question_id, project_id, workflow_id, "Jak naložit s neúplnou plochou?", "PENDING",
             json.dumps({"field": "surface_topology", "asset_id": "api-asset", "asset_sha256": "api-sha"}), "now"),
        )

    token = "surface-question-api-test-token-1234567890"
    client = TestClient(create_app(data_dir, token), base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}
    invalid = client.post(
        f"/api/v1/questions/{question_id}/resolve",
        json={"answer": json.dumps({"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 0})},
        headers=headers,
    )
    assert invalid.status_code == 422
    with store.connect() as connection:
        assert connection.execute("SELECT status FROM questions WHERE id=?", (question_id,)).fetchone()[0] == "PENDING"
        assert connection.execute("SELECT status FROM workflows WHERE id=?", (workflow_id,)).fetchone()[0] == "WAITING_FOR_INPUT"

    answer = {"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 2.4}
    resolved = client.post(
        f"/api/v1/questions/{question_id}/resolve",
        json={"answer": json.dumps(answer)},
        headers=headers,
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["next_action"] == "RESUME_SCAN_TO_CAD"
    with store.connect() as connection:
        question = connection.execute("SELECT status,answer FROM questions WHERE id=?", (question_id,)).fetchone()
        workflow = connection.execute("SELECT status,current_step,payload FROM workflows WHERE id=?", (workflow_id,)).fetchone()
    assert question["status"] == "RESOLVED"
    assert json.loads(question["answer"]) == answer
    assert workflow["status"] == "RUNNING"
    assert workflow["current_step"] == "RESUME_SCAN_TO_CAD"
    payload = json.loads(workflow["payload"])
    assert payload["resolved_questions"][question_id] == answer
    assert payload["answer_provenance"][question_id] == "USER_ASSERTED_NOT_VERIFIED"


def test_scan_to_cad_persists_topology_question_on_a_bound_workflow(tmp_path, monkeypatch):
    assert "RESUME_SCAN_TO_CAD" in ms.mcp.instructions
    store = Store(tmp_path / "scan-workspace")
    monkeypatch.setattr(ms, "_store_instance", store)
    project_id, asset_id = ident("project"), ident("asset")
    source = (
        b"ply\nformat ascii 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
        b"0 0 0\n1 0 0\n0 1 0\n"
    )
    relative_path = f"raw/{asset_id}.ply"
    source_path = store.path(project_id, relative_path)
    source_path.parent.mkdir(parents=True, exist_ok=True)
    source_path.write_bytes(source)
    additional_source = source.replace(b"0 0 0", b"0 0 0.2", 1)
    additional_id = ident("asset")
    additional_rel_path = f"raw/{additional_id}.ply"
    additional_path = store.path(project_id, additional_rel_path)
    additional_path.parent.mkdir(parents=True, exist_ok=True)
    additional_path.write_bytes(additional_source)
    with store.transaction() as connection:
        connection.execute("INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                           (project_id, "Topology question", 1, "now"))
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "ply", relative_path, hashlib.sha256(source).hexdigest(), "scan.ply", "now"),
        )
        connection.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                           (asset_id, project_id, 1.0, "known gauge", "now"))
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (additional_id, project_id, "ply", additional_rel_path,
             hashlib.sha256(additional_source).hexdigest(), "additional-scan.ply", "now"),
        )

    class TopologyBlockedEngine:
        def __init__(self):
            self.calls = 0
            self.scales = []

        def process_and_reconstruct(self, source_path, output_dir, *, scale_mm, enable_design_intent):
            self.calls += 1
            self.scales.append(scale_mm)
            return {"status": "SURFACE_TOPOLOGY_REQUIRED", "question": "Je otvor záměrný, nebo chybí sken?"}

    engine = TopologyBlockedEngine()
    monkeypatch.setattr(ms, "_new_smart_gpu_engine", lambda: engine)
    result = ms.scan_to_cad(project_id=project_id, asset_id=asset_id, expected_revision=1)

    assert result["status"] == "SURFACE_TOPOLOGY_REQUIRED"
    assert result["workflow_id"] and result["question_id"]
    question = result["pending_question"]
    assert question["options"]["field"] == "surface_topology"
    assert question["options"]["asset_id"] == asset_id
    assert question["options"]["asset_sha256"] == hashlib.sha256(source).hexdigest()
    repeated = ms.scan_to_cad(project_id=project_id, asset_id=asset_id, expected_revision=1)
    assert repeated["workflow_id"] == result["workflow_id"]
    assert repeated["question_id"] == result["question_id"]
    pending = ms.question_get_pending(project_id, asset_id)
    assert any(item["id"] == result["question_id"] for item in pending["pending_questions"])
    with store.connect() as connection:
        workflow = connection.execute("SELECT status,current_step FROM workflows WHERE id=?",
                                      (result["workflow_id"],)).fetchone()
    assert tuple(workflow) == ("WAITING_FOR_INPUT", "ASK_USER")

    rejected = ms.question_resolve(
        project_id, result["question_id"],
        json.dumps({"intent": "ADD_SCAN", "asset_id": additional_id}),
    )
    assert rejected["status"] == "INVALID_ANSWER"
    assert rejected["required"]["asset_id"] == "calibrated confirmed merge containing the original scan"
    assert ms.question_get_pending(project_id, asset_id)["pending_questions"]
    waiting_before_calibration = ms.workflow_get_status(project_id)["workflows"][0]
    assert waiting_before_calibration["status"] == "WAITING_FOR_INPUT"
    with store.transaction() as connection:
        connection.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                           (additional_id, project_id, 1.0, "known gauge", "now"))

    unregistered = ms.question_resolve(
        project_id, result["question_id"],
        json.dumps({"intent": "ADD_SCAN", "asset_id": additional_id}),
    )
    assert unregistered["status"] == "REGISTRATION_REQUIRED"
    assert ms.question_get_pending(project_id, asset_id)["pending_questions"]

    merged_id = ident("asset")
    merged_source = (
        b"ply\nformat ascii 1.0\nelement vertex 6\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
        b"0 0 0\n1 0 0\n0 1 0\n0 0 0.2\n1 0 0.2\n0 1 0.2\n"
    )
    merged_digest = hashlib.sha256(merged_source).hexdigest()
    merged_rel_path = f"raw/{merged_id}.ply"
    merged_path = store.path(project_id, merged_rel_path)
    merged_path.parent.mkdir(parents=True, exist_ok=True)
    merged_path.write_bytes(merged_source)
    registration_id = ident("workflow")
    identity = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    registration_payload = {
        "status": "CONFIRMED",
        "derived_asset_id": merged_id,
        "derived_sha256": merged_digest,
        "sources": [
            {"asset_id": asset_id, "sha256": hashlib.sha256(source).hexdigest(), "original_name": "scan.ply"},
            {"asset_id": additional_id, "sha256": hashlib.sha256(additional_source).hexdigest(), "original_name": "additional-scan.ply"},
        ],
        "transforms": [identity, identity],
        "unknown_regions": [],
    }
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (merged_id, project_id, "ply", merged_rel_path, merged_digest, "registered-merge.ply", "now"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (merged_id, project_id, 1.0, "known gauge", "now"),
        )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (registration_id, project_id, "MULTISCAN_REGISTRATION", "CONFIRMED", "CONFIRMED",
             json.dumps(registration_payload), "now", "now"),
        )

    resolved = ms.question_resolve(
        project_id, result["question_id"],
        json.dumps({"intent": "ADD_SCAN", "asset_id": merged_id}),
    )
    assert resolved["workflow_id"] == result["workflow_id"]
    assert resolved["next_action"] == "RESUME_SCAN_TO_CAD"
    resumed = next(
        workflow for workflow in ms.workflow_get_status(project_id)["workflows"]
        if workflow["id"] == result["workflow_id"]
    )
    assert resumed["id"] == result["workflow_id"] and resumed["status"] == "RUNNING"
    assert resumed["current_step"] == "RESUME_SCAN_TO_CAD"
    assert resumed["payload"]["answer_provenance"][result["question_id"]] == "USER_ASSERTED_NOT_VERIFIED"

    retried = ms.scan_to_cad(
        project_id=project_id, expected_revision=resolved["revision"],
        workflow_id=result["workflow_id"],
    )
    assert retried["workflow_id"] == result["workflow_id"]
    assert retried["asset_id"] == merged_id
    assert retried["question_id"] != result["question_id"]
    waiting = next(
        workflow for workflow in ms.workflow_get_status(project_id)["workflows"]
        if workflow["id"] == result["workflow_id"]
    )
    assert waiting["id"] == result["workflow_id"] and waiting["status"] == "WAITING_FOR_INPUT"
    assert waiting["payload"]["resolved_questions"][result["question_id"]]["asset_id"] == merged_id
    assert waiting["payload"]["scan_to_cad"]["asset_id"] == merged_id

    dimension_question_id = retried["question_id"]
    dimension_answer = ms.question_resolve(
        project_id, dimension_question_id,
        json.dumps({"intent": "KNOWN_DIMENSION", "feature": "THICKNESS", "value_mm": 5.2}),
    )
    dimension_retry = ms.scan_to_cad(
        project_id=project_id, expected_revision=dimension_answer["revision"],
        workflow_id=result["workflow_id"],
    )
    assert dimension_retry["workflow_id"] == result["workflow_id"]
    opened_question_id = dimension_retry["question_id"]
    opened_answer = ms.question_resolve(
        project_id, opened_question_id,
        json.dumps({"intent": "INTENTIONAL_OPEN_BOUNDARY", "details": "Hrana zůstává otevřená."}),
    )
    assert opened_answer["workflow_id"] == result["workflow_id"]

    def prepare_open_surface_draft(raw, kind, scale_mm, output_dir):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "model.step").write_bytes(b"open-surface-step")
        (output_dir / "model.cad.json").write_text(
            json.dumps({"family": "GENERAL_ARBITRARY", "parameters": {}}),
            encoding="utf-8",
        )
        (output_dir / "validation.json").write_text(
            json.dumps({
                "surface_representation": "OPEN_SURFACE",
                "step_roundtrip_valid": None,
                "solid_count": 0,
            }), encoding="utf-8",
        )
        return {"unknown_regions": [], "observed_open_boundaries": [],
                "surface_representation": "OPEN_SURFACE", "metrology": {}}

    general_reconstruction = ModuleType("scan2cad_recovery.general_reconstruction")
    general_reconstruction.GeneralReconstructionError = type("GeneralReconstructionError", (Exception,), {})
    general_reconstruction.prepare_open_surface_draft = prepare_open_surface_draft
    monkeypatch.setitem(sys.modules, "scan2cad_recovery.general_reconstruction", general_reconstruction)
    monkeypatch.setattr(ms, "build_reconstruction_assessment_from_validation",
                        lambda *args, **kwargs: {"status": "USER_ASSERTED_NOT_VERIFIED"})
    monkeypatch.setattr(ms, "cad_validate", lambda project_id, candidate_id: {"status": "OPEN_SURFACE"})
    open_candidate = ms.scan_to_cad(
        project_id=project_id, expected_revision=opened_answer["revision"],
        workflow_id=result["workflow_id"],
    )
    assert open_candidate["status"] == "REVIEW_REQUIRED"
    assert engine.calls == 4
    assert engine.scales == [1.0, 1.0, 1.0, 1.0]
    lineage = json.loads(Path(open_candidate["artifacts"]["lineage.json"]["path"]).read_text(encoding="utf-8"))
    assert lineage["user_assertions"][opened_question_id] == {
        "answer": {"details": "Hrana zůstává otevřená.", "intent": "INTENTIONAL_OPEN_BOUNDARY"},
        "provenance": "USER_ASSERTED_NOT_VERIFIED",
    }
    assert lineage["user_assertions"][result["question_id"]] == {
        "answer": {"asset_id": merged_id, "intent": "ADD_SCAN"},
        "provenance": "USER_ASSERTED_NOT_VERIFIED",
    }
    assert lineage["multiscan_provenance"]["source_asset_ids"] == [asset_id, additional_id]
    assert lineage["user_assertions"][dimension_question_id] == {
        "answer": {"feature": "THICKNESS", "intent": "KNOWN_DIMENSION", "value_mm": 5.2},
        "provenance": "USER_ASSERTED_NOT_VERIFIED",
    }
    assert open_candidate["review_constraints"] == [{
        "question_id": dimension_question_id,
        "feature": "THICKNESS",
        "value_mm": 5.2,
        "status": "USER_ASSERTED_NOT_VERIFIED",
        "application": "REVIEW_ONLY",
    }]
    assert lineage["review_constraints"] == open_candidate["review_constraints"]
    assert lineage["surface_representation"] == "OPEN_SURFACE"
    validation = json.loads(Path(open_candidate["artifacts"]["validation.json"]["path"]).read_text(encoding="utf-8"))
    assert validation["user_assertions"] == lineage["user_assertions"]
    assert validation["review_constraints"] == open_candidate["review_constraints"]
    with store.connect() as connection:
        completed_workflow = connection.execute(
            "SELECT status,current_step,payload FROM workflows WHERE id=?", (result["workflow_id"],),
        ).fetchone()
    assert completed_workflow["status"] == "REVIEW_REQUIRED"
    assert completed_workflow["current_step"] == "candidate_review"
    completed_payload = json.loads(completed_workflow["payload"])
    assert completed_payload["candidate_id"] == open_candidate["candidate_id"]
    assert completed_payload["candidate_revision"] == open_candidate["revision"]
    assert completed_payload["next_action"] == "REVIEW_CAD_CANDIDATE"
    assert completed_payload["candidate_artifacts"]["lineage.json"]["sha256"] == open_candidate["artifacts"]["lineage.json"]["sha256"]
