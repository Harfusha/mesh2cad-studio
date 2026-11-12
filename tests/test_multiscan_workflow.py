from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from scan2cad_recovery.importers import write_binary_ply, load_scan
from scan2cad_recovery.multiscan_workflow import (
    _assets, propose_multiscan, confirm_multiscan, multiscan_status, multiscan_adjust,
)
from scan2cad_recovery.store import Conflict, Store, ident, utc


def _project(root: Path, *, first_scale=1.0, second_scale=1.0, disjoint=False):
    store = Store(root)
    project = ident("project")
    ids = [ident("asset"), ident("asset")]
    rng = np.random.default_rng(17)
    points = rng.normal(size=(900, 3)) * [13., 5., 2.]
    points[:120] += [8., -2., 1.]
    angle = .8
    rotation = np.array([[np.cos(angle), -np.sin(angle), 0.],
                         [np.sin(angle), np.cos(angle), 0.], [0., 0., 1.]])
    moving = (points[100:850] - [24., -11., 6.]) @ rotation
    if disjoint:
        other = np.random.default_rng(912).normal(size=(750,3)) * [4.,15.,2.]
        other[:140] += [3.,-2.,6.]
        moving = other
    with store.transaction() as c:
        c.execute("INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)", (project, "test", 5, utc()))
        for index, (asset_id, cloud) in enumerate(zip(ids, (points[:760], moving))):
            relative = f"raw/{asset_id}.ply"
            staged = root / f"{asset_id}.ply"
            scale = first_scale if index == 0 else second_scale
            source_cloud = cloud / scale if scale is not None else cloud
            write_binary_ply(staged, source_cloud.astype(np.float32))
            digest = store.publish(project, relative, staged)
            c.execute("INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                      (asset_id, project, "ply", relative, digest, f"scan-{index}.ply", utc()))
            if scale is not None:
                c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                          (asset_id, project, scale, "measured", utc()))
    return store, project, ids


