from pathlib import Path

import numpy as np

from scan2cad_recovery.importers import write_binary_ply, load_scan
from scan2cad_recovery.multiscan_workflow import propose_multiscan, confirm_multiscan, multiscan_status
from scan2cad_recovery.store import Store, ident, utc


def _project(root: Path, *, second_scale=1.0, disjoint=False):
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
            write_binary_ply(staged, cloud.astype(np.float32))
            digest = store.publish(project, relative, staged)
            c.execute("INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                      (asset_id, project, "ply", relative, digest, f"scan-{index}.ply", utc()))
            scale = 1.0 if index == 0 else second_scale
            if scale is not None:
                c.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
                          (asset_id, project, scale, "measured", utc()))
    return store, project, ids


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


def test_weak_overlap_returns_question_state_and_preserves_sources(tmp_path):
    store, project, ids = _project(tmp_path, disjoint=True)
    result = propose_multiscan(store, project, 5, ids)
    assert result["status"] == "NEEDS_REVIEW"
    assert result["reason"] in {"LOW_OVERLAP", "SCALE_CONFLICT", "AMBIGUOUS_ALIGNMENT"}
    with store.connect() as c:
        assert c.execute("SELECT count(*) FROM workflows WHERE project_id=?", (project,)).fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM assets WHERE project_id=?", (project,)).fetchone()[0] == 2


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
                confirm_call = await session.call_tool("multiscan_confirm", {
                    "project_id": project, "workflow_id": proposal["workflow_id"],
                    "expected_revision": proposal["revision"], "confirmed": True})
                confirmed = json.loads(confirm_call.content[0].text)
                assert confirmed["status"] == "CONFIRMED"
                assert Path(confirmed["source_path"]).is_file()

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
        confirmed = client.post(f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/confirm",
                                headers=headers, json={"expected_revision": proposal["revision"], "confirmed": True})
        assert confirmed.status_code == 200, confirmed.text
        result = confirmed.json()
        assert result["candidate_created"] is False
        assert result["preview_url"].endswith(f"/assets/{result['derived_asset_id']}/preview?max_points=5000")
