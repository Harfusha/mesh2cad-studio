import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery.candidate_change import CandidateChangeService
from scan2cad_recovery.store import Conflict, Corrupt, Store, utc
import scan2cad_recovery.mcp_server as mcp_server
pytestmark = pytest.mark.integration


def test_studio_exposes_hash_bound_copilot_review_actions():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    script = (root / "web" / "app.ts").read_text(encoding="utf-8")
    message_actions = (root / "web" / "app" / "copilot-message-actions.mts").read_text(encoding="utf-8")
    preview_source = (root / "web" / "app" / "copilot-change-preview.mts").read_text(encoding="utf-8")
    actions_source = (root / "web" / "app" / "copilot-change-actions.mts").read_text(encoding="utf-8")

    assert 'id="copilot-change-review"' in html
    assert 'id="copilot-change-diff"' in html
    assert 'id="copilot-change-confirm"' in html
    assert 'id="copilot-change-reject"' in html
    assert "./app/copilot-message-actions.mjs" in script
    assert 'response.action === "PROPOSAL"' in message_actions
    assert "proposal_sha256: pending.proposalSha256" in actions_source
    assert "confirmed: true" in actions_source
    assert "copilot-change-preview.mjs" in script
    assert "createCopilotChangePreviewRenderer" in preview_source
    assert "dependencies.setSelectedCandidateId(result.candidate_id)" in actions_source


def _candidate_store(root, omit_family=False):
    store = Store(root)
    project_id = "project-" + "1" * 24
    candidate_id = "cad-" + "2" * 24
    asset_id = "asset-" + "3" * 24
    source = b"verified source scan"
    source_sha = store.publish(project_id, f"raw/{asset_id}.ply", source)
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "test", 0, utc()),
        )
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "ply", f"raw/{asset_id}.ply", source_sha, "scan.ply", utc()),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (asset_id, project_id, 1.0, "scale-ref", utc()),
        )
    params = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "hole_diameter": 6.0,
        "pitch_x": 50.0,
        "pitch_y": 20.0,
    }
    ir = {"parameters": {k: {"value": v} for k, v in params.items()}}
    lineage = {
        "candidate_id": candidate_id,
        "source_asset_id": asset_id,
        "source_sha256": source_sha,
        "registration_sha256": None,
        "schema_version": 1,
        "status": "USER_CONFIRMED",
    }
    if not omit_family:
        ir["family"] = "PLATE_FOUR_HOLES"
        lineage["family"] = "PLATE_FOUR_HOLES"
    docs = {
        "model.cad.json": json.dumps(ir).encode(),
        "lineage.json": json.dumps(lineage).encode(),
        "model.step": b"step",
        "model.stl": b"stl",
        "model.py": b"python",
        "validation.json": b"{}",
    }
    with store.transaction() as connection:
        for kind, raw in docs.items():
            relative = f"cad/{candidate_id}/{kind}"
            digest = store.publish(project_id, relative, raw)
            connection.execute(
                "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                (f"artifact-{kind}", project_id, candidate_id, kind, relative, digest, utc()),
            )
    return store, project_id, candidate_id, asset_id, params


def test_proposal_is_persisted_and_bound_to_candidate_and_revision(tmp_path):
    store, project_id, candidate_id, _, params = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    result = service.propose_change(
        project_id,
        candidate_id,
        expected_revision=0,
        intent="Increase thickness",
        patch={"thickness": 6.0},
    )
    assert result["status"] == "PROPOSAL"
    assert result["revision"] == 1
    assert result["proposal_revision"] == 1
    assert result["diff"] == {"thickness": {"before": 5.0, "after": 6.0}}
    with store.connect() as connection:
        row = store.row(connection, "workflows", result["proposal_id"], project_id)
    persisted = json.loads(row["payload"])
    assert persisted["proposal_revision"] == result["proposal_revision"]
    assert persisted["proposal_sha256"] == result["proposal_sha256"]
    assert CandidateChangeService._proposal_sha(persisted) == result["proposal_sha256"]
    preview = service.preview_change(project_id, result["proposal_id"], expected_revision=1)
    assert preview["proposal_sha256"] == result["proposal_sha256"]
    assert preview["proposal_revision"] == result["proposal_revision"]
    assert preview["candidate_id"] == candidate_id
    assert preview["parameters"]["thickness"] == 6.0
    assert params["thickness"] == 5.0


def test_candidate_without_family_is_rejected(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path, omit_family=True)
    with pytest.raises(Corrupt, match="CANDIDATE_FAMILY_MISSING"):
        CandidateChangeService(store).propose_change(
            project_id, candidate_id, 0, "change", {"thickness": 6}
        )