def test_multiscan_normalizes_each_confirmed_scale_to_mm_before_registration_and_merge(tmp_path):
    with patch("scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None):
        store, project, ids = _project(tmp_path, first_scale=0.8, second_scale=0.8032)
        proposal = propose_multiscan(store, project, 5, ids)

        assert proposal["status"] == "REVIEW_REQUIRED"
        assert proposal["preview"]["units"] == "mm"
        expected_moving = load_scan(store.path(project, f"raw/{ids[1]}.ply"), "ply") * 0.8032
        rows, blocked = _assets(store, project, ids)
        assert blocked is None
        np.testing.assert_allclose(rows[1]["points"], expected_moving, rtol=1e-6, atol=1e-6)
        assert proposal["pairwise"][0]["rms_mm_estimate"] == proposal["pairwise"][0]["rms_source_units_estimate"]

        confirmed = confirm_multiscan(store, project, proposal["workflow_id"],
                                      proposal["revision"], True)

    with store.connect() as connection:
        calibration = connection.execute(
            "SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?",
            (confirmed["derived_asset_id"], project),
        ).fetchone()
    assert calibration is not None
    assert calibration["scale"] == 1.0


def _chain_project(root: Path):
    store = Store(root)
    project = ident("project")
    ids = [ident("asset") for _ in range(3)]
    rng = np.random.default_rng(48)
    points = rng.normal(size=(1200, 3)) * [11., 4., 1.5]
    points[:100] += [6., -3., 2.]
    clouds = (points[:500], points[350:850], points[650:])
    poses = [np.eye(4)]
    for angle, shift in ((.7, np.array([23., -8., 5.])), (-.4, np.array([-12., 17., -4.]))):
        rotation = np.array([[np.cos(angle), -np.sin(angle), 0.],
                             [np.sin(angle), np.cos(angle), 0.], [0., 0., 1.]])
        matrix = np.eye(4);matrix[:3,:3]=rotation;matrix[:3,3]=shift
        poses.append(matrix)
    with store.transaction() as c:
        c.execute("INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)", (project, "chain", 2, utc()))
        for index,(asset_id,cloud,pose) in enumerate(zip(ids,clouds,poses)):
            local=(cloud-pose[:3,3])@pose[:3,:3]
            relative=f"raw/{asset_id}.ply";staged=root/f"{asset_id}.ply"
            write_binary_ply(staged,local.astype(np.float32));digest=store.publish(project,relative,staged)
            c.execute("INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                      (asset_id,project,"ply",relative,digest,f"view-{index}.ply",utc()))
            c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                      (asset_id,project,1.0,"measured",utc()))
    return store,project,ids


def test_mcp_ready_review_confirm_builds_immutable_observed_point_cloud(tmp_path):
    store, project, ids = _project(tmp_path)
    before = {}
    with store.connect() as c:
        for aid in ids:
            row = store.row(c, "assets", aid, project)
            before[aid] = row["sha256"]
    proposal = propose_multiscan(store, project, 5, ids)
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["candidate_created"] is False
    assert proposal["preview"]["display_point_count"] <= 5000
    assert len(proposal["preview"]["bounds"]["min"]) == 3
    assert len(proposal["preview"]["bounds"]["max"]) == 3
    assert "neznámé" in proposal["unknown_regions"]
    current = multiscan_status(store, project, proposal["workflow_id"])
    assert current["status"] == "REVIEW_REQUIRED"

    result = confirm_multiscan(store, project, proposal["workflow_id"], proposal["revision"], True)
    assert result["status"] == "CONFIRMED"
    assert result["candidate_created"] is False
    assert result["source_asset_ids"] == ids
    assert result["asset"]["asset_id"] == result["derived_asset_id"]
    assert result["asset"]["original_name"] == "Sloučený náhled skenů.ply"
    assert result["asset"]["kind"] == "ply"
    assert result["asset"]["source_kind"] == "SCAN"
    with store.connect() as c:
        for aid in ids:
            assert store.row(c, "assets", aid, project)["sha256"] == before[aid]
        merged = store.row(c, "assets", result["derived_asset_id"], project)
    merged_points = load_scan(store.path(project, merged["relative_path"]), "ply")
    assert len(merged_points) == result["merged_point_count"]
    assert np.isfinite(merged_points).all()
    assert result["surface_mesh"]["status"] == "POINTS_ONLY"


def test_confirmed_multiscan_preserves_faces_for_mesh_inputs(tmp_path, monkeypatch):
    import trimesh
    from scan2cad_recovery import multiscan_workflow

    store = Store(tmp_path)
    project = ident("project")
    ids = [ident("asset"), ident("asset")]
    shape = trimesh.creation.box(extents=[13.0, 7.0, 3.0])
    shape.apply_translation([2.0, -1.0, 4.0])
    with store.transaction() as c:
        c.execute("INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                  (project, "mesh inputs", 1, utc()))
        for index, asset_id in enumerate(ids):
            mesh = shape.copy()
            if index:
                mesh.apply_translation([18.0, 2.0, -3.0])
            staged = tmp_path / f"mesh-{index}.ply"
            staged.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))
            relative = f"raw/{asset_id}.ply"
            digest = store.publish(project, relative, staged)
            c.execute("INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                      (asset_id, project, "ply", relative, digest, f"mesh-{index}.ply", utc()))
            c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                      (asset_id, project, 1.0, "measured", utc()))

    def fixed_alignment(reference, moving):
        matrix = np.eye(4)
        matrix[0, 3] = -18.0
        matrix[1, 3] = -2.0
        matrix[2, 3] = 3.0
        return {"status": "ALIGNED", "matrix": matrix.tolist(), "confidence": 0.95}

    monkeypatch.setattr(multiscan_workflow, "propose_pairwise_alignment", fixed_alignment)
    proposal = propose_multiscan(store, project, 1, ids)
    assert proposal["surface_mesh"] == {
        "status": "READY", "source_mesh_count": 2, "source_scan_count": 2,
        "source_face_count": 24,
    }
    result = confirm_multiscan(store, project, proposal["workflow_id"], proposal["revision"], True)
    with store.connect() as c:
        merged = store.row(c, "assets", result["derived_asset_id"], project)
    loaded = trimesh.load(store.path(project, merged["relative_path"]), file_type="ply", force="mesh", process=False)
    assert len(loaded.faces) == len(shape.faces)
    assert np.allclose(np.sort(loaded.bounds, axis=0), np.sort(shape.bounds, axis=0), atol=1e-5)
    assert loaded.is_watertight


