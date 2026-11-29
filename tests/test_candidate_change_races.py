from __future__ import annotations

import json
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from scan2cad_recovery.candidate_change import CandidateChangeService
from scan2cad_recovery.store import Conflict, Store, utc
pytestmark = pytest.mark.unit


def _candidate_store(root):
    store = Store(root)
    project_id = "project-" + "1" * 24
    candidate_id = "cad-" + "2" * 24
    parameters = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 6.0,
        "pitch_x": 50.0,
        "pitch_y": 20.0,
    }
    ir = {"family": "PLATE_FOUR_HOLES", "parameters": parameters}
    lineage = {
        "candidate_id": candidate_id,
        "family": "PLATE_FOUR_HOLES",
        "schema_version": 1,
        "status": "USER_CONFIRMED",
    }
    artifacts = {
        "model.cad.json": json.dumps(ir).encode(),
        "lineage.json": json.dumps(lineage).encode(),
        "model.step": b"step",
        "model.stl": b"stl",
        "model.py": b"python",
        "validation.json": b"{}",
    }

    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "test", 0, utc()),
        )
        for kind, raw in artifacts.items():
            relative = f"cad/{candidate_id}/{kind}"
            digest = store.publish(project_id, relative, raw)
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (f"artifact-{kind}", project_id, candidate_id, kind, relative, digest, utc()),
            )
    return store, project_id, candidate_id, parameters


def test_concurrent_proposals_from_same_revision_have_one_winner(tmp_path):
    store, project_id, candidate_id, parameters = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    gate = Barrier(2)

    def propose(value):
        gate.wait(timeout=5)
        try:
            return service.propose_change(
                project_id, candidate_id, 0, "Concurrent dimension edit", {"length": value}
            )
        except Conflict as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(propose, (parameters["length"] + 1, parameters["length"] + 2)))

    winners = [result for result in results if isinstance(result, dict)]
    conflicts = [result for result in results if isinstance(result, Conflict)]
    assert len(winners) == 1
    assert winners[0]["status"] == "PROPOSAL"
    assert len(conflicts) == 1
    with store.connect() as connection:
        assert connection.execute("SELECT revision FROM projects WHERE id=?", (project_id,)).fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM workflows WHERE project_id=?", (project_id,)).fetchone()[0] == 1


def test_proposal_survives_store_reopen_and_preview_keeps_same_hash(tmp_path):
    root = tmp_path / "workspace"
    store, project_id, candidate_id, parameters = _candidate_store(root)
    proposal = CandidateChangeService(store).propose_change(
        project_id, candidate_id, 0, "Persisted proposal", {"length": parameters["length"] + 3}
    )

    reopened = Store(root)
    preview = CandidateChangeService(reopened).preview_change(
        project_id, proposal["proposal_id"], proposal["revision"]
    )

    assert preview["proposal_sha256"] == proposal["proposal_sha256"]
    assert preview["candidate_id"] == candidate_id
    assert preview["diff"]["length"] == {
        "before": parameters["length"],
        "after": parameters["length"] + 3,
    }


def test_confirm_recovers_candidate_committed_before_workflow_status(tmp_path, monkeypatch):
    store, project_id, candidate_id, parameters = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    proposal = service.propose_change(
        project_id, candidate_id, 0, "Recover interrupted confirmation", {"length": parameters["length"] + 4}
    )
    committed_candidate_id = "cad-" + "4" * 24

    def builder(pid, expected_revision, proposed_parameters, lineage):
        ir = {"family": "PLATE_FOUR_HOLES", "parameters": proposed_parameters}
        built_lineage = {**lineage, "candidate_id": committed_candidate_id, "schema_version": 1}
        docs = {
            "model.cad.json": json.dumps(ir).encode(),
            "lineage.json": json.dumps(built_lineage).encode(),
            "model.step": b"step-after-confirm",
            "model.stl": b"stl-after-confirm",
            "model.py": b"python-after-confirm",
            "validation.json": b"{}",
        }
        with real_transaction() as connection:
            for kind, raw in docs.items():
                relative = f"cad/{committed_candidate_id}/{kind}"
                digest = store.publish(pid, relative, raw)
                connection.execute(
                    "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (f"{committed_candidate_id}-{kind}", pid, committed_candidate_id, kind, relative, digest, utc()),
                )
            revision = store.bump(connection, pid, expected_revision)
        return {"candidate_id": committed_candidate_id, "revision": revision}

    real_transaction = store.transaction
    calls = 0

    @contextmanager
    def crash_before_workflow_finalize():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("simulated process interruption after CAD commit")
        with real_transaction() as connection:
            yield connection

    monkeypatch.setattr(store, "transaction", crash_before_workflow_finalize)
    with pytest.raises(RuntimeError, match="simulated process interruption"):
        service.confirm_change(
            project_id, candidate_id, proposal["revision"], proposal["proposal_id"],
            proposal["proposal_sha256"], True, builder,
        )

    monkeypatch.setattr(store, "transaction", real_transaction)

    def duplicate_build(*_args):
        pytest.fail("retry must recover the already committed candidate")

    recovered = service.confirm_change(
        project_id, candidate_id, proposal["revision"], proposal["proposal_id"],
        proposal["proposal_sha256"], True, duplicate_build,
    )

    assert recovered["status"] == "CONFIRMED"
    assert recovered["candidate_id"] == committed_candidate_id
    assert recovered["idempotent"] is True


@pytest.mark.parametrize(
    "patch",
    [
        {"length": float("nan")},
        {"length": float("inf")},
        {"length": 5001},
        {"unknown": 12},
        {},
    ],
)
def test_invalid_candidate_change_patch_is_rejected_without_revision_change(tmp_path, patch):
    store, project_id, candidate_id, _ = _candidate_store(tmp_path)

    with pytest.raises(ValueError):
        CandidateChangeService(store).propose_change(
            project_id, candidate_id, 0, "Invalid dimension change", patch
        )

    with store.connect() as connection:
        assert connection.execute("SELECT revision FROM projects WHERE id=?", (project_id,)).fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM workflows WHERE project_id=?", (project_id,)).fetchone()[0] == 0