def test_proposal_uses_cas_and_reject_is_durable_idempotent(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    with pytest.raises(Conflict, match="PROJECT_REVISION_CONFLICT"):
        service.propose_change(project_id, candidate_id, 1, "change", {"thickness": 6})
    proposal = service.propose_change(project_id, candidate_id, 0, "change", {"thickness": 6})
    rejected = service.reject_change(
        project_id, proposal["proposal_id"], proposal["proposal_sha256"], expected_revision=1
    )
    repeated = service.reject_change(
        project_id, proposal["proposal_id"], proposal["proposal_sha256"], expected_revision=1
    )
    assert rejected["status"] == repeated["status"] == "DISMISSED"
    assert rejected["revision"] == repeated["revision"] == 2


def test_proposal_refuses_unknown_candidate_and_nonfinite_patch(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    with pytest.raises(KeyError, match="CANDIDATE_NOT_FOUND"):
        service.propose_change(project_id, "cad-" + "9" * 24, 0, "change", {"thickness": 6})
    with pytest.raises(ValueError, match="PARAMETER_VALUE_INVALID"):
        service.propose_change(project_id, candidate_id, 0, "change", {"thickness": float("nan")})


def test_confirmation_is_candidate_hash_bound_and_idempotent(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    proposal = service.propose_change(project_id, candidate_id, 0, "change", {"thickness": 6})
    calls = []

    def build(pid, revision, parameters, lineage):
        calls.append((pid, revision, parameters, lineage))
        with store.transaction() as connection:
            store.check(connection, pid, revision)
            new_revision = store.bump(connection, pid, revision)
            store.event(connection, pid, "CAD_REBUILT", {
                "proposal_id": lineage["proposal_id"], "candidate_id": "cad-" + "4" * 24,
            })
        return {"candidate_id": "cad-" + "4" * 24, "revision": new_revision}

    result = service.confirm_change(
        project_id, candidate_id, 1, proposal["proposal_id"], proposal["proposal_sha256"], True, build
    )
    repeated = service.confirm_change(
        project_id, candidate_id, 1, proposal["proposal_id"], proposal["proposal_sha256"], True, build
    )
    assert result["status"] == repeated["status"] == "CONFIRMED"
    assert result["candidate_id"] == repeated["candidate_id"]
    assert repeated["idempotent"] is True
    assert len(calls) == 1
    assert calls[0][2]["thickness"] == 6.0
    assert calls[0][3]["parent_candidate_id"] == candidate_id


def test_confirmation_rejects_proposal_after_independent_candidate_revision(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    with store.connect() as connection:
        original_artifacts = dict(connection.execute(
            "SELECT kind,sha256 FROM artifacts WHERE project_id=? AND candidate_id=?",
            (project_id, candidate_id),
        ).fetchall())
    stale = service.propose_change(project_id, candidate_id, 0, "change V1", {"thickness": 6})
    independent = service.propose_change(project_id, candidate_id, 1, "independent V2", {"width": 42})

    def build_v2(pid, revision, _parameters, _lineage):
        with store.transaction() as connection:
            store.check(connection, pid, revision)
            return {"candidate_id": "cad-" + "4" * 24,
                    "revision": store.bump(connection, pid, revision)}

    updated = service.confirm_change(
        project_id, candidate_id, 2, independent["proposal_id"], independent["proposal_sha256"],
        True, build_v2,
    )
    assert updated["candidate_id"] != candidate_id

    stale_builds = []
    with pytest.raises(Conflict, match="CANDIDATE_CHANGE_PROPOSAL_STALE"):
        service.confirm_change(
            project_id, candidate_id, updated["revision"], stale["proposal_id"], stale["proposal_sha256"],
            True, lambda *_: stale_builds.append(True),
        )

    assert stale_builds == []
    with store.connect() as connection:
        row = store.row(connection, "workflows", stale["proposal_id"], project_id)
        assert row["status"] == "PROPOSED"
        assert store.project(connection, project_id)["revision"] == updated["revision"]
        assert dict(connection.execute(
            "SELECT kind,sha256 FROM artifacts WHERE project_id=? AND candidate_id=?",
            (project_id, candidate_id),
        ).fetchall()) == original_artifacts


def test_dismissed_proposal_cannot_be_previewed_or_confirmed(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    proposal = service.propose_change(project_id, candidate_id, 0, "change", {"thickness": 6})
    service.reject_change(project_id, proposal["proposal_id"], proposal["proposal_sha256"], 1)
    with pytest.raises(Conflict, match="CANDIDATE_CHANGE_PROPOSAL_DISMISSED"):
        service.preview_change(project_id, proposal["proposal_id"], expected_revision=2)


def test_preview_rejects_revision_advanced_after_proposal(tmp_path):
    store, project_id, candidate_id, _, _ = _candidate_store(tmp_path)
    service = CandidateChangeService(store)
    proposal = service.propose_change(project_id, candidate_id, 0, "change", {"thickness": 6})
    with store.transaction() as connection:
        store.check(connection, project_id, proposal["proposal_revision"])
        store.bump(connection, project_id, proposal["proposal_revision"])
    with pytest.raises(Conflict, match="CANDIDATE_CHANGE_PROPOSAL_STALE"):
        service.preview_change(project_id, proposal["proposal_id"], expected_revision=2)


def test_rest_and_mcp_share_hash_bound_candidate_change_flow(tmp_path, monkeypatch):
    store, project_id, candidate_id, _, params = _candidate_store(tmp_path)
    token = "T" * 48
    app = create_app(tmp_path, token=token)
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    service = CandidateChangeService(store)

    first = service.propose_change(project_id, candidate_id, 0, "Increase thickness", {"thickness": 6})
    base = f"/api/v1/projects/{project_id}/candidate-changes/{first['proposal_id']}"
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app, headers=headers) as denied_client:
        denied = denied_client.get(base, params={"expected_revision": first["proposal_revision"]})
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "HOST_DENIED"

    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        rest_preview = client.get(base, params={"expected_revision": first["proposal_revision"]})
        mcp_preview = mcp_server.cad_change_preview(
            project_id, first["proposal_id"], first["proposal_revision"]
        )
        assert rest_preview.status_code == 200
        assert rest_preview.json()["proposal_sha256"] == mcp_preview["proposal_sha256"] == first["proposal_sha256"]
        assert rest_preview.json()["proposal_revision"] == mcp_preview["proposal_revision"] == first["proposal_revision"]

        unconfirmed = client.post(base + "/confirm", json={
            "candidate_id": candidate_id,
            "expected_revision": first["proposal_revision"],
            "proposal_sha256": first["proposal_sha256"],
        })
        stale = client.post(base + "/confirm", json={
            "confirmed": True,
            "candidate_id": candidate_id,
            "expected_revision": first["proposal_revision"],
            "proposal_sha256": "0" * 64,
        })
        conflicting_hashes = client.post(base + "/confirm", json={
            "confirmed": True,
            "candidate_id": candidate_id,
            "expected_revision": first["proposal_revision"],
            "proposal_sha256": first["proposal_sha256"],
            "proposal_sha": "0" * 64,
        })
        assert unconfirmed.status_code == 409
        assert stale.status_code == 409
        assert conflicting_hashes.status_code == 422
        with pytest.raises(Conflict, match="CANDIDATE_CHANGE_PROPOSAL_STALE"):
            mcp_server.cad_change_confirm(
                project_id, candidate_id, first["proposal_revision"], first["proposal_id"],
                proposal_sha256="0" * 64, confirmed=True,
            )
        with store.connect() as connection:
            assert store.project(connection, project_id)["revision"] == first["proposal_revision"]

        confirmed = client.post(base + "/confirm", json={
            "confirmed": True,
            "candidate_id": candidate_id,
            "expected_revision": first["proposal_revision"],
            "proposal_sha256": first["proposal_sha256"],
        })
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "CONFIRMED"
        repeated = client.post(base + "/confirm", json={
            "confirmed": True,
            "candidate_id": candidate_id,
            "expected_revision": first["proposal_revision"],
            "proposal_sha256": first["proposal_sha256"],
        })
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["idempotent"] is True

    child_id = confirmed.json()["candidate_id"]
    second = service.propose_change(project_id, child_id, confirmed.json()["revision"], "Increase width", {"width": params["width"] + 1})
    with store.connect() as connection:
        parent_ir, _, _ = service._candidate(connection, project_id, child_id)
        saved_proposal = service._proposal(connection, project_id, second["proposal_id"])[1]
    assert parent_ir["family"] == saved_proposal.get("family")
    mcp_preview = mcp_server.cad_change_preview(
        project_id, second["proposal_id"], second["proposal_revision"]
    )
    assert mcp_preview["proposal_sha256"] == second["proposal_sha256"]
    mcp_confirmed = mcp_server.cad_change_confirm(
        project_id, child_id, second["proposal_revision"], second["proposal_id"],
        proposal_sha256=second["proposal_sha256"], confirmed=True,
    )
    assert mcp_confirmed["status"] == "CONFIRMED", mcp_confirmed
    mcp_repeated = mcp_server.cad_change_confirm(
        project_id, child_id, second["proposal_revision"], second["proposal_id"],
        proposal_sha256=second["proposal_sha256"], confirmed=True,
    )
    assert mcp_repeated["status"] == "CONFIRMED"
    assert mcp_repeated["candidate_id"] == mcp_confirmed["candidate_id"]
    assert mcp_repeated["idempotent"] is True

    third = service.propose_change(
        project_id, mcp_confirmed["candidate_id"], mcp_confirmed["revision"],
        "Change thickness", {"thickness": params["thickness"] + 2},
    )
    third_base = f"/api/v1/projects/{project_id}/candidate-changes/{third['proposal_id']}"
    with TestClient(app, base_url="http://127.0.0.1", headers=headers) as client:
        conflicting_reject = client.post(third_base + "/reject", json={
            "expected_revision": third["proposal_revision"],
            "proposal_sha256": third["proposal_sha256"],
            "proposal_sha": "0" * 64,
        })
        rejected = client.post(third_base + "/reject", json={
            "expected_revision": third["proposal_revision"],
            "proposal_sha256": third["proposal_sha256"],
        })
    assert conflicting_reject.status_code == 422
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "DISMISSED"