def test_scale_conflict_stops_proposal(tmp_path):
    store, project, ids = _project(tmp_path, second_scale=1.08)
    result = propose_multiscan(store, project, 5, ids)
    assert result["status"] == "NEEDS_REVIEW"
    assert result["reason"] == "SCALE_CONFLICT"
    assert result["candidate_created"] is False


def test_high_alignment_residual_asks_about_scale_and_keeps_candidate_uncreated(tmp_path):
    store, project, ids = _project(tmp_path)
    rng = np.random.default_rng(1)
    points = rng.normal(size=(300, 3))
    rows = [
        {"asset_id": aid, "points": points.copy(), "scale": 1.0,
         "sha256": str(index), "original_name": f"scan-{index}.ply", "kind": "ply"}
        for index, aid in enumerate(ids)
    ]
    failed_alignment = {
        "status": "NEEDS_REVIEW", "reason": "ALIGNMENT_RESIDUAL_HIGH", "matrix": None,
        "scale_applied": False, "confidence": 0.0,
        "possible_causes": ["SCALE_CONFLICT", "WEAK_OVERLAP", "INCOMPATIBLE_GEOMETRY"],
    }

    with patch("scan2cad_recovery.multiscan_workflow._assets", return_value=(rows, None)), \
            patch("scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
                  return_value=failed_alignment), \
            patch("scan2cad_recovery.multiscan_workflow._multiscan_preview",
                  return_value={"display_point_count": 0}), \
            patch("scan2cad_recovery.multiscan_workflow._surface_summary",
                  return_value={"status": "UNKNOWN"}):
        result = propose_multiscan(store, project, 5, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] == "ALIGNMENT_RESIDUAL_HIGH"
    assert "stejném měřítku" in result["next_question"]
    assert result["candidate_created"] is False


def test_registration_graph_uses_transitive_overlap_when_last_view_misses_first(tmp_path, monkeypatch):
    from scan2cad_recovery import multiscan_workflow
    store, project, ids = _chain_project(tmp_path)

    calls = []
    def pairwise(reference, moving):
        # The third scan overlaps scan 2, but not scan 1. Verify graph
        # composition independently from the rigid registration solver.
        calls.append((len(reference),len(moving)))
        if len(calls) in (1,3):
            matrix = np.eye(4);matrix[0,3]=1.0
            if len(calls)==3:matrix=np.eye(4);matrix[1,3]=2.0
            return {"status":"ALIGNED","matrix":matrix.tolist(),"confidence":.8}
        if len(calls)==2:
            return {"status":"NEEDS_REVIEW","reason":"LOW_OVERLAP","matrix":None,"confidence":0.0}

    monkeypatch.setattr(multiscan_workflow,"propose_pairwise_alignment",pairwise)
    result = propose_multiscan(store, project, 2, ids)
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    assert any(item["moving_asset_id"] == ids[2] and item["reference_asset_id"] == ids[1]
               and item["status"] == "ALIGNED" for item in result["pairwise"])
    stored = multiscan_status(store, project, result["workflow_id"])
    assert np.allclose(np.asarray(stored["transforms"][2])[:3,3],[1.,2.,0.])


def test_unconfirmed_alignment_never_creates_merged_asset(tmp_path):
    store, project, ids = _project(tmp_path)
    proposal = propose_multiscan(store, project, 5, ids)
    result = confirm_multiscan(store, project, proposal["workflow_id"], proposal["revision"], False)
    assert result["status"] == "CANCELLED"
    with store.connect() as c:
        count = c.execute("SELECT count(*) FROM assets WHERE project_id=?", (project,)).fetchone()[0]
    assert count == 2


