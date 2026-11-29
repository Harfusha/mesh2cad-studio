"""Real compiler artifacts survive reopening without acquiring scan approval."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery.cad_compiler import CadCompiler

pytestmark = pytest.mark.integration

TOKEN = "compiler-persistence-test-" + "x" * 32
PAYLOAD_NAMES = {
    "model.step", "model.stl", "model.cad.json", "model.py", "validation.json"
}
ARTIFACT_NAMES = PAYLOAD_NAMES | {"lineage.json"}
BOX_IR = {
    "schema_version": 1,
    "units": "mm",
    "parameters": {"length": 12.0, "width": 8.0, "height": 5.0},
    "features": [{
        "id": "box",
        "operation": "EXTRUDED_RECTANGLE",
        "parameters": {"length": "length", "width": "width", "height": "height"},
    }],
    "result_feature_id": "box",
}
SCRIPT = (
    "# Original custom definition: rozměry v mm.\n"
    "import cadquery as cq\n"
    "model = cq.Workplane('XY').box(12.0, 8.0, 5.0)\n"
)
EXPECTED_VOLUME = 12 * 8 * 5


def _client(workspace: Path) -> TestClient:
    return TestClient(
        create_app(workspace, token=TOKEN),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {TOKEN}"},
    )


def _create_project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Custom spacer"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _rows(store, project_id: str, candidate_id: str) -> dict:
    with store.connect() as connection:
        rows = connection.execute(
            "SELECT * FROM artifacts WHERE project_id=? AND candidate_id=?",
            (project_id, candidate_id),
        ).fetchall()
    return {row["kind"]: dict(row) for row in rows}


def _payload(store, project_id: str, row: dict) -> bytes:
    return store.path(project_id, row["relative_path"]).read_bytes()


def _replace_registered_payload(store, project_id: str, row: dict, raw: bytes):
    """Pass the file-integrity layer to exercise the separate lineage binding."""
    store.path(project_id, row["relative_path"]).write_bytes(raw)
    with store.transaction() as connection:
        connection.execute(
            "UPDATE artifacts SET sha256=? WHERE id=?",
            (hashlib.sha256(raw).hexdigest(), row["id"]),
        )


def _compile_project(workspace, mode):
    with _client(workspace) as client:
        project_id = _create_project(client)
        body = {"expected_revision": 0, "user_confirmed": True}
        body.update({"cad_ir": BOX_IR} if mode == "ir" else {"script_code": SCRIPT})
        endpoint = "compile" if mode == "ir" else "compile-script"
        response = client.post(
            f"/api/v1/projects/{project_id}/cad/{endpoint}", json=body
        )
        assert response.status_code == 201, response.text
        result = response.json()
        assert result["revision"] == 1
        assert result["validation"]["brep_valid"] is True
        assert result["validation"]["step_roundtrip_valid"] is True
        assert result["validation"]["not_metrological_certification"] is True
        assert "live_metrology" not in result["validation"]
        return {
            "workspace": workspace,
            "project_id": project_id,
            "candidate_id": result["candidate_id"],
            "result": result,
        }


@pytest.fixture(scope="module")
def compiled_ir_project(tmp_path_factory):
    # The real worker runs once; tamper tests receive independent disk copies.
    return _compile_project(tmp_path_factory.mktemp("compiler-ir"), "ir")


@pytest.fixture(scope="module")
def compiled_script_persistence_project(tmp_path_factory):
    """Exercise persistence with actual geometry at the contained-worker boundary.

    Linux cannot enforce the production worker's required memory limit. This
    adapter only accepts SCRIPT, constructs its fixed box directly with CadQuery,
    and provides real worker artifacts. It never executes the submitted Python.
    The real worker/containment behavior is tested separately below.
    """
    import cadquery as cq

    from scan2cad_recovery import worker_protocol
    from scan2cad_recovery.step_canonicalizer import canonicalize_step

    invocations = []

    class FixedBoxWorkerOutput:
        def __init__(self, manifest, cmd, *, cwd, env):
            assert manifest.tool == "cad_script_compile"
            self.script_path = Path(cmd[cmd.index("--script") + 1])
            self.output = Path(cmd[cmd.index("--output") + 1])
            assert self.output.parent == cwd
            assert self.script_path.read_text(encoding="utf-8") == SCRIPT

        def start(self):
            self.output.mkdir(parents=True)
            # Fixed test geometry; no exec(), eval(), or arbitrary script runner.
            model = cq.Workplane("XY").box(12.0, 8.0, 5.0)
            shape = model.val()
            step = self.output / "model.step"
            cq.exporters.export(model, str(step))
            canonicalize_step(step)
            cq.exporters.export(model, str(self.output / "model.stl"))
            reimported = cq.importers.importStep(str(step)).val()
            assert shape.isValid() and reimported.isValid()
            assert len(reimported.Solids()) == 1
            assert reimported.Volume() == pytest.approx(EXPECTED_VOLUME, abs=0.001)
            script_ir = {
                "version": "1.0", "units": "mm", "family": "SCRIPT_COMPILED",
                "parameters": {},
                "features": [{"id": "script_solid", "operation": "GENERAL_BREP_SOLID"}],
                "result_feature_id": "script_solid",
            }
            validation = {
                "status": "PASS", "brep_valid": True, "solid_count": 1,
                "step_roundtrip_valid": True, "volume_mm3": float(shape.Volume()),
                "expected_analytic_volume_mm3": float(shape.Volume()),
                "critical_feature_count": 1, "not_metrological_certification": True,
            }
            (self.output / "model.py").write_text(SCRIPT, encoding="utf-8")
            (self.output / "model.cad.json").write_text(
                json.dumps(script_ir, indent=2) + "\n", encoding="utf-8"
            )
            (self.output / "validation.json").write_text(
                json.dumps(validation, indent=2) + "\n", encoding="utf-8"
            )
            invocations.append(self.script_path)

        def wait(self, *, timeout):
            assert timeout > 0

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(worker_protocol, "ActiveJob", FixedBoxWorkerOutput)
        saved = _compile_project(
            tmp_path_factory.mktemp("script-persistence-worker-output"), "script"
        )
    assert len(invocations) == 1
    return saved


@pytest.fixture
def saved_ir(compiled_ir_project, tmp_path):
    saved = dict(compiled_ir_project)
    workspace = tmp_path / "reopened"
    shutil.copytree(saved["workspace"], workspace)
    saved["workspace"] = workspace
    return saved


def _assert_reopened_candidate(client, saved, *, engine: str):
    project_id, candidate_id = saved["project_id"], saved["candidate_id"]
    candidate_url = f"/api/v1/projects/{project_id}/cad/candidates/{candidate_id}"
    store = client.app.state.project_store
    rows = _rows(store, project_id, candidate_id)
    assert set(rows) == ARTIFACT_NAMES
    assert set(saved["result"]["artifacts"]) == ARTIFACT_NAMES
    raw = {kind: _payload(store, project_id, row) for kind, row in rows.items()}
    for kind, payload in raw.items():
        digest = hashlib.sha256(payload).hexdigest()
        assert rows[kind]["sha256"] == digest
        assert saved["result"]["artifacts"][kind]["sha256"] == digest

    expected_lineage = {
        "schema_version": 1,
        "candidate_id": candidate_id,
        "engine": engine,
        "status": "CANDIDATE_REQUIRES_REVIEW",
        "user_confirmed": False,
        "source_frame_id": "PARAMETRIC_INPUT",
        "artifact_sha256": {
            name: hashlib.sha256(raw[name]).hexdigest() for name in PAYLOAD_NAMES
        },
    }
    assert json.loads(raw["lineage.json"]) == expected_lineage

    detail_response = client.get(candidate_url)
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["candidate_id"] == candidate_id
    assert detail["lineage"] == expected_lineage
    assert "result_assessment" not in detail
    assert "live_metrology" not in detail["validation"]
    for name, artifact in detail["artifacts"].items():
        download = client.get(artifact["url"])
        assert download.status_code == 200, download.text
        assert download.content == raw[name]

    preview_response = client.get(f"{candidate_url}/preview")
    assert preview_response.status_code == 200, preview_response.text
    preview = preview_response.json()
    assert preview["status"] == "PREVIEW_ONLY"
    assert preview["candidate_id"] == candidate_id
    assert preview["units"] == "mm"
    assert preview["display_points"]
    assert preview["bounds"]["extents"] == pytest.approx([12.0, 8.0, 5.0])

    validation_response = client.get(f"{candidate_url}/validate")
    assert validation_response.status_code == 200, validation_response.text
    validation = validation_response.json()
    assert validation["status"] == "VALID"
    assert validation["brep_valid"] is True
    assert validation["step_roundtrip_valid"] is True
    assert validation["solid_count"] == 1
    assert validation["volume_mm3"] == pytest.approx(EXPECTED_VOLUME, abs=0.001)
    assert validation["certified"] is False
    assert validation["result_assessment"] is None
    assert validation["assessment_status"] == "PROVENANCE_INCOMPLETE"

    confirm = client.post(
        f"{candidate_url}/confirm",
        json={"expected_revision": 1, "candidate_sha256": rows["model.step"]["sha256"]},
    )
    assert confirm.status_code == 409, confirm.text
    assert confirm.json()["error"]["code"] == "CANDIDATE_ASSESSMENT_UNAVAILABLE"
    with store.connect() as connection:
        assert store.project(connection, project_id)["revision"] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM events WHERE project_id=? AND type=?",
            (project_id, f"CAD_CANDIDATE_CONFIRMED:{candidate_id}"),
        ).fetchone()[0] == 0

    bundle = client.get(f"{candidate_url}/bundle.zip")
    assert bundle.status_code == 200, bundle.text
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        assert set(archive.namelist()) == ARTIFACT_NAMES
        for name in ARTIFACT_NAMES:
            assert archive.read(name) == raw[name]
    return raw, detail


def test_rest_ir_compiler_reopens_complete_review_only_candidate(compiled_ir_project):
    saved = compiled_ir_project
    # No live app/store from the compile request is reused.
    with _client(saved["workspace"]) as reopened:
        raw, detail = _assert_reopened_candidate(reopened, saved, engine="CAD_IR_COMPILER_V1")
    assert detail["cad_ir"] == BOX_IR
    assert "family" not in detail["cad_ir"]
    expected_ir = json.dumps(BOX_IR, indent=2, sort_keys=True) + "\n"
    assert raw["model.cad.json"] == expected_ir.replace("\n", os.linesep).encode("utf-8")
    compiler = CadCompiler(copy.deepcopy(BOX_IR))
    compiler.validate_schema()
    expected_script = compiler.generate_python_code()
    assert raw["model.py"] == expected_script.replace("\n", os.linesep).encode("utf-8")


def test_rest_script_persistence_reopens_fixed_worker_output(compiled_script_persistence_project):
    saved = compiled_script_persistence_project
    with _client(saved["workspace"]) as reopened:
        raw, detail = _assert_reopened_candidate(
            reopened, saved, engine="CAD_SCRIPT_COMPILER_V1"
        )
    assert raw["model.py"] == SCRIPT.replace("\n", os.linesep).encode("utf-8")
    assert detail["cad_ir"]["family"] == "SCRIPT_COMPILED"


def test_actual_script_worker_requires_enforced_memory_limit(tmp_path):
    """The actual worker remains fail-closed on unsupported platforms."""
    from scan2cad_recovery.worker_protocol import worker_capability_profile

    capabilities = worker_capability_profile()
    workspace = tmp_path / "real-script-worker"
    with _client(workspace) as client:
        project_id = _create_project(client)
        response = client.post(
            f"/api/v1/projects/{project_id}/cad/compile-script",
            json={"expected_revision": 0, "user_confirmed": True, "script_code": SCRIPT},
        )
        if capabilities.memory_limit_enforced:
            assert response.status_code == 201, response.text
            saved = {
                "project_id": project_id,
                "candidate_id": response.json()["candidate_id"],
                "result": response.json(),
            }
        else:
            assert response.status_code == 422, response.text
            assert response.json()["detail"]["code"] == "CAD_SCRIPT_REFUSED"
            assert "cannot enforce the requested memory limit" in response.json()["detail"]["message"]
            store = client.app.state.project_store
            with store.connect() as connection:
                assert store.project(connection, project_id)["revision"] == 0
                assert connection.execute(
                    "SELECT COUNT(*) FROM artifacts WHERE project_id=?", (project_id,)
                ).fetchone()[0] == 0
            return
    with _client(workspace) as reopened:
        _assert_reopened_candidate(reopened, saved, engine="CAD_SCRIPT_COMPILER_V1")


def test_mcp_compiler_candidate_reopens_through_rest(tmp_path, monkeypatch):
    from scan2cad_recovery import mcp_server

    workspace = tmp_path / "mcp-project"
    with _client(workspace) as initial:
        project_id = _create_project(initial)
        monkeypatch.setattr(mcp_server, "_store_instance", initial.app.state.project_store)
        result = mcp_server.cad_compile_ir(project_id, copy.deepcopy(BOX_IR))
        assert result["status"] == "COMPILED", result
        validation = mcp_server.cad_validate(project_id, result["candidate_id"])
        assert validation["status"] == "VALID", validation
        assert validation["volume_mm3"] == pytest.approx(EXPECTED_VOLUME, abs=0.001)
        assert validation["certified"] is False
        assert validation["result_assessment"] is None
        confirmation = mcp_server.cad_confirm(
            project_id, result["candidate_id"], result["artifacts"]["model.step"]["sha256"], 1
        )
        assert confirmation["status"] == "CONFIRMATION_REFUSED", confirmation
        assert confirmation["reason"] == "CANDIDATE_ASSESSMENT_UNAVAILABLE"
    monkeypatch.setattr(mcp_server, "_store_instance", None)
    saved = {
        "project_id": project_id,
        "candidate_id": result["candidate_id"],
        "result": result,
    }
    with _client(workspace) as reopened:
        _, detail = _assert_reopened_candidate(reopened, saved, engine="CAD_IR_COMPILER_V1")
        assert detail["cad_ir"] == BOX_IR


@pytest.mark.parametrize("fixture_name", [
    "compiled_ir_project", "compiled_script_persistence_project",
], ids=["actual-ir", "fixed-script-worker-output"])
def test_compiler_family_consumers_preserve_supported_features_and_refuse_guesses(
    request, monkeypatch, fixture_name
):
    from scan2cad_recovery.cad_copilot import CadCopilot

    def no_family_proposal_for_compiler(*args, **kwargs):
        raise AssertionError("A compiler model must not enter the scan-family copilot")

    monkeypatch.setattr(CadCopilot, "tune_or_consult", no_family_proposal_for_compiler)
    saved = request.getfixturevalue(fixture_name)
    with _client(saved["workspace"]) as client:
        project_id, candidate_id = saved["project_id"], saved["candidate_id"]
        store = client.app.state.project_store
        with store.connect() as connection:
            event_count = connection.execute(
                "SELECT COUNT(*) FROM events WHERE project_id=?", (project_id,)
            ).fetchone()[0]
        before = _rows(store, project_id, candidate_id)
        freecad = client.get(
            f"/api/v1/projects/{project_id}/cad/freecad-script",
            params={"candidate_id": candidate_id},
        )
        if fixture_name == "compiled_ir_project":
            assert freecad.status_code == 200, freecad.text
            assert freecad.json()["status"] == "FREECAD_SCRIPT_GENERATED"
            assert "Part.makeBox(12.0000, 8.0000, 5.0000," in freecad.json()["script_code"]
        else:
            assert freecad.status_code == 422, freecad.text
            assert freecad.json()["detail"]["code"] == "CAD_FREECAD_OPERATION_UNSUPPORTED"
        copilot = client.post(
            f"/api/v1/projects/{project_id}/ai/copilot-tune",
            json={
                "candidate_id": candidate_id, "expected_revision": 1,
                "message": "Make the spacer twice as tall",
            },
        )
        assert copilot.status_code == 422, copilot.text
        assert copilot.json()["detail"]["code"] == "COPILOT_FAMILY_UNSUPPORTED"
        assert _rows(store, project_id, candidate_id) == before
        with store.connect() as connection:
            assert store.project(connection, project_id)["revision"] == 1
            assert connection.execute(
                "SELECT COUNT(*) FROM events WHERE project_id=?", (project_id,)
            ).fetchone()[0] == event_count


def _assert_candidate_refused(client, saved, code):
    base = (
        f"/api/v1/projects/{saved['project_id']}/cad/candidates/{saved['candidate_id']}"
    )
    for suffix in ("", "/preview", "/validate", "/bundle.zip"):
        response = client.get(base + suffix)
        assert response.status_code == 409, (suffix, response.text)
        assert response.json()["error"]["code"] == code, (suffix, response.text)


@pytest.mark.parametrize("fixture_name", [
    "compiled_ir_project", "compiled_script_persistence_project",
], ids=["actual-ir", "fixed-script-worker-output"])
def test_legacy_compiler_without_lineage_remains_untrusted(request, tmp_path, fixture_name):
    saved = dict(request.getfixturevalue(fixture_name))
    workspace = tmp_path / "legacy"
    shutil.copytree(saved["workspace"], workspace)
    saved["workspace"] = workspace
    with _client(workspace) as client:
        store = client.app.state.project_store
        lineage_row = _rows(store, saved["project_id"], saved["candidate_id"])["lineage.json"]
        lineage_path = store.path(saved["project_id"], lineage_row["relative_path"])
        with store.transaction() as connection:
            connection.execute(
                "DELETE FROM artifacts WHERE project_id=? AND candidate_id=? AND kind='lineage.json'",
                (saved["project_id"], saved["candidate_id"]),
            )
        lineage_path.unlink()
        _assert_candidate_refused(client, saved, "CANDIDATE_ARTIFACTS_INCOMPLETE")
        assert set(_rows(store, saved["project_id"], saved["candidate_id"])) == PAYLOAD_NAMES
        assert not lineage_path.exists()


@pytest.mark.parametrize("kind", sorted(ARTIFACT_NAMES))
def test_every_compiler_artifact_is_hash_checked_before_reopening(saved_ir, kind):
    with _client(saved_ir["workspace"]) as client:
        store = client.app.state.project_store
        row = _rows(store, saved_ir["project_id"], saved_ir["candidate_id"])[kind]
        path = store.path(saved_ir["project_id"], row["relative_path"])
        path.write_bytes(path.read_bytes() + b"\nchanged after compilation\n")
        _assert_candidate_refused(client, saved_ir, "REFERENCED_FILE_HASH_MISMATCH")


def test_compiler_payload_replacement_cannot_reuse_original_lineage(saved_ir):
    with _client(saved_ir["workspace"]) as client:
        store = client.app.state.project_store
        row = _rows(store, saved_ir["project_id"], saved_ir["candidate_id"])["model.py"]
        _replace_registered_payload(
            store, saved_ir["project_id"], row,
            _payload(store, saved_ir["project_id"], row) + b"\n# replacement payload\n",
        )
        _assert_candidate_refused(client, saved_ir, "CANDIDATE_PROVENANCE_MISMATCH")


def test_compiler_registry_hash_must_match_the_actual_file(saved_ir):
    with _client(saved_ir["workspace"]) as client:
        store = client.app.state.project_store
        with store.transaction() as connection:
            connection.execute(
                "UPDATE artifacts SET sha256=? WHERE project_id=? AND candidate_id=? AND kind='model.step'",
                ("0" * 64, saved_ir["project_id"], saved_ir["candidate_id"]),
            )
        _assert_candidate_refused(client, saved_ir, "REFERENCED_FILE_HASH_MISMATCH")


@pytest.mark.parametrize("origin_change", ["unchanged", "renamed-engine", "removed-markers"])
def test_shared_validation_and_confirmation_reject_forged_compiler_scan_claims(
    saved_ir, monkeypatch, origin_change
):
    from scan2cad_recovery import mcp_server

    with _client(saved_ir["workspace"]) as client:
        store = client.app.state.project_store
        project_id, candidate_id = saved_ir["project_id"], saved_ir["candidate_id"]
        rows = _rows(store, project_id, candidate_id)
        row = rows["lineage.json"]
        lineage = json.loads(_payload(store, project_id, row))
        lineage.update(source_asset_id="asset-" + "a" * 24, source_sha256="a" * 64)
        if origin_change == "renamed-engine":
            lineage["engine"] = "CPU_GENERAL_RECONSTRUCTION_V1"
        elif origin_change == "removed-markers":
            del lineage["engine"]
            del lineage["artifact_sha256"]
        _replace_registered_payload(store, project_id, row, json.dumps(lineage).encode())
        # These consumers read lineage independently of the REST detail guard.
        monkeypatch.setattr(mcp_server, "_store_instance", store)
        validation = mcp_server.cad_validate(project_id, candidate_id)
        assert validation["status"] == "VALIDATION_ERROR", validation
        assert validation["error"] == "CANDIDATE_PROVENANCE_MISMATCH"
        assert "result_assessment" not in validation
        confirmation = mcp_server.cad_confirm(
            project_id, candidate_id, rows["model.step"]["sha256"], 1
        )
        assert confirmation["status"] == "CONFIRMATION_REFUSED", confirmation
        assert confirmation["reason"] == "CANDIDATE_PROVENANCE_MISMATCH"
        rest_confirmation = client.post(
            f"/api/v1/projects/{project_id}/cad/candidates/{candidate_id}/confirm",
            json={"expected_revision": 1, "candidate_sha256": rows["model.step"]["sha256"]},
        )
        assert rest_confirmation.status_code == 409, rest_confirmation.text
        assert rest_confirmation.json()["error"]["code"] == "CANDIDATE_PROVENANCE_MISMATCH"
        with store.connect() as connection:
            assert store.project(connection, project_id)["revision"] == 1
            assert connection.execute(
                "SELECT COUNT(*) FROM events WHERE project_id=? AND type=?",
                (project_id, f"CAD_CANDIDATE_CONFIRMED:{candidate_id}"),
            ).fetchone()[0] == 0


@pytest.mark.parametrize("replacement", [
    {"schema_version": True},
    {"schema_version": 2},
    {"candidate_id": "cad-" + "f" * 24},
    {"status": "USER_CONFIRMED"},
    {"user_confirmed": True},
    {"user_confirmed": 0},
    {"source_frame_id": "SCAN_CALIBRATED"},
    {"source_asset_id": "asset-" + "a" * 24},
    {"source_sha256": "a" * 64},
    {"result_assessment": {"user_confirmed": True}},
    {"unknown_provenance_field": "not part of compiler lineage"},
], ids=[
    "boolean-schema", "unknown-schema", "different-candidate", "approved-status",
    "approved-flag", "numeric-approval", "scan-frame", "claimed-scan",
    "claimed-scan-hash", "claimed-assessment", "unknown-field",
])
def test_compiler_lineage_cannot_claim_other_provenance(saved_ir, replacement):
    with _client(saved_ir["workspace"]) as client:
        store = client.app.state.project_store
        row = _rows(store, saved_ir["project_id"], saved_ir["candidate_id"])["lineage.json"]
        lineage = json.loads(_payload(store, saved_ir["project_id"], row))
        lineage.update(replacement)
        _replace_registered_payload(
            store, saved_ir["project_id"], row, json.dumps(lineage).encode("utf-8")
        )
        _assert_candidate_refused(client, saved_ir, "CANDIDATE_PROVENANCE_MISMATCH")


@pytest.mark.parametrize("change", ["missing", "extra", "malformed", "mismatch"])
def test_compiler_manifest_binds_exactly_the_five_original_payloads(saved_ir, change):
    with _client(saved_ir["workspace"]) as client:
        store = client.app.state.project_store
        row = _rows(store, saved_ir["project_id"], saved_ir["candidate_id"])["lineage.json"]
        lineage = json.loads(_payload(store, saved_ir["project_id"], row))
        digests = lineage["artifact_sha256"]
        if change == "missing":
            del digests["model.py"]
        elif change == "extra":
            digests["other.step"] = "a" * 64
        elif change == "malformed":
            digests["model.py"] = [digests["model.py"]]
        else:
            digests["model.py"] = "b" * 64
        _replace_registered_payload(
            store, saved_ir["project_id"], row, json.dumps(lineage).encode("utf-8")
        )
        _assert_candidate_refused(client, saved_ir, "CANDIDATE_PROVENANCE_MISMATCH")