def test_weak_overlap_returns_question_state_and_preserves_sources(tmp_path, monkeypatch):
    from scan2cad_recovery import multiscan_workflow
    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    store, project, ids = _project(tmp_path, disjoint=True)
    result = propose_multiscan(store, project, 5, ids)
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] in {
        "LOW_OVERLAP", "SCALE_CONFLICT", "AMBIGUOUS_ALIGNMENT", "ALIGNMENT_RESIDUAL_HIGH"
    }
    if result["reason"] == "ALIGNMENT_RESIDUAL_HIGH":
        assert "stejném měřítku" in result["next_question"]
    assert result["candidate_created"] is False
    assert result["needs_user_input"] is True
    assert result["workflow_id"]
    saved = multiscan_status(store, project, result["workflow_id"])
    assert saved["status"] == "REVIEW_REQUIRED"
    assert saved["alignment_state"] == "NEEDS_USER_INPUT"
    assert saved["next_question"]
    assert saved["source_asset_ids"] == ids
    with store.connect() as c:
        original_hashes = {asset_id: store.row(c, "assets", asset_id, project)["sha256"] for asset_id in ids}
    with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
        confirm_multiscan(store, project, result["workflow_id"], result["revision"], True)
    with pytest.raises(ValueError, match="MULTISCAN_ADJUSTMENT_LIMIT"):
        multiscan_adjust(store, project, result["workflow_id"], result["revision"], ids[1],
                         rotation_delta_deg=[0.0, 0.0, 0.0], translation_delta=[100_001.0, 0.0, 0.0])

    adjusted = multiscan_adjust(
        store, project, result["workflow_id"], result["revision"], ids[1],
        rotation_delta_deg=[0.0, 0.0, 0.0], translation_delta=[-24.0, 11.0, -6.0],
    )
    assert adjusted["status"] == "REVIEW_REQUIRED"
    assert adjusted["alignment_state"] == "USER_ADJUSTED"
    assert adjusted["needs_user_input"] is False
    assert adjusted["candidate_created"] is False
    updated = multiscan_status(store, project, result["workflow_id"])
    assert updated["alignment_state"] == "USER_ADJUSTED"
    assert not np.allclose(adjusted["preview"]["bounds"]["center"], result["preview"]["bounds"]["center"])
    rotation = np.asarray(updated["transforms"][1])[:3, :3]
    assert np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-8)
    assert np.isclose(np.linalg.det(rotation), 1.0, atol=1e-8)
    with store.connect() as c:
        assert c.execute("SELECT count(*) FROM workflows WHERE project_id=?", (project,)).fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM assets WHERE project_id=?", (project,)).fetchone()[0] == 2
        assert all(store.row(c, "assets", asset_id, project)["sha256"] == digest
                   for asset_id, digest in original_hashes.items())
    confirmed = confirm_multiscan(store, project, result["workflow_id"], adjusted["revision"], True)
    assert confirmed["status"] == "CONFIRMED"
    assert confirmed["candidate_created"] is False
    assert confirmed["derived_asset_id"]
    with store.connect() as c:
        assert c.execute("SELECT count(*) FROM assets WHERE project_id=?", (project,)).fetchone()[0] == 3
        assert all(store.row(c, "assets", asset_id, project)["sha256"] == digest
                   for asset_id, digest in original_hashes.items())


def test_low_confidence_rigid_matrix_is_saved_as_unconfirmed_suggestion(tmp_path, monkeypatch):
    from scan2cad_recovery import multiscan_workflow
    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    store, project, ids = _project(tmp_path)
    suggested = np.eye(4)
    suggested[:3, 3] = [2.0, -1.0, 0.5]

    def uncertain_alignment(*_):
        return {"status": "NEEDS_REVIEW", "reason": "LOW_CONFIDENCE",
                "matrix": suggested.tolist(), "confidence": 0.208,
                "overlap_fraction": 0.52, "rms_source_units_estimate": 0.39}

    monkeypatch.setattr(multiscan_workflow, "propose_pairwise_alignment", uncertain_alignment)
    result = propose_multiscan(store, project, 5, ids)
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] == "LOW_CONFIDENCE"
    assert result["workflow_id"]
    assert result["needs_user_input"] is True
    assert result["candidate_created"] is False
    saved = multiscan_status(store, project, result["workflow_id"])
    assert saved["alignment_state"] == "NEEDS_USER_INPUT"
    assert np.allclose(saved["transforms"][1], suggested)
    with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
        confirm_multiscan(store, project, result["workflow_id"], result["revision"], True)


def test_mcp_multiscan_status_exposes_bounded_preview_without_transform_matrices(monkeypatch):
    import json
    import sys
    import types

    monkeypatch.setitem(sys.modules, "cadquery", types.ModuleType("cadquery"))
    from scan2cad_recovery import mcp_server
    points = [[float(i), 0.0, 0.0] for i in range(1200)]
    monkeypatch.setattr(mcp_server, "get_store", lambda: object())
    monkeypatch.setattr(mcp_server, "_multiscan_status", lambda *_: {
        "status": "REVIEW_REQUIRED", "workflow_id": "workflow-review",
        "transforms": [[[1.0, 0.0, 0.0, 0.0]]], "candidate_created": False,
    })
    monkeypatch.setattr(mcp_server, "_multiscan_preview", lambda *_: {
        "status": "REVIEW_REQUIRED", "preview": {
            "status": "PREVIEW_ONLY", "display_points": points,
            "display_point_count": len(points),
            "bounds": {"min": [0.0, 0.0, 0.0], "max": [1199.0, 0.0, 0.0]},
        },
    })

    result = mcp_server.multiscan_status("project-test", "workflow-review")
    preview = result["preview"]
    assert result["status"] == "REVIEW_REQUIRED"
    assert "transforms" not in result
    assert result["candidate_created"] is False
    assert len(preview["display_points"]) == 128
    assert preview["display_point_count"] == 128
    assert preview["display_point_count_before_compaction"] == 1200
    assert preview["bounds"]["max"] == [1199.0, 0.0, 0.0]
    assert len(json.dumps(result, separators=(",", ":"))) < 20_000


def test_multiscan_propose_status_confirm_over_real_mcp_stdio(tmp_path):
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    workspace = tmp_path / "workspace"
    store, project, ids = _project(workspace)

    async def flow():
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "scan2cad_recovery.mcp_server", "--data-dir", str(workspace)])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposal_call = await session.call_tool("multiscan_propose", {
                    "project_id": project, "asset_ids": ids, "expected_revision": 5})
                assert not proposal_call.isError
                proposal = json.loads(proposal_call.content[0].text)
                assert proposal["status"] == "REVIEW_REQUIRED"
                status_call = await session.call_tool("multiscan_status", {
                    "project_id": project, "workflow_id": proposal["workflow_id"]})
                status = json.loads(status_call.content[0].text)
                assert status["status"] == "REVIEW_REQUIRED"
                assert "transforms" not in status
                assert status["preview"]["status"] == "PREVIEW_ONLY"
                assert len(status["preview"]["display_points"]) <= 128
                assert status["preview"]["display_point_count"] == len(status["preview"]["display_points"])
                preview_call = await session.call_tool("multiscan_preview", {
                    "project_id": project, "workflow_id": proposal["workflow_id"]})
                assert not preview_call.isError
                saved_preview = json.loads(preview_call.content[0].text)
                assert saved_preview["status"] == "REVIEW_REQUIRED"
                assert saved_preview["revision"] == proposal["revision"]
                assert saved_preview["preview"]["status"] == "PREVIEW_ONLY"
                assert saved_preview["preview"]["display_point_count"] > 0
                confirm_call = await session.call_tool("multiscan_confirm", {
                    "project_id": project, "workflow_id": proposal["workflow_id"],
                    "expected_revision": proposal["revision"], "confirmed": True})
                confirmed = json.loads(confirm_call.content[0].text)
                assert confirmed["status"] == "CONFIRMED"
                assert Path(confirmed["source_path"]).is_file()

    anyio.run(flow)


def test_multiscan_candidate_lineage_over_real_mcp_stdio(tmp_path):
    import anyio
    import json
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    workspace = tmp_path / "workspace"
    store, project, ids = _project(workspace)
    script = tmp_path / "mcp_candidate_server.py"
    script.write_text(
        "import json, sys, types\n"
        "from pathlib import Path\n"
        "engine = types.ModuleType('scan2cad_recovery.smart_cad_engine')\n"
        "class CandidateEngine:\n"
        " def process_and_reconstruct(self, source_path, stage, *, scale_mm, enable_design_intent):\n"
        "  stage.mkdir(parents=True, exist_ok=True)\n"
        "  (stage / 'model.step').write_text('ISO-10303-21;\\nEND-ISO-10303-21;\\n', encoding='ascii')\n"
        "  (stage / 'model.cad.json').write_text('{}', encoding='utf-8')\n"
        "  (stage / 'validation.json').write_text('{}', encoding='utf-8')\n"
        "  return {'status':'BUILT','unknown_regions':[],'metrology':{}}\n"
        "engine.SmartGPUEngine = CandidateEngine\n"
        "sys.modules[engine.__name__] = engine\n"
        "from scan2cad_recovery import mcp_server\n"
        "mcp_server.cad_validate = lambda project_id, candidate_id: {'status':'VALID'}\n"
        "mcp_server.main()\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    repository_root = str(Path(__file__).resolve().parents[1])
    environment["PYTHONPATH"] = repository_root + os.pathsep + environment.get("PYTHONPATH", "")

    async def flow():
        params = StdioServerParameters(command=sys.executable, args=[
            str(script), "--data-dir", str(workspace)], env=environment)
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposed_call = await session.call_tool("multiscan_propose", {
                    "project_id": project, "asset_ids": ids, "expected_revision": 5})
                proposed = json.loads(proposed_call.content[0].text)
                assert proposed["status"] == "REVIEW_REQUIRED"
                confirmed_call = await session.call_tool("multiscan_confirm", {
                    "project_id": project, "workflow_id": proposed["workflow_id"],
                    "expected_revision": proposed["revision"], "confirmed": True})
                confirmed = json.loads(confirmed_call.content[0].text)
                assert confirmed["status"] == "CONFIRMED"
                candidate_call = await session.call_tool("scan_to_cad", {
                    "project_id": project, "asset_id": confirmed["derived_asset_id"],
                    "expected_revision": confirmed["revision"], "confirm_reconstruction": True})
                assert not candidate_call.isError
                candidate = json.loads(candidate_call.content[0].text)
                assert candidate["status"] == "REVIEW_REQUIRED"
                assert candidate["multiscan_provenance"]["workflow_id"] == proposed["workflow_id"]
                assert candidate["multiscan_provenance"]["source_asset_ids"] == ids
                assert candidate["unknown_region_notes"] == proposed["unknown_regions"]
                lineage = json.loads(Path(candidate["artifacts"]["lineage.json"]["path"]).read_text(encoding="utf-8"))
                assert lineage["multiscan_provenance"]["derived_sha256"] == confirmed["derived_sha256"]

    anyio.run(flow)


def test_multiscan_http_propose_preview_confirm(tmp_path):
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    store, project, ids = _project(tmp_path)
    token = "multiscan-test-" + "t" * 40
    headers = {"Authorization": f"Bearer {token}"}
    app = create_app(tmp_path, token=token)
    with TestClient(app) as client:
        version = client.get('/version').json()
        assert version['capabilities']['multiscan_registration'] is True
        from scan2cad_recovery.general_reconstruction import HAS_OCP
        assert version['capabilities']['cad_reconstruction'] is HAS_OCP
        import importlib.util
        assert version['capabilities']['smart_gpu_reconstruction'] is (
            HAS_OCP and importlib.util.find_spec('torch') is not None
        )
        api_version = client.get('/api/v1/version', headers=headers)
        assert api_version.status_code == 200
        assert api_version.json()['capabilities']['multiscan_registration'] is True
        response = client.post(f"/api/v1/projects/{project}/multiscan/propose", headers=headers,
                               json={"expected_revision": 5, "asset_ids": ids})
        assert response.status_code == 200, response.text
        proposal = response.json()
        assert proposal["status"] == "REVIEW_REQUIRED"
        assert proposal["preview"]["status"] == "PREVIEW_ONLY"
        status = client.get(f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}", headers=headers)
        assert status.json()["status"] == "REVIEW_REQUIRED"
        saved_preview = client.get(
            f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/preview", headers=headers)
        assert saved_preview.status_code == 200, saved_preview.text
        saved_review = saved_preview.json()
        assert saved_review["status"] == "REVIEW_REQUIRED"
        assert saved_review["revision"] == proposal["revision"]
        assert saved_review["preview"]["status"] == "PREVIEW_ONLY"
        assert saved_review["preview"]["display_point_count"] > 0
        confirmed = client.post(f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/confirm",
                                headers=headers, json={"expected_revision": proposal["revision"], "confirmed": True})
        assert confirmed.status_code == 200, confirmed.text
        result = confirmed.json()
        assert result["candidate_created"] is False
        assert result["preview_url"].endswith(f"/assets/{result['derived_asset_id']}/preview?max_points=5000")


def test_multiscan_candidate_keeps_source_registration_and_unknown_provenance(tmp_path, monkeypatch):
    import json
    import sys
    from types import SimpleNamespace
    from scan2cad_recovery import mcp_server

    store, project, ids = _project(tmp_path)
    proposal = propose_multiscan(store, project, 5, ids)
    confirmed = confirm_multiscan(store, project, proposal["workflow_id"], proposal["revision"], True)
    workflow = multiscan_status(store, project, proposal["workflow_id"])

    class CandidateEngine:
        def process_and_reconstruct(self, source_path, stage, *, scale_mm, enable_design_intent):
            stage.mkdir(parents=True, exist_ok=True)
            (stage / "model.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="ascii")
            (stage / "model.cad.json").write_text("{}", encoding="utf-8")
            (stage / "validation.json").write_text("{}", encoding="utf-8")
            return {"status": "BUILT", "unknown_regions": [], "metrology": {}}

    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    monkeypatch.setattr(mcp_server, "cad_validate", lambda project_id, candidate_id: {"status": "VALID"})
    monkeypatch.setitem(sys.modules, "scan2cad_recovery.smart_cad_engine", SimpleNamespace(SmartGPUEngine=CandidateEngine))
    result = mcp_server.scan_to_cad(
        project_id=project,
        asset_id=confirmed["derived_asset_id"],
        expected_revision=confirmed["revision"],
    )

    assert result["status"] == "REVIEW_REQUIRED"
    lineage_path = Path(result["artifacts"]["lineage.json"]["path"])
    lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
    assert lineage["multiscan_provenance"]["workflow_id"] == proposal["workflow_id"]
    assert lineage["multiscan_provenance"]["source_asset_ids"] == ids
    assert len(lineage["multiscan_provenance"]["source_scans"]) == len(ids)
    assert lineage["multiscan_provenance"]["transforms"] == workflow["transforms"]
    assert lineage["unknown_region_notes"] == proposal["unknown_regions"]
    assert lineage["multiscan_provenance"]["derived_sha256"] == confirmed["derived_sha256"]


def test_multiscan_weld_does_not_collapse_same_scan_vertices_through_another_scan():
    import io
    import trimesh
    from scan2cad_recovery.multiscan_workflow import _merge_observed_meshes

    reference_vertices = np.array([
        [0.0, 0.0, 0.0],
        [3.0e-6, 0.0, 0.0],
        [0.0, 10.0, 0.0],
    ])
    moving_vertices = np.array([
        [1.5e-6, 0.0, 0.0],
        [10.0, 0.0, 0.0],
        [10.0, 10.0, 0.0],
    ])
    rows = [
        {"surface_mesh": {"vertices": reference_vertices, "faces": np.array([[0, 1, 2]])}},
        {"surface_mesh": {"vertices": moving_vertices, "faces": np.array([[0, 1, 2]])}},
    ]
    identity = np.eye(4).tolist()

    merged = trimesh.load(
        io.BytesIO(_merge_observed_meshes(rows, [identity, identity])),
        file_type="ply",
        process=False,
    )

    assert len(merged.faces) == 2


def test_multiscan_weld_does_not_join_a_transitive_chain_wider_than_tolerance():
    import io
    import trimesh
    from scan2cad_recovery.multiscan_workflow import _merge_observed_meshes

    offsets = (0.0, 1.5e-6, 3.0e-6)
    far_vertices = (
        [[0.0, 10.0, 0.0], [0.0, 0.0, 10.0]],
        [[10.0, 10.0, 10.0], [10.0, 10.0, 0.0]],
        [[10.0, 0.0, 10.0], [10.0, 0.0, 0.0]],
    )
    rows = []
    for offset, far in zip(offsets, far_vertices):
        rows.append({"surface_mesh": {
            "vertices": np.array([[offset, 0.0, 0.0], *far]),
            "faces": np.array([[0, 1, 2]]),
        }})
    identity = np.eye(4).tolist()

    merged = trimesh.load(
        io.BytesIO(_merge_observed_meshes(rows, [identity] * len(rows))),
        file_type="ply",
        process=False,
    )
    near_origin = np.all(np.abs(merged.vertices) < 1e-5, axis=1)

    assert np.count_nonzero(near_origin) == 2


def test_multiscan_mesh_merge_keeps_only_finest_equivalent_surface():
    import io
    import trimesh
    from scan2cad_recovery.multiscan_workflow import _merge_observed_meshes

    coarse = trimesh.creation.box(extents=[13.0, 7.0, 3.0])
    fine_vertices, fine_faces = trimesh.remesh.subdivide(coarse.vertices, coarse.faces)
    fine = trimesh.Trimesh(vertices=fine_vertices, faces=fine_faces, process=False)
    rows = [
        {"surface_mesh": {"vertices": coarse.vertices, "faces": coarse.faces}},
        {"surface_mesh": {"vertices": fine.vertices, "faces": fine.faces}},
    ]
    identity = np.eye(4).tolist()

    merged = trimesh.load(
        io.BytesIO(_merge_observed_meshes(rows, [identity, identity])),
        file_type="ply",
        process=False,
    )

    assert len(merged.faces) == len(fine.faces)
    assert len(merged.split(only_watertight=False)) == 1
    assert merged.is_watertight
    assert np.isclose(abs(merged.volume), abs(fine.volume))


def test_multiscan_point_limit_preserves_small_views_and_is_deterministic():
    from scan2cad_recovery.multiscan_workflow import _balanced_multiscan_points

    dense = np.column_stack((np.linspace(0.0, 100.0, 10_000),
                             np.sin(np.linspace(0.0, 30.0, 10_000)),
                             np.zeros(10_000)))
    sparse = np.column_stack((np.full(10, 200.0), np.arange(10.0), np.zeros(10)))
    rows = [{"points": dense}, {"points": sparse}]
    identity = np.eye(4).tolist()

    points, report = _balanced_multiscan_points(
        rows, [identity, identity], max_points=100, prefer_gpu=False
    )
    repeated, repeated_report = _balanced_multiscan_points(
        rows, [identity, identity], max_points=100, prefer_gpu=False
    )

    assert len(points) == 100
    assert report["input_point_counts"] == [10_000, 10]
    assert report["sampled_point_counts"] == [90, 10]
    assert np.count_nonzero(points[:, 0] >= 200.0) == 10
    assert report == repeated_report
    assert np.array_equal(points, repeated)


def test_multiscan_point_limit_uses_cuda_voxels_when_available():
    import torch
    from scan2cad_recovery.multiscan_workflow import _balanced_multiscan_points

    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    axis = np.linspace(0.0, 100.0, 400)
    xx, yy = np.meshgrid(axis, axis)
    origin = np.array([100_000_000.0, -100_000_000.0, 50_000_000.0])
    first = np.column_stack((xx.ravel(), yy.ravel(), np.zeros(xx.size))) + origin
    second = first + np.array([150.0, 0.0, 0.0])
    identity = np.eye(4).tolist()

    points, report = _balanced_multiscan_points(
        [{"points": first}, {"points": second}], [identity, identity],
        max_points=100_000, prefer_gpu=True,
    )

    assert report["backend"] == "cuda"
    assert report["sampled_point_counts"] == [50_000, 50_000]
    assert len(points) == 100_000
    assert np.isfinite(points).all()
    assert float(points[:, 0].min() - origin[0]) < 1.0
    assert float(points[:, 0].max() - origin[0]) > 249.0
